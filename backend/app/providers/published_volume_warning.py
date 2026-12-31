"""Read precomputed MySQL predictions. Never run a prediction in an HTTP request."""
import hashlib
import json
from datetime import date, datetime, timedelta, timezone

import pymysql
from fastapi import HTTPException

from app.analytics.volume_warning import FORECAST_VERSION, HORIZON, MODEL_VERSION, RULE_VERSION
from app.analytics.volume_publication import regrade_history
from app.core.date_ranges import latest_three_years
from app.dicts.repo import list_pathogens
from app.dicts.volume_keywords import DICTIONARY_VERSION, KEYWORD_CATEGORY, KEYWORD_DICTIONARY, KEYWORD_OPTIONS
from app.embedded.providers import EmbeddedResults
from app.providers.forecast_observations import observed_history


def _payload(rows, filters, start, end, today, coverage, history_mode='full'):
    grouped = {}
    for row in rows:
        item = json.loads(row["payload"]) if isinstance(row["payload"], str) else row["payload"]
        grouped.setdefault(row["keyword"], {})[str(row["origin_date"])[:10]] = item
    items = []
    origin = min(end, today - timedelta(days=1)).isoformat()
    for keyword, records in sorted(grouped.items()):
        visible = sorted(day for day in records if start.isoformat() <= day <= end.isoformat())
        if not visible and origin not in records:
            continue
        current = records[visible[-1]] if visible else records[origin]
        history = []
        history_dates = ([start + timedelta(days=i) for i in range((end - start).days + 1)] if history_mode == 'full'
                         else [date.fromisoformat(day) for day in visible] if history_mode == 'observed' else [])
        for cursor in history_dates:
            point = records.get(cursor.isoformat())
            history.append(point["observation"] if point else {
                "date": cursor.isoformat(), "value": None, "partial": cursor >= today,
                "weekly_value": None, "previous_week_value": None, "weekly_change": None,
                "weekly_growth": None, "baseline": None, "alert_threshold": None,
                "warning_grade": None, "thresholds": [], "level": "insufficient"})
        history = regrade_history(history, current, current["current_date"])
        batch = records.get(origin)
        forecast = [point for point in batch["forecast"] if point["date"] > end.isoformat()] if batch else []
        forecast_history = []
        if history_mode != 'none':
            for stamp, record in sorted(records.items()):
                first = record.get('forecast_first')
                if first is None:
                    first = next((point for point in record.get('forecast', []) if point.get('horizon') == 1), None)
                if (first and first.get('horizon') == 1
                        and first.get('date') == (date.fromisoformat(stamp) + timedelta(days=1)).isoformat()
                        and start.isoformat() <= first['date'] <= end.isoformat()):
                    forecast_history.append({**first, 'origin_date': stamp})
        lag = (today - date.fromisoformat(current["current_date"])).days
        result = {key: value for key, value in current.items() if key != "observation"}
        result.update(history=history, forecast=forecast, forecast_history=forecast_history, stale=lag > 2, lag_days=lag)
        if not batch:
            result.update(reason="查询截止日对应的预测批次尚未发布", backtest=[])
        items.append(result)
    latest = max((item["current_date"] for item in items), default=None)
    note = None if items else "所选地区、关键词或日期范围尚无已发布的声量预测结果"
    if items and not any(origin in records for records in grouped.values()):
        note = "查询截止日对应的预测批次尚未发布，当前仅展示已发布的历史观测"
    revision = [(str(row["origin_date"]), row["keyword"], str(row["generated_at"])) for row in rows]
    return {"run_id": hashlib.sha256(repr(revision).encode()).hexdigest(),
            "generated_at": max((str(row["generated_at"]) for row in rows), default=""),
            "data_as_of": latest, "country": filters.country, "province": filters.province,
            "granularity": "day", "horizon": HORIZON, "warning_window": "rolling_7_days",
            "threshold_unit": "count_per_7_days", "query_start": start.isoformat(), "query_end": end.isoformat(),
            "keyword_options": list(KEYWORD_OPTIONS), "keyword_dictionary": list(KEYWORD_DICTIONARY),
            "dictionary_version": DICTIONARY_VERSION, "model_version": MODEL_VERSION, "rule_version": RULE_VERSION,
            "items": items, "interval_label": "滚动回测绝对误差的经验90%分位误差带（非已校准覆盖率）",
            "alert_count": sum(item["level"] == "alert" and not item["stale"] for item in items),
            "watch_count": 0, "reason": note, "stale": False,
            "coverage_start": str(coverage["first"])[:10] if coverage.get("first") else None,
            "coverage_end": str(coverage["latest"])[:10] if coverage.get("latest") else None}


