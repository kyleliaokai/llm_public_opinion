import hashlib
import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.sqlite import insert

from app.analytics.volume_warning import (HORIZON, LOOKBACK_DAYS, MODEL_VERSION, RULE_VERSION, analyse, anomaly,
                                         available_mem_threshold, complete_mem_threshold, mem_threshold, season_year)
from app.core.filters import Filters
from app.dicts.repo import list_pathogens
from app.dicts.volume_keywords import DICTIONARY_VERSION, KEYWORD_CATEGORY, KEYWORD_DICTIONARY, KEYWORD_OPTIONS
from app.providers.cache import QueryCache
from app.providers.volume import result_counts
from app.store.db import write_transaction
from app.store.schema import daily_count, result_version, volume_warning_alert, volume_warning_forecast, volume_warning_run


def forecast_warning(engine: Engine, source, filters: Filters, cache: QueryCache | None = None,
                     today: date | None = None) -> dict:
    today = today or datetime.now(timezone(timedelta(hours=8))).date()

    allowed_keywords = tuple(item["name_zh"] for item in list_pathogens(engine)
                             if not filters.pathogens or item["code"] in filters.pathogens)
    if not allowed_keywords:
        return {"items": []}

    def load():
        return volume_warning(engine, source, filters, today=today, explicit_range=True, include_history=False,
                              allowed_keywords=allowed_keywords)

    if cache is None or source is None or getattr(source, "_engine", None) is None:
        return load()
    identity = source.ingest_identity()
    with engine.connect() as conn:
        version = conn.execute(select(result_version.c.revision, result_version.c.published_at).where(
            result_version.c.dataset == "daily_count", result_version.c.identity == identity)).first()
    if version is None:
        return load()
    key = (identity, tuple(version), source._settings.result_structured_enabled, filters, today,
           MODEL_VERSION, RULE_VERSION, DICTIONARY_VERSION, allowed_keywords)
    return cache.get(key, load)


def _forecast_totals(engine: Engine, table, scope: Filters, allowed_keywords: tuple[str, ...] | None = None) -> dict:
    query = select(table.c.stat_date, table.c.keyword, table.c.country_iso3, table.c.country,
                   table.c.province_code, table.c.province_name, table.c.opinion_count).where(
        table.c.stat_date >= scope.start.isoformat(), table.c.stat_date <= scope.end.isoformat(),
        table.c.opinion_count >= 0)
    if scope.country:
        query = query.where(table.c.country_iso3 == scope.country)
    if scope.province:
        query = query.where(table.c.province_code == scope.province)
    if scope.pathogens:
        query = query.where(table.c.pathogen_code.in_(scope.pathogens))
    if allowed_keywords is not None:
        query = query.where(func.trim(table.c.keyword, " \t\n\r\v\f").in_(allowed_keywords))
    grouped = {}
    with engine.connect() as conn:
        for day, keyword, iso, country, province, name, amount in conn.execute(query).yield_per(1000):
            keyword = (keyword or "").strip()
            if keyword not in KEYWORD_CATEGORY:
                continue
            regions = grouped.setdefault((str(day)[:10], keyword, iso or country or "未知地区"), {})
            region = province or name or ""
            regions[region] = regions.get(region, 0) + int(amount)
    totals = {}
    for (day, keyword, country), regions in grouped.items():
        counts = totals.setdefault(keyword, {})
        counts[day] = counts.get(day, 0) + regions.get("", sum(regions.values()))
    return totals


def volume_warning(engine: Engine, source, filters: Filters, days: int = 90, today: date | None = None,
                   explicit_range: bool = False, keyword: str | None = None, include_history: bool = True,
                   allowed_keywords: tuple[str, ...] | None = None, cache: QueryCache | None = None) -> dict:
    today = today or datetime.now(timezone(timedelta(hours=8))).date()
    selected = keyword.strip() if keyword and keyword.strip() else None
    if selected and selected not in KEYWORD_CATEGORY:
        raise ValueError("请选择中文病原或症状词典中的keyword")

    def load():
        return _volume_warning(engine, source, filters, days, today, explicit_range, selected,
                               include_history, allowed_keywords)

    if cache is None or source is None or getattr(source, "_engine", None) is None:
        return load()
    identity = source.ingest_identity()
    with engine.connect() as conn:
        version = conn.execute(select(result_version.c.revision, result_version.c.published_at).where(
            result_version.c.dataset == "daily_count", result_version.c.identity == identity)).first()
    if version is None:
        return load()
    key = ("detail-v1", identity, tuple(version), source._settings.result_structured_enabled, filters,
           days, today, explicit_range, selected, include_history, allowed_keywords,
           MODEL_VERSION, RULE_VERSION, DICTIONARY_VERSION)
    return cache.get(key, load)


