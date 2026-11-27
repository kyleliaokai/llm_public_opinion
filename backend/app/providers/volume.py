"""Real cached opinion volumes and the original deterministic mock provider."""
import math
import threading
import zlib
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Literal, Protocol

import numpy as np
from sqlalchemy import Engine, func, select

from app.core.filters import Filters
from app.dicts.repo import list_countries, list_pathogens, list_provinces, load_normalizer
from app.providers.cache import QueryCache
from app.store.db import meta_get
from app.store.schema import daily_count, opinion, opinion_pathogen, result_version, sync_log

COVERAGE_START = date(2025, 1, 1)
GLOBAL_DAILY_BASE = 42000
INCOME = {"1. High income: OECD": 1.6, "2. High income: nonOECD": 1.3, "3. Upper middle income": 1.0,
          "4. Lower middle income": 0.7, "5. Low income": 0.4}
# category -> (amplitude, north peak doy, south peak doy)
SEASON = {"respiratory": (0.8, 15, 196), "vector_borne": (0.9, 228, 46), "enteric": (0.5, 213, 30),
          "other": (0.15, 0, 0)}


class VolumeProvider(Protocol):
    source: Literal["real", "mock"]

    def total(self, f: Filters) -> int: ...
    def by_country(self, f: Filters) -> dict[str, int]: ...
    def by_province(self, f: Filters) -> dict[str, int]: ...
    def by_pathogen(self, f: Filters) -> dict[str, int]: ...
    def daily(self, f: Filters) -> tuple[list[date], dict[str, list[int]]]: ...
    def summaries(self, f: Filters, windows: list[tuple[date, date]]) -> list[dict[str, int]]: ...
    def daily_regions(self, f: Filters, regions: list[tuple[str, str | None]]) -> dict: ...


