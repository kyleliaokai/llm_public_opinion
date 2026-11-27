import json
from datetime import date

from sqlalchemy import Engine, case, func, select

from app.store.schema import flu_warning


def warning_as_of(engine: Engine, source=None) -> date | None:
    if source is not None:
        return source.warning_date()
    value = case((flu_warning.c.record_type == "history", flu_warning.c.end_date),
                 (flu_warning.c.record_type == "forecast", flu_warning.c.forecast_origin_date))
    q = select(func.substr(value, 1, 10)).distinct()
    dates = []
    with engine.connect() as c:
        for value in c.execute(q).scalars():
            if value:
                try:
                    dates.append(date.fromisoformat(value))
                except ValueError:
                    continue
    return max(dates) if dates else None


def warning_records(engine: Engine, start: date | None = None, end: date | None = None, source=None) -> list[dict]:
    q = select(flu_warning).order_by(flu_warning.c.start_date, flu_warning.c.id)
    value = case((flu_warning.c.record_type == "history", flu_warning.c.end_date),
                 (flu_warning.c.record_type == "forecast", flu_warning.c.forecast_origin_date))
    if start:
        q = q.where(func.substr(value, 1, 10) >= start.isoformat())
    if end:
        q = q.where(func.substr(value, 1, 10) <= end.isoformat())
    if source is not None:
        rows = [dict(row) for row in source.warning_rows(start, end)]
    else:
        with engine.connect() as c:
            rows = [dict(r._mapping) for r in c.execute(q)]
    for row in rows:
        raw = row.pop("source_metadata")
        try:
            metadata = json.loads(raw or "{}")
        except (TypeError, ValueError):
            metadata = {}
        if not isinstance(metadata, dict):
            metadata = {}
        for key in ("source_dataset", "rate_unit", "archive_kind", "history_kind"):
            value = metadata.get(key)
            if key == "rate_unit" and value is None:
                value = metadata.get("clinical_unit")
            row[key] = value if isinstance(value, str) else None
    return rows


def current_warning_batch(engine: Engine, source=None) -> list[dict]:
    rows = warning_records(engine, source=source)
    origin = max((str(row["forecast_origin_date"]) for row in rows
                  if row["record_type"] == "forecast" and row["forecast_origin_date"]), default=None)
    return [row for row in rows if row["record_type"] == "forecast"
            and str(row["forecast_origin_date"]) == origin]


def current_alarms(engine: Engine, source=None) -> list[dict]:
    return [row for row in current_warning_batch(engine, source) if row["is_alarm"] == 1]


def alarm_history(engine: Engine, n: int = 12, source=None, *,
                  start: date | None = None, end: date | None = None) -> list[int]:
    counts = {}
    for row in warning_records(engine, start, end, source):
        if row["record_type"] == "forecast" and row["forecast_origin_date"]:
            origin = str(row["forecast_origin_date"])
            counts[origin] = counts.get(origin, 0) + int(row["is_alarm"] or 0)
    return [counts[origin] for origin in sorted(counts)[-n:]]


def alarm_label(rows: list[dict]) -> str | None:
    labels: list[str] = []
    for r in rows:
        try:
            dataset = r.get("source_dataset") or json.loads(r.get("source_metadata") or "{}").get("source_dataset")
        except (TypeError, ValueError):
            dataset = None
        dataset = "流感" if dataset == "ILI" else dataset
        label = ".".join(x for x in (r.get("region_name"), dataset) if x)
        if label and label not in labels:
            labels.append(label)
    return "、".join(labels) or None