def _volume_warning(engine: Engine, source, filters: Filters, days: int = 90, today: date | None = None,
                   explicit_range: bool = False, keyword: str | None = None, include_history: bool = True,
                   allowed_keywords: tuple[str, ...] | None = None) -> dict:
    today = today or datetime.now(timezone(timedelta(hours=8))).date()
    selected_keyword = keyword.strip() if keyword and keyword.strip() else None
    if selected_keyword and selected_keyword not in KEYWORD_CATEGORY:
        raise ValueError("请选择中文病原或症状词典中的keyword")
    table = source.volume_table() if source is not None and getattr(source, "_engine", None) is not None else daily_count
    if explicit_range or (source is not None and getattr(source, "_engine", None) is None):
        latest = filters.end
    else:
        with engine.connect() as conn:
            latest = conn.execute(select(func.max(table.c.stat_date)).where(
                table.c.stat_date <= min(filters.end, today).isoformat())).scalar()
        latest = date.fromisoformat(str(latest)[:10]) if latest else None
    end = min(filters.end, today) if explicit_range else min(filters.end, latest or filters.end, today)
    start = filters.start if explicit_range else end - timedelta(days=days - 1)
    training_start = start - timedelta(days=LOOKBACK_DAYS)
    scope = replace(filters, start=training_start, end=end)
    if (not include_history or selected_keyword) and (source is None or getattr(source, "_engine", None) is not None):
        selected_keywords = (selected_keyword,) if selected_keyword else allowed_keywords
        totals = _forecast_totals(engine, table, scope, selected_keywords)
    else:
        if source is not None:
            raw = list(result_counts(engine, source, scope))
        else:
            query = select(daily_count).where(daily_count.c.stat_date >= training_start.isoformat(),
                                             daily_count.c.stat_date <= end.isoformat())
            if filters.country:
                query = query.where(daily_count.c.country_iso3 == filters.country)
            if filters.province:
                query = query.where(daily_count.c.province_code == filters.province)
            with engine.connect() as conn:
                raw = list(conn.execute(query).mappings())
        grouped = {}
        for row in raw:
            keyword = (row.get("keyword") or "").strip()
            amount = row.get("opinion_count")
            if keyword not in KEYWORD_CATEGORY or amount is None or amount < 0:
                continue
            if filters.pathogens and row.get("pathogen_code") not in filters.pathogens:
                continue
            key = (str(row["stat_date"])[:10], keyword, row.get("country_iso3") or row.get("country") or "未知地区")
            region = row.get("province_code") or row.get("province_name") or ""
            buckets = grouped.setdefault(key, {})
            buckets[region] = buckets.get(region, 0) + int(amount)
        totals = {}
        for (day, keyword, country), regions in grouped.items():
            value = regions.get("", sum(regions.values()))
            totals.setdefault(keyword, {})[day] = totals.setdefault(keyword, {}).get(day, 0) + value
    totals = {name: counts for name, counts in totals.items()
              if any(start.isoformat() <= day <= end.isoformat() for day in counts)}
    if allowed_keywords is not None:
        totals = {name: counts for name, counts in totals.items() if name in allowed_keywords}
    keyword_options = list(KEYWORD_OPTIONS)
    if selected_keyword:
        totals = {name: counts for name, counts in totals.items() if name == selected_keyword}
    if include_history:
        signature = json.dumps({"series": totals, "keyword_options": keyword_options, "keyword": selected_keyword,
                                "query_version": 6, "horizon": HORIZON, "dictionary_version": DICTIONARY_VERSION, "explicit_range": explicit_range,
                                "country": filters.country, "province": filters.province,
                                "pathogens": sorted(filters.pathogens), "start": start.isoformat(),
                                "end": end.isoformat(), "today": today.isoformat(),
                                "model": MODEL_VERSION, "rule": RULE_VERSION}, sort_keys=True, ensure_ascii=False)
        run_id = hashlib.sha256(signature.encode()).hexdigest()
        with engine.connect() as conn:
            cached = conn.execute(select(volume_warning_run.c.payload).where(volume_warning_run.c.id == run_id)).scalar()
        if cached:
            return json.loads(cached)
    items = []
    for keyword, counts in sorted(totals.items()):
        dates = sorted(counts)
        history = []
        cursor = max(training_start, date.fromisoformat(dates[0]))
        continuous = []
        complete_date = None
        thresholds = {}

        def threshold_for(day):
            year = season_year(day)
            if year not in thresholds:
                thresholds[year] = complete_mem_threshold(counts, day)
            reference = thresholds[year]
            return reference if len(reference["thresholds"]) == 4 else available_mem_threshold(counts, day, reference)

        while cursor <= end:
            day = cursor.isoformat()
            value = counts.get(day)
            partial = cursor >= today
            if not partial:
                if value is None:
                    continuous = []
                else:
                    continuous.append(value)
                    complete_date = day
            state = (anomaly(continuous, threshold_for(cursor))
                     if include_history and cursor >= start and value is not None and not partial else None)
            if include_history and cursor >= start:
                history.append({"date": day, "value": value, "partial": partial,
                                "weekly_value": state["weekly_value"] if state else None,
                                "previous_week_value": state["previous_week_value"] if state else None,
                                "weekly_change": state["weekly_change"] if state else None,
                                "weekly_growth": state["weekly_growth"] if state else None,
                                "baseline": state["baseline"] if state else None,
                                "alert_threshold": state["alert_threshold"] if state else None,
                                "warning_grade": state["warning_grade"] if state else None,
                                "thresholds": state["thresholds"] if state else [],
                                "level": state["level"] if state else "insufficient"})
            cursor += timedelta(days=1)
        offset = 1 if explicit_range and end == today else 0
        origin = date.fromisoformat(complete_date) if complete_date else end
        result = analyse(continuous, threshold_for(origin), HORIZON + offset)
        last_complete = next((point for point in reversed(history) if not point["partial"] and point["value"] is not None), None)
        stale_days = (today - date.fromisoformat(complete_date)).days if complete_date else None
        stale = stale_days is None or stale_days > 2
        if not continuous:
            result = {**result, "reason": "最新日期无完整观测或存在缺口，不将缺失值当作零"}
        forecasts = [{**point, "date": (date.fromisoformat(complete_date) + timedelta(days=point["horizon"])).isoformat()}
                     for point in result.pop("forecast")]
        if explicit_range:
            forecasts = [point for point in forecasts if point["date"] > end.isoformat()]
        if not include_history:
            items.append({"keyword": keyword, "forecast": forecasts})
            continue
        items.append({"keyword": keyword, "category": KEYWORD_CATEGORY[keyword], "history": history, "current": last_complete["value"] if last_complete else None,
                      "current_date": complete_date, "continuous_days": len(continuous), "stale": stale,
                      "lag_days": stale_days, **result, "forecast": forecasts})
    if not include_history:
        return {"items": items}
    created = datetime.now(timezone.utc).isoformat()
    data = {"run_id": run_id, "generated_at": created, "data_as_of": max((day for counts in totals.values() for day in counts), default=None),
            "country": filters.country, "province": filters.province, "granularity": "day", "horizon": HORIZON, "warning_window": "rolling_7_days", "threshold_unit": "count_per_7_days",
            "query_start": start.isoformat(), "query_end": end.isoformat(), "keyword_options": keyword_options,
            "keyword_dictionary": list(KEYWORD_DICTIONARY), "dictionary_version": DICTIONARY_VERSION,
            "model_version": MODEL_VERSION, "rule_version": RULE_VERSION, "items": items,
            "interval_label": "滚动回测绝对误差的经验90%分位误差带（非已校准覆盖率）",
            "alert_count": sum(item["level"] == "alert" and not item["stale"] for item in items),
            "watch_count": 0}
    with write_transaction(engine) as conn:
        inserted = conn.execute(insert(volume_warning_run).values(
            id=run_id, created_at=created, data_as_of=data["data_as_of"], model_version=MODEL_VERSION,
            rule_version=RULE_VERSION, payload=json.dumps(data, ensure_ascii=False)).on_conflict_do_nothing())
        if inserted.rowcount:
            forecasts = [{"run_id": run_id, "keyword": item["keyword"], "origin_date": item["current_date"],
                          "target_date": point["date"], "predicted_count": point["value"],
                          "lower_count": point["lower"], "upper_count": point["upper"], "model": item["model"]}
                         for item in items for point in item["forecast"]]
            alerts = [{"run_id": run_id, "keyword": item["keyword"], "stat_date": item["current_date"],
                       "level": item["level"], "actual_count": item["weekly_value"], "baseline": item["baseline"],
                       "watch_threshold": item["watch_threshold"], "alert_threshold": item["alert_threshold"],
                       "reason": item["reason"]} for item in items if item["level"] == "alert"]
            if forecasts:
                conn.execute(volume_warning_forecast.insert(), forecasts)
            if alerts:
                conn.execute(volume_warning_alert.insert(), alerts)
    return data