def published_volume_warning(engine, settings, source, filters, cache, days=90, explicit_range=False,
                             keyword=None, today=None, allowed_keywords=None, history_mode='full'):
    if history_mode not in {'full', 'observed', 'none'}:
        raise ValueError('Invalid history mode')
    today = today or datetime.now(timezone(timedelta(hours=8))).date()
    selected = keyword.strip() if keyword and keyword.strip() else None
    if selected and selected not in KEYWORD_CATEGORY:
        raise ValueError("请选择词表中的病原或症状")
    if filters.pathogens:
        names = {item["name_zh"] for item in list_pathogens(engine) if item["code"] in filters.pathogens}
        allowed_keywords = names if allowed_keywords is None else names.intersection(allowed_keywords)
    keywords = tuple(sorted(({selected} if selected else set(KEYWORD_CATEGORY)).intersection(
        allowed_keywords if allowed_keywords is not None else KEYWORD_CATEGORY)))
    identity = (settings.mysql_host, settings.mysql_port, settings.mysql_database, settings.mysql_volume_warning_table)
    if isinstance(source, EmbeddedResults):
        identity += (source.snapshot_id(),)
    end = min(filters.end, today)
    key = ("published-volume-forecast-history-v7", FORECAST_VERSION, history_mode, identity, filters.country, filters.province,
           filters.start if explicit_range else None, end if explicit_range else None, days,
           explicit_range, keywords, today, MODEL_VERSION, RULE_VERSION, DICTIONARY_VERSION)

    def load():
        options = {'include_history': False} if history_mode == 'none' else {}
        if explicit_range:
            start = filters.start
            read_start = min(start, today - timedelta(days=1)) if end == today else start
            coverage, rows = source.volume_warning_rows(filters.country, filters.province, keywords, read_start, end, **options)
            query_end = end
        else:
            # Resolve the default range from this result table, independent of global filters.
            coverage, rows = source.volume_warning_rows(filters.country, filters.province, keywords, None, today, **options)
            start, query_end = latest_three_years(coverage.get("latest"), today)
        if selected and keywords and not rows and history_mode != 'none':
            rows = observed_history(source, selected, filters.country, filters.province, start, query_end)
            if rows and not explicit_range:
                start, query_end = latest_three_years(rows[-1]["origin_date"], today)
        result = _payload(rows, filters, start, query_end, today, coverage, history_mode)
        if history_mode != 'full':
            result.update(history_mode=history_mode, history_today=today.isoformat())
        return result

    return _cached_warning(settings, cache, key, load)


def _cached_warning(settings, cache, key, load):
    if settings.offline:
        saved = cache.peek(key)
        if saved is None:
            raise HTTPException(503, "离线模式下没有该筛选的声量预测缓存")
        return {**saved, "stale": True, "reason": "离线模式，展示最近成功查询的声量预测缓存"}
    try:
        return cache.get(key, load)
    except pymysql.MySQLError as exc:
        saved = cache.peek(key)
        if saved is not None:
            return {**saved, "stale": True, "reason": "MySQL 暂不可用，展示最近成功查询的声量预测缓存"}
        if exc.args and exc.args[0] == 1146:
            raise HTTPException(503, "声量预测结果表尚未创建，请先由后台入库脚本发布预测结果") from None
        raise


def published_forecast_warning(engine, settings, source, filters, cache):
    # The overview needs only the saved grades for one forecast batch.
    names = {item["name_zh"] for item in list_pathogens(engine)
             if not filters.pathogens or item["code"] in filters.pathogens}
    keywords = tuple(sorted(names.intersection(KEYWORD_CATEGORY)))
    cutoff = min(filters.end, datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=1))
    snapshot = source.snapshot_id() if isinstance(source, EmbeddedResults) else None
    key = ("overview-forecast-v1", settings.mysql_host, settings.mysql_port, settings.mysql_database,
           settings.mysql_volume_warning_table, snapshot, filters.country, filters.province, cutoff,
           keywords, FORECAST_VERSION, MODEL_VERSION, RULE_VERSION, DICTIONARY_VERSION)

    def load():
        rows = source.volume_warning_country_forecasts(filters.country or "", filters.province, keywords, cutoff)
        items = [json.loads(row["payload"]) if isinstance(row["payload"], str) else row["payload"] for row in rows]
        return {"items": items, "reason": None if items else "查询截止日对应的预测批次尚未发布"}

    return _cached_warning(settings, cache, key, load)
