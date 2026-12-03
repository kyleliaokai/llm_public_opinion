import base64
import hashlib
import json
import math
from dataclasses import asdict
from datetime import date

from sqlalchemy import Engine, func, or_, select

from app.core.filters import Filters
from app.dicts.repo import load_normalizer
from app.store.db import meta_get
from app.store.schema import country, pathogen, province, veracity_daily, veracity_day_state
from app.sync.source import MySQLSource, VeracitySource, publication_date
from app.sync.veracity import veracity_fingerprint

LABELS = {"真": "true", "假": "false", "存疑": "uncertain"}
PARTITIONS = (("domestic", "-"), ("domestic", "/"), ("overseas", "-"), ("overseas", "/"))
SCAN_LIMIT = 1000
QUERY_LIMIT = 8


def _counts() -> dict:
    return {"total": 0, "true": 0, "false": 0, "uncertain": 0, "unknown": 0}


def query_veracity(engine: Engine, f: Filters, source: VeracitySource, cache=None) -> dict:
    fingerprint = veracity_fingerprint(engine, source)
    if cache is None:
        return _summary(engine, f, fingerprint)
    key = ("stream-top7-v1", fingerprint, meta_get(engine, "veracity_revision"), f.start, f.end,
           f.country, f.province, f.pathogens)
    return cache.get(key, lambda: _summary(engine, f, fingerprint))


def _summary(engine: Engine, f: Filters, fingerprint: str) -> dict:
    valid = or_(veracity_day_state.c.fingerprint == fingerprint,
                veracity_day_state.c.fingerprint.like(fingerprint + ":%"))
    dates = select(veracity_day_state.c.stat_date).where(
        valid, veracity_day_state.c.stat_date >= f.start.isoformat(),
        veracity_day_state.c.stat_date <= f.end.isoformat())
    conditions = [veracity_daily.c.stat_date.in_(dates)]
    if f.country:
        conditions.append(veracity_daily.c.country_iso3 == f.country)
    if f.province:
        conditions.append(veracity_daily.c.province_code == f.province)
    if f.pathogens:
        codes = func.json_each(veracity_daily.c.pathogens).table_valued("value")
        conditions.append(select(codes.c.value).where(codes.c.value.in_(f.pathogens)).exists())
    total, daily, platforms, pathogen_groups, pathogens = _counts(), {}, {}, {}, {}
    query = select(veracity_daily.c.stat_date, veracity_daily.c.source, veracity_daily.c.pathogens,
                   veracity_daily.c.label, veracity_daily.c.sample_count).where(*conditions)
    with engine.connect() as conn:
        conn.exec_driver_sql("BEGIN")
        completed = sorted(conn.execute(dates).scalars())
        names = dict(conn.execute(select(pathogen.c.code, pathogen.c.name_zh)).all())
        for day in completed:
            daily[day] = {"date": day, **_counts()}
        for day, platform, codes, raw_label, amount in conn.execute(query).yield_per(1000):
            label = LABELS.get(raw_label, "unknown")
            platform_counts = platforms.get(platform)
            if platform_counts is None:
                platform_counts = platforms[platform] = _counts()
            pathogen_counts = pathogen_groups.get(codes)
            if pathogen_counts is None:
                pathogen_counts = pathogen_groups[codes] = _counts()
            for group in (total, daily[day], platform_counts, pathogen_counts):
                group["total"] += amount
                group[label] += amount
    has_unknown = None in platforms or "" in platforms
    unknown = platforms.pop(None, _counts())
    empty = platforms.pop("", _counts())
    if has_unknown:
        target = platforms.setdefault("未知来源", _counts())
        for key in target:
            target[key] += unknown[key] + empty[key]
    for codes, counts in pathogen_groups.items():
        for code in json.loads(codes):
            if f.pathogens and code not in f.pathogens:
                continue
            target = pathogens.setdefault(code, _counts())
            for key in target:
                target[key] += counts[key]
    def ranks(groups, titles):
        items = [{"name": titles.get(key, key), **value,
                  "rate": value["false"] / value["total"] if value["total"] else 0}
                 for key, value in groups.items()]
        return sorted(items, key=lambda item: (-item["rate"], item["name"]))

    expected = (f.end - f.start).days + 1
    return {"sum": total, "daily": list(daily.values()), "platforms": ranks(platforms, {})[:7],
            "pathogens": ranks(pathogens, names), "completed_days": len(completed),
            "expected_days": expected, "complete": len(completed) == expected}


