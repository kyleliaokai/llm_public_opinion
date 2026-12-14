from datetime import date, timedelta

from fastapi import HTTPException

from app.dicts.normalize import fold
from app.dicts.repo import list_countries, load_normalizer


def country_volume(engine, source, start: date | None, end: date | None) -> dict:
    if (start is None) != (end is None):
        raise HTTPException(422, "请填写开始和结束日期")
    if start and (start > end or (end - start).days >= 366 or end == date.max):
        raise HTTPException(422, "请选择不超过 366 天的日期范围")
    if source is None:
        raise HTTPException(503, "离线模式，无法查询声量数据")
    result = source.ingest_country_volume(start, end)
    start, end = result["start"], result["end"]
    dates = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    normalizer = load_normalizer(engine)
    names = {row["iso3"]: row["name_zh"] for row in list_countries(engine)}
    groups = {}
    for row in result["rows"]:
        day = str(row["stat_date"])[:10]
        raw = (row["country"] or "").strip()
        iso, _ = normalizer.region(raw, None)
        # Keep unrecognized and unspecified countries in the denominator.
        key = iso or ("raw:" + fold(raw) if raw else "unknown")
        group = groups.setdefault(key, {"key": key, "name": names.get(iso, raw or "国家未注明"), "days": {}})
        amount = int(row["total"])
        if amount < 0:
            raise HTTPException(503, "声量数据包含异常计数")
        group["days"][day] = group["days"].get(day, 0) + amount
    countries = [{"key": group["key"], "name": group["name"], "total": sum(group["days"].values()),
                  "values": [group["days"].get(day) for day in dates]} for group in groups.values()]
    countries.sort(key=lambda row: (-row["total"], row["key"]))
    return {"start": start, "end": end, "dates": dates, "total": sum(row["total"] for row in countries),
            "countries": countries}
