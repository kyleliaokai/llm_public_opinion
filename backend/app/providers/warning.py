import json

from sqlalchemy import Engine, func, select

from app.store.schema import flu_warning


def _origins(engine: Engine) -> list[str]:
    q = (select(flu_warning.c.forecast_origin_date).where(flu_warning.c.record_type == "forecast")
         .where(flu_warning.c.forecast_origin_date.is_not(None))
         .group_by(flu_warning.c.forecast_origin_date).order_by(flu_warning.c.forecast_origin_date))
    with engine.connect() as c:
        return [r[0] for r in c.execute(q)]


def current_alarms(engine: Engine) -> list[dict]:
    origins = _origins(engine)
    if not origins:
        return []
    q = select(flu_warning).where(flu_warning.c.record_type == "forecast",
                                  flu_warning.c.forecast_origin_date == origins[-1], flu_warning.c.is_alarm == 1)
    with engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(q)]


def alarm_history(engine: Engine, n: int = 12) -> list[int]:
    origins = _origins(engine)[-n:]
    if not origins:
        return []
    q = (select(flu_warning.c.forecast_origin_date, func.sum(flu_warning.c.is_alarm))
         .where(flu_warning.c.record_type == "forecast", flu_warning.c.forecast_origin_date.in_(origins))
         .group_by(flu_warning.c.forecast_origin_date))
    with engine.connect() as c:
        counts = dict(c.execute(q).all())
    return [int(counts.get(o) or 0) for o in origins]


def alarm_label(rows: list[dict]) -> str | None:
    labels: list[str] = []
    for r in rows:
        try:
            dataset = json.loads(r.get("source_metadata") or "{}").get("source_dataset")
        except (TypeError, ValueError):
            dataset = None
        label = "·".join(x for x in (r.get("region_name"), dataset) if x)
        if label and label not in labels:
            labels.append(label)
    return "、".join(labels) or None
