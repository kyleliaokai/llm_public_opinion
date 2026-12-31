"""Portable preparation of daily snapshots; shared with the upstream publisher."""
from collections import defaultdict
from datetime import date, timedelta

from .volume_warning import (FORECAST_VERSION, GRADE_VERSION, HORIZON, LOOKBACK_DAYS, WEEK, analyse, available_mem_threshold, classify_week,
                             complete_mem_threshold, mem_threshold, season_year)

SCHEMA_VERSION = 1
INPUT_POLICY = 'published-days-zero-filled-v1'


def regrade_history(history, reference, reference_date):
    """Retrospective grades use one current MEM reference, not origin-time forecasts.

    Observations and forecasts are never imputed or changed. For an incomplete
    seven-day window, only the grading value is scaled from observed daily mean.
    """
    boundaries = reference.get("thresholds", [])
    if len(boundaries) != 4:
        return [dict(point) for point in history]
    counts = {point["date"]: point["value"] for point in history
              if point.get("value") is not None and not point.get("partial")}
    result = []
    for original in history:
        point = dict(original)
        if point["date"] not in counts:
            result.append(point)
            continue
        day = date.fromisoformat(point["date"])
        observed = [counts[stamp] for offset in range(WEEK)
                    if (stamp := (day - timedelta(days=offset)).isoformat()) in counts]
        value = point.get("weekly_value")
        complete = value is not None
        if not complete:
            value = sum(observed) * WEEK / len(observed)
        state = classify_week(value, None, boundaries)
        point.setdefault("origin_warning_grade", point.get("warning_grade"))
        point.setdefault("origin_thresholds", point.get("thresholds", []))
        point.update(warning_grade=state["warning_grade"], level=state["level"],
                     baseline=reference.get("baseline"), alert_threshold=boundaries[0],
                     thresholds=list(boundaries), grade_reference_date=str(reference_date),
                     grade_basis="current_mem_retrospective", warning_value=value,
                     threshold_provisional=reference.get("threshold_provisional", False),
                     warning_observed_days=WEEK if complete else len(observed))
        result.append(point)
    return result


def regrade_snapshot(payload, observation, reference, reference_date):
    """Apply the selected current-reference grading without rerunning prediction."""
    result = dict(payload)
    boundaries = reference["thresholds"]
    result.update({key: reference[key] for key in (
        "baseline", "watch_threshold", "alert_threshold", "intensity_thresholds", "thresholds",
        "threshold_method", "season_start_week", "training_seasons", "threshold_provisional", "threshold_basis")})
    result.update(observation=observation, warning_grade=observation["warning_grade"],
                  level=observation["level"], forecast_threshold=boundaries[0],
                  reason=f'{observation["warning_grade"]}级', grade_version=GRADE_VERSION,
                  grade_reference_date=str(reference_date), grade_basis="current_mem_retrospective",
                  warning_value=observation["warning_value"],
                  warning_observed_days=observation["warning_observed_days"])
    forecasts = []
    for original in payload["forecast"]:
        point = dict(original)
        state = classify_week(point["weekly_value"], point.get("previous_week_value"), boundaries)
        point.update(warning_grade=state["warning_grade"], level=state["level"], reason=state["reason"],
                     grade_reference_date=str(reference_date), grade_basis="current_mem_retrospective")
        forecasts.append(point)
    result["forecast"] = forecasts
    return result


def aggregate_series(rows, normalizer, categories, resolve_keyword=str.strip):
    """Keep national totals separate from province detail, including explicit zero."""
    buckets = defaultdict(dict)
    for row in rows:
        keyword = resolve_keyword(row.get("keyword") or "")
        amount = row.get("opinion_count")
        if keyword not in categories or amount is None or amount < 0:
            continue
        if int(amount) != amount:
            raise ValueError("声量必须是非负整数")
        day = str(row["stat_date"])[:10]
        date.fromisoformat(day)
        iso, province = normalizer.region(row.get("country"), row.get("province_name"))
        country_key = iso or (row.get("country") or "未知地区")
        region_key = province or (row.get("province_name") or "")
        group = buckets[(day, keyword, country_key, iso)]
        group[region_key] = group.get(region_key, 0) + int(amount)
    series = defaultdict(dict)
    for (day, keyword, country, iso), regions in buckets.items():
        total = regions.get("", sum(regions.values()))
        world = series[("", "", keyword)]
        world[day] = world.get(day, 0) + total
        if iso:
            series[(iso, "", keyword)][day] = total
            for province, amount in regions.items():
                if province and province in normalizer._province.values():
                    series[(iso, province, keyword)][day] = amount
    return dict(series)


def fill_published_zero_days(series, published_days):
    """Expand sparse keyword counts only in memory, over completed source days.

    The input daily-count table omits zero-count groups. A published day with no
    row for an existing region/keyword therefore contributes zero. Unpublished
    days remain absent, and source mappings are never modified.
    """
    days = sorted({str(day)[:10] for day in published_days})
    return {key: {day: counts.get(day, 0) for day in days} for key, counts in series.items()}


def build_snapshot(counts, origin, keyword, category, thresholds=None):
    """No future observations are passed to modelling; gaps restart the series."""
    stamp = origin.isoformat()
    if stamp not in counts:
        return None
    values = []
    cursor = origin
    first = origin - timedelta(days=LOOKBACK_DAYS)
    while cursor >= first and cursor.isoformat() in counts:
        values.append(counts[cursor.isoformat()])
        cursor -= timedelta(days=1)
    values.reverse()
    result = analyse(values, thresholds if thresholds is not None else mem_threshold(counts, origin))
    forecasts = [{**point, "date": (origin + timedelta(days=point["horizon"])).isoformat()}
                 for point in result.pop("forecast")]
    history = {"date": stamp, "value": counts[stamp], "partial": False,
               **{key: result[key] for key in ("weekly_value", "previous_week_value", "weekly_change",
                  "weekly_growth", "baseline", "alert_threshold", "warning_grade", "thresholds", "level",
                  "warning_value", "warning_observed_days")},
               "threshold_provisional": result.get("threshold_provisional", False)}
    return {"keyword": keyword, "category": category, "current": counts[stamp], "current_date": stamp,
            "continuous_days": len(values), **result, "forecast": forecasts, "observation": history,
            "horizon": HORIZON, "forecast_version": FORECAST_VERSION}


def day_snapshots(series, origin, categories, threshold_cache=None):
    threshold_cache = threshold_cache if threshold_cache is not None else {}
    for (country, province, keyword), counts in sorted(series.items()):
        if origin.isoformat() not in counts:
            continue
        key = (country, province, keyword, season_year(origin))
        if key not in threshold_cache:
            threshold_cache[key] = complete_mem_threshold(counts, origin)
        reference = threshold_cache[key]
        if len(reference["thresholds"]) != 4:
            reference = available_mem_threshold(counts, origin, reference)
        payload = build_snapshot(counts, origin, keyword, categories[keyword], reference)
        yield {"origin_date": origin.isoformat(), "country_code": country, "province_code": province,
               "keyword": keyword, "payload": payload}