class RealVolumeProvider:
    source: Literal["real", "mock"] = "real"

    def __init__(self, engine: Engine):
        self._engine = engine
        self._query_cache = QueryCache()

    def _codes(self, f: Filters) -> list[str]:
        return [p["code"] for p in list_pathogens(self._engine)
                if not f.pathogens or p["code"] in f.pathogens]

    def _table(self):
        return daily_count

    def _rows(self, f: Filters, provinces: bool = False):
        codes = tuple(self._codes(f))
        key = (self._revision(), codes, f.start, f.end, f.country, f.province, provinces)
        return self._query_cache.get(key, lambda: self._load_rows(f, provinces, codes))

    def _revision(self):
        with self._engine.connect() as conn:
            revision = conn.execute(select(func.max(sync_log.c.id))).scalar()
        return revision, meta_get(self._engine, "last_sync_at")

    def _load_rows(self, f: Filters, provinces: bool, codes: tuple[str, ...]):
        table = self._table().c
        dims = (table.stat_date, table.pathogen_code, table.country_iso3, table.province_code)
        query = select(*dims, func.sum(table.opinion_count)).where(
            table.stat_date >= f.start.isoformat(), table.stat_date <= f.end.isoformat(),
            table.pathogen_code.in_(codes), table.country_iso3.is_not(None),
            table.opinion_count >= 0,
            table.province_name.is_(None) | table.province_code.is_not(None))
        if f.country:
            query = query.where(table.country_iso3 == f.country)
        if f.country == "CHN" and f.province:
            query = query.where(table.province_code == f.province)
        if provinces:
            query = query.where(table.province_code.is_not(None))
        with self._engine.connect() as conn:
            rows = conn.execute(query.group_by(*dims)).all()
        if provinces or (f.country == "CHN" and f.province):
            return rows
        national = {(day, code, iso) for day, code, iso, province, amount in rows if province is None}
        return [row for row in rows if row[3] is None or tuple(row[:3]) not in national]

    def total(self, f: Filters) -> int:
        return sum(row[4] for row in self._rows(f))

    def summaries(self, f: Filters, windows: list[tuple[date, date]]) -> list[dict[str, int]]:
        if not windows:
            return []
        span = replace(f, start=min(start for start, end in windows), end=max(end for start, end in windows))
        world = self._rows(replace(span, country=None, province=None))
        local = self._rows(span) if f.country else world
        totals, countries, pathogens = {}, {}, {}
        for day, code, iso, province, amount in local:
            totals[day] = totals.get(day, 0) + amount
            if amount > 0:
                pathogens.setdefault(code, set()).add(day)
        for day, code, iso, province, amount in world:
            if amount > 0:
                countries.setdefault(iso, set()).add(day)
        days = sorted(totals)
        cumulative = [0]
        for day in days:
            cumulative.append(cumulative[-1] + totals[day])
        country_dates = [sorted(values) for values in countries.values()]
        pathogen_dates = [sorted(values) for values in pathogens.values()]
        out = []
        for start, end in windows:
            lower, upper = start.isoformat(), end.isoformat()
            out.append({"volume": cumulative[bisect_right(days, upper)] - cumulative[bisect_left(days, lower)],
                        "countries": sum(bisect_left(values, lower) < bisect_right(values, upper)
                                         for values in country_dates),
                        "pathogens": sum(bisect_left(values, lower) < bisect_right(values, upper)
                                         for values in pathogen_dates)})
        return out

    def daily_regions(self, f: Filters, regions: list[tuple[str, str | None]]) -> dict:
        codes = self._codes(f)
        days = max((f.end - f.start).days + 1, 0)
        out = {region: {code: [0] * days for code in codes} for region in regions}
        for provinces in (False, True):
            if not any(bool(province) == provinces for country, province in regions):
                continue
            scope = replace(f, country="CHN" if provinces else None, province=None)
            for day, code, country, province, amount in self._rows(scope, provinces=provinces):
                region = (country, province if provinces else None)
                if region in out:
                    out[region][code][(date.fromisoformat(day) - f.start).days] += amount
        return out

    def by_country(self, f: Filters) -> dict[str, int]:
        out = {c["iso3"]: 0 for c in list_countries(self._engine)}
        for day, code, iso, province, amount in self._rows(replace(f, country=None, province=None)):
            out[iso] = out.get(iso, 0) + amount
        return out

    def by_province(self, f: Filters) -> dict[str, int]:
        out = {p["code"]: 0 for p in list_provinces(self._engine)}
        for day, code, iso, province, amount in self._rows(replace(f, country="CHN", province=None), provinces=True):
            out[province] = out.get(province, 0) + amount
        return out

    def by_pathogen(self, f: Filters) -> dict[str, int]:
        out = {code: 0 for code in self._codes(f)}
        for day, code, iso, province, amount in self._rows(f):
            out[code] += amount
        return out

    def daily(self, f: Filters) -> tuple[list[date], dict[str, list[int]]]:
        dates = [f.start + timedelta(days=day) for day in range(max((f.end - f.start).days + 1, 0))]
        series = {code: [0] * len(dates) for code in self._codes(f)}
        for day, code, iso, province, amount in self._rows(f):
            series[code][(date.fromisoformat(day) - f.start).days] += amount
        return dates, series


def result_counts(engine: Engine, source, f: Filters) -> Iterator[dict]:
    if getattr(source, "_engine", None) is not None:
        table = source.volume_table().c
        query = select(table).where(table.stat_date >= f.start.isoformat(), table.stat_date <= f.end.isoformat())
        if f.country:
            query = query.where(table.country_iso3 == f.country)
        if f.province:
            query = query.where(table.province_code == f.province)
        with engine.connect() as conn:
            yield from conn.execute(query).mappings().yield_per(1000)
        return
    normalizer = load_normalizer(engine)
    for raw in source.daily_counts(f.start, f.end):
        country_raw, province_raw = (raw.get("country") or "").strip(), (raw.get("province_name") or "").strip()
        iso, code = normalizer.region(country_raw, province_raw)
        if (f.country and iso != f.country) or (f.province and code != f.province):
            continue
        codes, missed = normalizer.pathogens(raw.get("keyword"))
        yield {**raw, "stat_date": str(raw["stat_date"])[:10], "country_iso3": iso,
                     "province_code": code, "province_name": province_raw or None,
                     "pathogen_code": codes[0] if len(codes) == 1 and not missed else None,
                     "opinion_count": int(raw["opinion_count"])}


