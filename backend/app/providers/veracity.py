import base64
import hashlib
import json
import math
from dataclasses import asdict
from datetime import date
from functools import lru_cache
from itertools import zip_longest

import pymysql
from sqlalchemy import Engine, func, or_, select

from app.core.filters import Filters
from app.dicts.repo import load_normalizer
from app.store.db import meta_get
from app.store.schema import country, pathogen, province, veracity_daily, veracity_day_state
from app.sync.mysql_veracity import MySQLVeracitySource, volume_counts
from app.sync.source import MySQLSource, VeracitySource, publication_date
from app.sync.veracity import veracity_fingerprint

LABELS = {"真": "true", "假": "false", "存疑": "uncertain"}
PARTITIONS = (("domestic", "-"), ("domestic", "/"), ("overseas", "-"), ("overseas", "/"))
SCAN_LIMIT = 1000
QUERY_LIMIT = 8


def _counts() -> dict:
    return {"total": 0, "true": 0, "false": 0, "uncertain": 0, "unknown": 0}


def query_veracity(engine: Engine, f: Filters, source: VeracitySource, cache=None, offline=False) -> dict:
    fingerprint = veracity_fingerprint(engine, source)
    if isinstance(source, MySQLVeracitySource):
        key = ("volume-summary-v1", fingerprint, f.start, f.end,
               f.country, f.province, f.pathogens)
        if offline:
            saved = cache.peek(key) if cache is not None else None
            if saved is not None:
                return {**saved, "stale": True, "reason": "离线模式，展示最近成功查询的缓存结果"}
        else:
            try:
                load = lambda: _mysql_summary(engine, f, source)
                return cache.get(key, load) if cache is not None else load()
            except pymysql.MySQLError:
                saved = cache.peek(key) if cache is not None else None
                if saved is None:
                    raise
                return {**saved, "stale": True, "reason": "MySQL 暂不可用，展示最近成功查询的缓存结果"}
    if cache is None:
        return _summary(engine, f, fingerprint)
    key = ("stream-top7-v1", fingerprint, meta_get(engine, "veracity_revision"), f.start, f.end,
           f.country, f.province, f.pathogens)
    return cache.get(key, lambda: _summary(engine, f, fingerprint))


def _mysql_summary(engine: Engine, f: Filters, source: MySQLVeracitySource) -> dict:
    normalizer = load_normalizer(engine)
    with engine.connect() as conn:
        names = dict(conn.execute(select(pathogen.c.code, pathogen.c.name_zh)).all())
    region = lru_cache(maxsize=8192)(normalizer.region)
    pathogen_codes = lru_cache(maxsize=65536)(normalizer.pathogens)
    selected = set(f.pathogens)
    with source.query_summary(f.start, f.end, bool(f.country or f.province)) as (coverage, published, rows):
        daily = {str(row["stat_date"])[:10]: {"date": str(row["stat_date"])[:10], **_counts()}
                 for row in published}
        total, platforms, pathogens = _counts(), {}, {}
        for row in rows:
            if f.country or f.province:
                iso, province_code = region(row["country"], row["province_name"])
                if (f.country and iso != f.country) or (f.province and province_code != f.province):
                    continue
            codes, _ = pathogen_codes(row["keyword"])
            if selected and selected.isdisjoint(codes):
                continue
            counts = volume_counts(row["total_count"], row["true_count"], row["doubtful_count"])
            platform = (row["source"] or "").strip() or "未知来源"
            groups = [total, daily[str(row["stat_date"])[:10]], platforms.setdefault(platform, _counts())]
            groups.extend(pathogens.setdefault(code, _counts()) for code in codes
                          if not selected or code in selected)
            for group in groups:
                for metric, amount in counts.items():
                    group[metric] += amount

    def ranks(groups, titles):
        items = [{"name": titles.get(key, key), **value,
                  "rate": value["false"] / value["total"] if value["total"] else 0}
                 for key, value in groups.items()]
        return sorted(items, key=lambda item: (-item["rate"], item["name"]))

    expected = (f.end - f.start).days + 1
    first = str(coverage["first"])[:10] if coverage["first"] else None
    latest = str(coverage["latest"])[:10] if coverage["latest"] else None
    reason = None
    if not published:
        reason = (f"所选日期范围没有已发布的真伪数据；可查询范围为 {first} 至 {latest}"
                  if latest else "MySQL 尚无已发布的声量数据")
    elif not total["total"]:
        reason = "所选日期已发布真伪数据，但当前地区或病原筛选下没有匹配记录"
    return {"sum": total, "daily": list(daily.values()), "platforms": ranks(platforms, {})[:7],
            "pathogens": ranks(pathogens, names), "completed_days": len(published),
            "expected_days": expected, "complete": len(published) == expected,
            "coverage_start": first, "coverage_end": latest, "reason": reason, "stale": False}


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
    if label == 'all':
        return _mixed_veracity_samples(engine, source, f, size, cursor)
    return _single_veracity_samples(engine, source, f, label, size, cursor)


def _mixed_veracity_samples(engine, source, f, size, cursor):
    labels = ('true', 'false', 'uncertain')
    fingerprint = hashlib.sha256(json.dumps(
        ['balanced-samples-v1', asdict(f), size, veracity_fingerprint(engine, source)],
        sort_keys=True, default=str).encode()).hexdigest()
    positions, turn = dict.fromkeys(labels), 0
    if cursor:
        try:
            state = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            positions, turn = state['positions'], state['turn']
            if (state['fingerprint'] != fingerprint or not isinstance(positions, dict)
                    or set(positions) != set(labels)
                    or type(turn) is not int or not 0 <= turn <= 1000000000
                    or any(value is not None and value is not False and not isinstance(value, dict)
                           for value in positions.values())):
                raise ValueError()
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise ValueError('翻页位置无效或筛选已变化，请返回第一页') from None
    order = labels[turn % 3:] + labels[:turn % 3]
    buckets = {label: [] for label in labels}

    def take(label, wanted):
        if not wanted or positions[label] is False:
            return
        saved = positions[label]
        token = base64.urlsafe_b64encode(json.dumps(saved).encode()).decode() if saved else None
        page = _single_veracity_samples(engine, source, f, label, wanted, token, mixed=True)
        buckets[label].extend(page['items'])
        positions[label] = (json.loads(base64.urlsafe_b64decode(page['next_cursor'].encode()))
                            if page['next_cursor'] else False)

    for index, label in enumerate(order):
        take(label, size // 3 + int(index < size % 3))
    # Reallocate a missing class's quota without resetting any class's cursor.
    # At most one extra bounded scan per class keeps selective filters responsive.
    for label in order:
        remaining = size - sum(len(rows) for rows in buckets.values())
        if not remaining:
            break
        take(label, remaining)
    items = [item for group in zip_longest(*(buckets[label] for label in order))
             for item in group if item is not None]
    next_cursor = None
    if any(position is not False for position in positions.values()):
        next_cursor = base64.urlsafe_b64encode(json.dumps(
            {'fingerprint': fingerprint, 'positions': positions, 'turn': turn + 1}).encode()).decode()
    pending = [label for label in labels if not buckets[label] and positions[label] is not False]
    return {'items': items, 'next_cursor': next_cursor, 'size': size,
            'scan_limited': bool(next_cursor) and (len(items) < size or bool(pending)),
            'mix_pending': pending}


def _single_veracity_samples(engine, source, f, label, size, cursor, *, mixed=False):
    fingerprint = hashlib.sha256(json.dumps([asdict(f), label, 'mixed-v1' if mixed else size, veracity_fingerprint(engine, source)],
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
