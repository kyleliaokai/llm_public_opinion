"""Opinion volume providers.

`MockVolumeProvider` produces a deterministic, dictionary-driven volume cube
shaped like `public_opinion_daily_count` (pathogen x region x day) until the
real table is populated. Regions are every non-China country plus the 34
Chinese provincial units; China's country value is the sum of its provinces.
Seasonality follows the pathogen category, and real sample peaks from the
local opinion cache lift the matching (pathogen, region, day) cells so the
simulated curve tells the same story as the real posts.
"""
import math
import threading
import zlib
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, Protocol

import numpy as np
from sqlalchemy import Engine, func, select

from app.core.filters import Filters
from app.dicts.repo import list_countries, list_pathogens, list_provinces
from app.store.db import meta_get
from app.store.schema import opinion, opinion_pathogen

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
