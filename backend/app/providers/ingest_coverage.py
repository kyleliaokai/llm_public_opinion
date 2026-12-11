"""Read-only daily inventory of the five ingestion outputs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import pymysql
from fastapi import HTTPException

DATASETS = {"veracity": "真伪判定样本", "domestic": "国内新闻", "overseas": "国外新闻",
            "daily_count": "声量", "volume_warning": "声量预测结果"}


def ranges(days):
    result = []
    for day in sorted(days):
        if result and day == date.fromisoformat(result[-1]["end"]) + timedelta(days=1):
            result[-1]["end"] = day.isoformat()
            result[-1]["days"] += 1
        else:
            result.append({"start": day.isoformat(), "end": day.isoformat(), "days": 1})
    return result


def query_coverage(source, start: date | None, end: date | None):
    from app.embedded.providers import EmbeddedResults
    if isinstance(source, EmbeddedResults):
        source = source.bind()
    if (start is None) != (end is None):
        raise HTTPException(422, "开始和结束日期需要一起填写")
    if start and (start > end or (end - start).days >= 366):
        raise HTTPException(422, "请选择不超过 366 天的有效日期范围")
    series, errors = {}, {}
    if source is None:
        errors = {key: "离线模式，无法核实 MySQL 数据" for key in DATASETS}
    else:
        with ThreadPoolExecutor(max_workers=5) as pool:
            tasks = {key: pool.submit(source.ingest_daily_series, key) for key in DATASETS}
            for key, task in tasks.items():
                try:
                    series[key] = {date.fromisoformat(str(row["day"])[:10]): int(row["total"])
                                   for row in task.result()}
                except (pymysql.MySQLError, ValueError, TypeError):
                    errors[key] = "查询失败，状态未知"
    if start is None:
        end = max((day for values in series.values() for day in values), default=date.today())
        start = end - timedelta(days=29)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    coverage = []
    for key, name in DATASETS.items():
        values = series.get(key, {})
        first, latest = min(values, default=None), max(values, default=None)
        spans = ranges(values)
        gaps = [{"start": (date.fromisoformat(a["end"]) + timedelta(days=1)).isoformat(),
                 "end": (date.fromisoformat(b["start"]) - timedelta(days=1)).isoformat(),
                 "days": (date.fromisoformat(b["start"]) - date.fromisoformat(a["end"])).days - 1}
                for a, b in zip(spans, spans[1:])]
        coverage.append({"key": key, "name": name, "first": first, "latest": latest,
                         "recorded_days": len(values) if key not in errors else None,
                         "ranges": spans, "gaps": gaps,
                         "missing": ranges(day for day in days if day not in values) if key not in errors else [],
                         "error": errors.get(key)})
    rows = []
    for day in reversed(days):
        row = {"date": day.isoformat()}
        for key in DATASETS:
            value = series.get(key, {}).get(day)
            row[key] = {"value": value, "status": "unknown" if key in errors else
                        "no_records" if value is None else "zero" if value == 0 else "available"}
        rows.append(row)
    return {"start": start, "end": end, "coverage": coverage, "rows": rows,
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds")}
