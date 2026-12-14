from sqlalchemy import Engine, case, func, select

from app.core.filters import Filters
from app.providers.cache import QueryCache
from app.store.schema import daily_count, province, result_day_state, result_version
from app.sync.source import MySQLSource

SYMPTOMS = (
    "鼻塞", "流鼻涕", "打喷嚏", "低烧", "发热", "发烧", "高烧", "乏力", "四肢无力", "浑身无力",
    "虚弱", "容易累", "干咳", "咳嗽", "咳痰", "痰多", "呼吸困难", "呼吸急促", "胸闷", "嗓子痛",
    "喉咙痛", "咽喉痛", "咽痛", "嗓子痒", "喉咙痒", "嗓子干", "喉咙干", "咽干", "嗓子发炎",
    "喉咙发炎", "嗓子哑", "喉咙哑", "吞咽痛", "食欲不振", "全身酸痛", "肌肉酸痛", "骨头痛",
    "头痛", "头晕", "头昏沉", "头昏", "脑涨", "畏寒", "怕冷", "发冷", "嗜睡", "精神差", "腹泻",
    "体温上升", "高热", "失去味觉", "味觉丧失",
)


def query_symptoms(engine: Engine, f: Filters, source: MySQLSource, results=None,
                   cache: QueryCache | None = None) -> dict:
    from app.embedded.providers import EmbeddedResults, symptom_summary
    if isinstance(results, EmbeddedResults):
        return symptom_summary(engine, f, results)
    def load():
        return _query_symptoms(engine, f, source, results)

    if cache is None or results is None or getattr(results, "_engine", None) is None or f.pathogens:
        return load()
    identity = results.ingest_identity()
    with engine.connect() as conn:
        version = conn.execute(select(result_version.c.revision, result_version.c.published_at).where(
            result_version.c.dataset == "daily_count", result_version.c.identity == identity)).first()
        provinces = tuple(conn.execute(select(province.c.code, province.c.name_zh).order_by(province.c.code)).all())
    if version is None:
        return load()
    key = ("symptoms-v1", identity, source.ingest_identity(), tuple(version),
           results._settings.result_structured_enabled, f, provinces, SYMPTOMS)
    return cache.get(key, load)


def _query_symptoms(engine: Engine, f: Filters, source: MySQLSource, results=None) -> dict:
    expected = (f.end - f.start).days + 1
    result = {"symptoms": list(SYMPTOMS), "provinces": [], "cells": [], "completed_days": 0,
              "expected_days": expected, "available_cells": 0, "missing_cells": 0, "invalid_cells": 0,
              "reason": None}
    if f.country and f.country != "CHN":
        result["reason"] = "请选择国内地区"
        return result
    if f.pathogens:
        result["reason"] = "请将病原筛选切换为全部"
        return result
    table = (results.volume_table() if results is not None else daily_count).c
    if results is not None:
        dates = select(result_day_state.c.stat_date).where(
            result_day_state.c.dataset == "daily_count", result_day_state.c.identity == source.ingest_identity(),
            result_day_state.c.stat_date >= f.start.isoformat(), result_day_state.c.stat_date <= f.end.isoformat())
    else:
        dates = select(daily_count.c.stat_date).where(
            daily_count.c.stat_date >= f.start.isoformat(), daily_count.c.stat_date <= f.end.isoformat()).distinct()
    observed = select(table.province_code, table.keyword, func.sum(table.opinion_count),
                      func.max(case((table.opinion_count < 0, 1), else_=0))).where(
        table.stat_date.in_(dates), table.scope.in_(("china", "domestic")),
        table.country_iso3 == "CHN", table.province_code.is_not(None), table.keyword.in_(SYMPTOMS))
    if f.province:
        observed = observed.where(table.province_code == f.province)
    observed = observed.group_by(table.province_code, table.keyword)
    with engine.connect() as conn:
        result["completed_days"] = conn.execute(select(func.count()).select_from(dates.subquery())).scalar_one()
        names = dict(conn.execute(select(province.c.code, province.c.name_zh)).all())
        counts, totals = {}, {}
        for code, keyword, amount, invalid in conn.execute(observed):
            counts.setdefault(code, {})[keyword] = (amount, bool(invalid))
            if not invalid:
                totals[code] = totals.get(code, 0) + amount
    for code in sorted(totals.keys() | counts.keys()):
        if code not in names:
            continue
        total = totals.get(code, 0)
        result["provinces"].append({"code": code, "name": names[code], "n": total})
        for symptom in SYMPTOMS:
            amount, invalid = counts.get(code, {}).get(symptom, (None, False))
            amount = amount if not invalid else None
            result["cells"].append({"symptom": symptom, "province": code, "count": amount, "rate": None})
            result["invalid_cells"] += int(invalid)
            result["missing_cells"] += int(amount is None and not invalid)
            result["available_cells"] += int(amount is not None)
    if not result["available_cells"]:
        result["reason"] = "暂无症状统计数据"
    return result