class DirectVolumeProvider(RealVolumeProvider):
    def __init__(self, engine: Engine, results):
        super().__init__(engine)
        self._results = results

    def _table(self):
        return self._results.volume_table()

    def _revision(self):
        identity = self._results.ingest_identity()
        with self._engine.connect() as conn:
            version = conn.execute(select(result_version.c.revision, result_version.c.published_at).where(
                result_version.c.dataset == "daily_count", result_version.c.identity == identity)).first()
        return identity, tuple(version) if version else None, self._results._settings.result_structured_enabled

    def _rows(self, f: Filters, provinces: bool = False):
        if getattr(self._results, "_engine", None) is not None:
            return super()._rows(f, provinces)
        codes = set(self._codes(f))
        totals = {}
        for row in result_counts(self._engine, self._results, f):
            if (row["pathogen_code"] not in codes or not row["country_iso3"] or row["opinion_count"] < 0
                    or row["province_name"] and not row["province_code"]):
                continue
            if provinces and not row["province_code"]:
                continue
            key = (row["stat_date"], row["pathogen_code"], row["country_iso3"], row["province_code"])
            totals[key] = totals.get(key, 0) + row["opinion_count"]
        rows = [(*key, amount) for key, amount in totals.items()]
        if provinces or f.country == "CHN" and f.province:
            return rows
        national = {row[:3] for row in rows if row[3] is None}
        return [row for row in rows if row[3] is None or row[:3] not in national]


@dataclass
class _Cube:
    start: date
    days: int
    pathogens: list[str]
    p_index: dict[str, int]
    countries: list[str]  # non-China region order
    provinces: list[str]
    c_index: dict[str, int]  # iso3 -> region index (non-China)
    pr_index: dict[str, int]  # province code -> region index
    values: np.ndarray  # float32 [P, R, D]


def _h(*parts: str) -> int:
    return zlib.crc32("|".join(parts).encode("utf-8"))


_CACHE: dict[tuple, _Cube] = {}
_LOCK = threading.Lock()