def _cursor(value: str | None, fingerprint: str, partitions: int) -> tuple[int, list | None]:
    if not value:
        return 0, None
    try:
        item = json.loads(base64.urlsafe_b64decode(value.encode()))
        partition, after = item["partition"], item["after"]
        if item["fingerprint"] != fingerprint or type(partition) is not int or not 0 <= partition < partitions:
            raise ValueError()
        if after is not None:
            if not isinstance(after, list) or len(after) != 3:
                raise ValueError()
            if not isinstance(after[0], str) or len(after[0]) > 100:
                raise ValueError()
            if after[1] is not None and (not isinstance(after[1], str) or len(after[1]) > 512):
                raise ValueError()
            if type(after[2]) is not int or not 1 <= after[2] <= 10000:
                raise ValueError()
        return partition, after
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise ValueError("翻页位置无效或筛选已变化，请返回第一页") from None


def query_veracity_samples(engine: Engine, source: MySQLSource, f: Filters, label: str,
                           size: int, cursor: str | None) -> dict:
    fingerprint = hashlib.sha256(json.dumps([asdict(f), label, size, veracity_fingerprint(engine, source)],
                                           sort_keys=True, default=str).encode()).hexdigest()
    first = date.fromordinal(max(date.min.toordinal(), f.start.toordinal() - 2)).year
    last = date.fromordinal(min(date.max.toordinal(), f.end.toordinal() + 1)).year
    partitions = [(year, scope, separator) for year in range(last, first - 1, -1)
                  for scope, separator in PARTITIONS]
    partition, after = _cursor(cursor, fingerprint, len(partitions))
    normalizer = load_normalizer(engine)
    with engine.connect() as conn:
        countries = dict(conn.execute(select(country.c.iso3, country.c.name_zh)).all())
        provinces = dict(conn.execute(select(province.c.code, province.c.name_zh)).all())
    source_label = next((key for key, value in LABELS.items() if value == label), None)
    items, scanned, queries = [], 0, 0
    while partition < len(partitions) and len(items) < size and scanned < SCAN_LIMIT and queries < QUERY_LIMIT:
        year, scope, separator = partitions[partition]
        limit = min(200, SCAN_LIMIT - scanned)
        rows = source.fetch_veracity_candidates(scope, f.start, f.end, separator, source_label, limit, after, year)
        queries += 1
        consumed = 0
        for row in rows:
            stamp, identifier = str(row["pub_time"]), row["_id"]
            identifier = str(identifier) if identifier is not None else None
            repeat = after[2] + 1 if after and after[:2] == [stamp, identifier] else 1
            if repeat > 10000:
                raise ValueError("同一时间与标识存在过多重复记录，请缩小日期范围或核对源表")
            after = [stamp, identifier, repeat]
            scanned += 1
            consumed += 1
            try:
                day = publication_date(row["pub_time"])
            except (ValueError, TypeError):
                continue
            if not f.start <= day <= f.end:
                continue
            iso, code = normalizer.region(row.get("country"), row.get("province") if scope == "domestic" else None)
            codes, _ = normalizer.pathogens(row.get("keyword"))
            if (f.country and f.country != iso) or (f.province and f.province != code):
                continue
            if f.pathogens and not set(f.pathogens).intersection(codes):
                continue
            score = row.get("classification_score")
            try:
                confidence = float(score)
                if not math.isfinite(confidence) or not 0 <= confidence <= 1:
                    confidence = None
            except (TypeError, ValueError, OverflowError):
                confidence = None
            key = hashlib.sha256(json.dumps([partition, after], ensure_ascii=False).encode()).hexdigest()
            items.append({"id": key, "scope": scope, "headline": row.get("headline") or "暂无标题",
                          "source": row.get("source") or "未知来源", "pub_time": stamp, "pub_date": day.isoformat(),
                          "place": provinces.get(code) or countries.get(iso) or "未知地区",
                          "pathogen": row.get("keyword") or "—",
                          "label": LABELS.get(row.get("classification_label"), "unknown"),
                          "confidence": confidence})
            if len(items) >= size:
                break
        if consumed == len(rows) and len(rows) < limit:
            partition += 1
            after = None
    next_cursor = None
    if partition < len(partitions):
        next_cursor = base64.urlsafe_b64encode(json.dumps(
            {"fingerprint": fingerprint, "partition": partition, "after": after}).encode()).decode()
    return {"items": items, "next_cursor": next_cursor, "size": size,
            "scan_limited": bool(next_cursor) and len(items) < size}