class MockVolumeProvider:
    source: Literal["real", "mock"] = "mock"

    def summaries(self, f: Filters, windows: list[tuple[date, date]]) -> list[dict[str, int]]:
        out = []
        for start, end in windows:
            current = replace(f, start=start, end=end)
            out.append({"volume": self.total(current),
                        "countries": sum(value > 0 for value in self.by_country(current).values()),
                        "pathogens": sum(value > 0 for value in self.by_pathogen(current).values())})
        return out

    def daily_regions(self, f: Filters, regions: list[tuple[str, str | None]]) -> dict:
        return {(country, province): self.daily(replace(f, country=country, province=province))[1]
                for country, province in regions}

    def __init__(self, engine: Engine, seed: int = 20260911):
        self._engine = engine
        self._seed = seed

    # ---- cache -------------------------------------------------------------
    def _key(self, pathogens, countries, provinces, end: date) -> tuple:
        return (str(self._engine.url), self._seed, meta_get(self._engine, "last_sync_at"), end.isoformat(),
                tuple((p["code"], p["category"]) for p in pathogens), len(countries), len(provinces))

    def invalidate(self) -> None:
        url = str(self._engine.url)
        with _LOCK:
            for k in [k for k in _CACHE if k[0] == url]:
                del _CACHE[k]

    def _cube(self) -> _Cube:
        pathogens = list_pathogens(self._engine)
        countries = list_countries(self._engine)
        provinces = list_provinces(self._engine)
        as_of = meta_get(self._engine, "as_of")
        end = date.fromisoformat(as_of) if as_of else date.today()
        key = self._key(pathogens, countries, provinces, end)
        with _LOCK:
            cube = _CACHE.get(key)
            if cube is None:
                cube = self._build(pathogens, countries, provinces, end)
                for stale in [k for k in _CACHE if k[0] == key[0]]:
                    del _CACHE[stale]  # one live cube per database; old ones would leak ~10MB each
                _CACHE[key] = cube
        return cube

    # ---- build -------------------------------------------------------------
    def _real_counts(self, p_index, c_index, pr_index, start: date, days: int) -> dict[tuple[int, int], np.ndarray]:
        q = (select(opinion_pathogen.c.pathogen_code, opinion.c.country_iso3, opinion.c.province_code,
                    opinion.c.pub_date, func.count())
             .join(opinion, opinion.c.doc_key == opinion_pathogen.c.doc_key)
             .group_by(opinion_pathogen.c.pathogen_code, opinion.c.country_iso3, opinion.c.province_code,
                       opinion.c.pub_date))
        out: dict[tuple[int, int], np.ndarray] = {}
        with self._engine.connect() as c:
            for code, iso, pcode, pub_date, n in c.execute(q):
                p = p_index.get(code)
                if p is None:
                    continue
                if iso == "CHN":
                    r = pr_index.get(pcode) if pcode else None
                else:
                    r = c_index.get(iso) if iso else None
                if r is None:
                    continue
                d = (date.fromisoformat(pub_date) - start).days
                if 0 <= d < days:
                    out.setdefault((p, r), np.zeros(days, dtype=np.float64))[d] += n
        return out

    def _build(self, pathogens, countries, provinces, end: date) -> _Cube:
        start = COVERAGE_START
        days = max((end - start).days + 1, 0)
        codes = [p["code"] for p in pathogens]
        p_index = {c: i for i, c in enumerate(codes)}
        others = [c for c in countries if c["iso3"] != "CHN"]
        china = next((c for c in countries if c["iso3"] == "CHN"), None)
        c_index = {c["iso3"]: i for i, c in enumerate(others)}
        pr_index = {p["code"]: len(others) + i for i, p in enumerate(provinces)}
        n_regions = len(others) + len(provinces)
        values = np.zeros((len(codes), n_regions, days), dtype=np.float32)
        if days == 0 or not codes:
            return _Cube(start, days, codes, p_index, [c["iso3"] for c in others], [p["code"] for p in provinces],
                         c_index, pr_index, values)

        def weight(c) -> float:
            pop = max(int(c.get("pop_est") or 0), 0)
            return (pop / 1e6) ** 0.55 * INCOME.get(c.get("income_grp") or "", 0.7)

        ranked = sorted(countries, key=lambda c: -weight(c))
        rank = {c["iso3"]: i + 1 for i, c in enumerate(ranked)}

        real = self._real_counts(p_index, c_index, pr_index, start, days)
        sample_by_pathogen = np.zeros(len(codes))
        prov_samples = np.zeros(len(provinces))
        for (p, r), arr in real.items():
            sample_by_pathogen[p] += arr.sum()
            if r >= len(others):
                prov_samples[r - len(others)] += arr.sum()

        # region attributes: weight, latitude, rank, key
        reg_w = np.zeros(n_regions)
        reg_lat = np.zeros(n_regions)
        reg_rank = np.zeros(n_regions, dtype=int)
        reg_key: list[str] = []
        for c in others:
            i = c_index[c["iso3"]]
            reg_w[i], reg_lat[i], reg_rank[i] = weight(c), c.get("lat") or 0.0, rank[c["iso3"]]
            reg_key.append(c["iso3"])
        share = prov_samples / prov_samples.sum() if prov_samples.sum() > 0 else np.full(len(provinces), 1 / 34)
        w_prov = 0.5 + 34 * share
        w_chn = weight(china) if china else 1.0
        for j, p in enumerate(provinces):
            i = pr_index[p["code"]]
            reg_w[i] = w_chn * w_prov[j] / w_prov.sum()
            reg_lat[i] = p.get("lat") or 30.0
            reg_rank[i] = rank.get("CHN", 1)
            reg_key.append(p["code"])

        max_n = sample_by_pathogen.max() if len(codes) else 0
        base = np.array([0.2 + (math.log1p(n) / math.log1p(max_n) if max_n > 0 else 0.0)
                         for n in sample_by_pathogen])

        dates = [start + timedelta(days=d) for d in range(days)]
        doy = np.array([d.timetuple().tm_yday for d in dates], dtype=np.float64)
        weekday = np.array([0.85 if d.weekday() >= 5 else 1.0 for d in dates])

        n_others = len(others)
        for pi, p in enumerate(pathogens):
            cat = p["category"] if p["category"] in SEASON else "other"
            amp, peak_n, peak_s = SEASON[cat]
            for r in range(n_regions):
                forced = (pi, r) in real
                h = _h(p["code"], reg_key[r]) % 100
                is_province = r >= n_others
                if cat == "respiratory":
                    active = is_province or reg_rank[r] <= 60
                elif cat == "vector_borne":
                    active = abs(reg_lat[r]) <= 35 and reg_rank[r] <= 80 and h < 60
                else:
                    active = reg_rank[r] <= 60 and h < 35
                if not (active or forced):
                    continue
                a = amp * (0.3 if abs(reg_lat[r]) < 15 else 1.0)
                peak = peak_n if reg_lat[r] >= 0 else peak_s
                season = 1 + a * np.cos(2 * np.pi * (doy - peak) / 365.25)
                rng = np.random.default_rng(self._seed + _h(p["code"], reg_key[r]))
                noise = rng.lognormal(0.0, 0.15, days)
                series = base[pi] * reg_w[r] * season * weekday * noise
                if forced:
                    r7 = np.convolve(real[(pi, r)], np.ones(7), mode="full")[:days]
                    med = np.median(r7)
                    mad = np.median(np.abs(r7 - med))
                    z = (r7 - med) / (1.4826 * mad + 1)
                    series = series * (1 + np.minimum(8, 1.5 * np.maximum(0, z)))
                values[pi, r] = series

        mean_daily = values.sum() / days
        if mean_daily > 0:
            values *= GLOBAL_DAILY_BASE / mean_daily
        return _Cube(start, days, codes, p_index, [c["iso3"] for c in others], [p["code"] for p in provinces],
                     c_index, pr_index, values)

    # ---- query helpers -----------------------------------------------------
    def _p_idx(self, cube: _Cube, f: Filters) -> list[int]:
        if not f.pathogens:
            return list(range(len(cube.pathogens)))
        return [cube.p_index[c] for c in f.pathogens if c in cube.p_index]

    def _day_slice(self, cube: _Cube, start: date, end: date) -> tuple[int, int]:
        i0 = max((start - cube.start).days, 0)
        i1 = min((end - cube.start).days + 1, cube.days)
        return i0, max(i1, i0)

    def _r_idx(self, cube: _Cube, f: Filters) -> list[int]:
        if f.country is None:
            return list(range(len(cube.countries) + len(cube.provinces)))
        if f.country == "CHN":
            if f.province:
                return [cube.pr_index[f.province]] if f.province in cube.pr_index else []
            return list(cube.pr_index.values())
        return [cube.c_index[f.country]] if f.country in cube.c_index else []

    def _sum(self, cube: _Cube, p: list[int], r: list[int], f: Filters, axis) -> np.ndarray:
        i0, i1 = self._day_slice(cube, f.start, f.end)
        if not p or not r or i1 <= i0:
            shape = {None: (), 0: (len(r),), 1: (len(p),)}[axis]
            return np.zeros(shape)
        block = cube.values[np.ix_(p, r, range(i0, i1))].astype(np.float64)
        if axis is None:
            return block.sum()
        return block.sum(axis=2).sum(axis=axis)

    # ---- public API --------------------------------------------------------
    def by_pathogen(self, f: Filters) -> dict[str, int]:
        cube = self._cube()
        p = self._p_idx(cube, f)
        sums = self._sum(cube, p, self._r_idx(cube, f), f, axis=1)
        return {cube.pathogens[pi]: int(round(float(v))) for pi, v in zip(p, sums)} if len(sums) else \
            {cube.pathogens[pi]: 0 for pi in p}

    def total(self, f: Filters) -> int:
        return sum(self.by_pathogen(f).values())

    def by_province(self, f: Filters) -> dict[str, int]:
        cube = self._cube()
        r = [cube.pr_index[c] for c in cube.provinces]
        sums = self._sum(cube, self._p_idx(cube, f), r, f, axis=0)
        if not len(sums):
            return {c: 0 for c in cube.provinces}
        return {c: int(round(float(v))) for c, v in zip(cube.provinces, sums)}

    def by_country(self, f: Filters) -> dict[str, int]:
        cube = self._cube()
        r = [cube.c_index[c] for c in cube.countries]
        sums = self._sum(cube, self._p_idx(cube, f), r, f, axis=0)
        out = {c: int(round(float(v))) for c, v in zip(cube.countries, sums)} if len(sums) else \
            {c: 0 for c in cube.countries}
        out["CHN"] = sum(self.by_province(f).values())
        return out

    def daily(self, f: Filters) -> tuple[list[date], dict[str, list[int]]]:
        cube = self._cube()
        n = (f.end - f.start).days + 1
        dates = [f.start + timedelta(days=d) for d in range(max(n, 0))]
        p = self._p_idx(cube, f)
        r = self._r_idx(cube, f)
        series = {cube.pathogens[pi]: [0] * len(dates) for pi in p}
        i0, i1 = self._day_slice(cube, f.start, f.end)
        if p and r and i1 > i0:
            block = cube.values[np.ix_(p, r, range(i0, i1))].astype(np.float64).sum(axis=1)
            offset = (cube.start + timedelta(days=i0) - f.start).days
            for k, pi in enumerate(p):
                vals = series[cube.pathogens[pi]]
                for d, v in enumerate(block[k]):
                    vals[offset + d] = int(round(float(v)))
        return dates, series
