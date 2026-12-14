import math
from datetime import date, timedelta
from functools import lru_cache
from statistics import NormalDist, mean, stdev

import numpy as np

MODEL_VERSION = "keyword-daily-v2"
RULE_VERSION = "mem-five-level-baseline-alert-v2"
GRADE_VERSION = "mem-reference-v3-baseline-alert"
FORECAST_VERSION = "keyword-daily-h14-v1"
MIN_HISTORY = 14
HORIZON = 14
WEEK = 7
MEM_MIN_SEASONS = 2
MEM_MAX_SEASONS = 10
MEM_START_WEEK = 40
MEM_INTENSITY_LEVELS = (0.40, 0.90, 0.975)
LOOKBACK_DAYS = 366 * (MEM_MAX_SEASONS + 1)


def predict(values: list[int], model: str, horizon: int = HORIZON) -> list[int]:
    if model == "seasonal_naive":
        return [values[-7 + step % 7] for step in range(horizon)]
    level = float(values[0])
    for value in values[1:]:
        level = 0.3 * value + 0.7 * level
    return [max(0, round(level))] * horizon


def evaluate(values: list[int], model: str, horizon: int = HORIZON) -> list[dict]:
    errors = [[] for _ in range(horizon)]
    actuals = [[] for _ in range(horizon)]
    levels = []
    if model == "exponential_smoothing" and values:
        level = float(values[0])
        levels.append(level)
        for value in values[1:]:
            level = 0.3 * value + 0.7 * level
            levels.append(level)
    for origin in range(max(MIN_HISTORY, len(values) - 28), len(values)):
        predicted = ([max(0, round(levels[origin - 1]))] * horizon if levels
                     else predict(values[:origin], model, horizon))
        for step, actual in enumerate(values[origin:origin + horizon]):
            errors[step].append(abs(actual - predicted[step]))
            actuals[step].append(actual)
    result = []
    for step, residuals in enumerate(errors):
        ordered = sorted(residuals)
        total = sum(actuals[step])
        result.append({
            "horizon": step + 1, "samples": len(residuals),
            "mae": mean(residuals) if residuals else None,
            "wape": sum(residuals) / total if total else None,
            "error_radius": ordered[math.ceil(0.9 * len(ordered)) - 1] if len(ordered) >= 10 else None,
        })
    return result


def season_year(day: date) -> int:
    year, week, _ = day.isocalendar()
    return year if week >= MEM_START_WEEK else year - 1


@lru_cache(maxsize=512)
def epidemic_period(weeks: tuple[int, ...]) -> tuple[int, int]:
    values = np.asarray(weeks, dtype=float)
    cumulative = np.concatenate(([0.0], np.cumsum(values)))
    starts = []
    percentages = [0.0]
    for length in range(1, len(weeks) + 1):
        totals = cumulative[length:] - cumulative[:-length]
        start = int(np.argmax(totals))
        starts.append(start)
        percentages.append(100 * totals[start] / cumulative[-1])
    positions = np.arange(len(percentages), dtype=float)
    offsets = positions[None, :] - positions[:, None]
    weights = np.exp(-0.5 * offsets ** 2)
    total_weight = weights.sum(axis=1)
    first_moment = (weights * offsets).sum(axis=1)
    second_moment = (weights * offsets ** 2).sum(axis=1)
    weighted = weights @ np.asarray(percentages)
    weighted_offset = (weights * offsets) @ np.asarray(percentages)
    smooth = np.maximum(0, (second_moment * weighted - first_moment * weighted_offset) /
                        (total_weight * second_moment - first_moment ** 2))
    candidates = np.flatnonzero(np.diff(smooth) < 2.8)
    length = max(1, int(candidates[0])) if candidates.size else len(weeks)
    return starts[length - 1], starts[length - 1] + length


def complete_mem_threshold(counts: dict[str, int], as_of: date) -> dict:
    current_season = season_year(as_of)
    seasons = []
    for year in range(current_season - MEM_MAX_SEASONS, current_season):
        cursor = date.fromisocalendar(year, MEM_START_WEEK, 1)
        end = date.fromisocalendar(year + 1, MEM_START_WEEK, 1)
        weeks = []
        while cursor < end:
            values = [counts.get((cursor + timedelta(days=offset)).isoformat()) for offset in range(WEEK)]
            if any(value is None for value in values):
                break
            weeks.append(sum(values))
            cursor += timedelta(days=WEEK)
        if cursor == end and sum(weeks) > 0:
            seasons.append((year, tuple(weeks)))
    result = {"baseline": None, "watch_threshold": None, "alert_threshold": None,
              "intensity_thresholds": [], "thresholds": [], "threshold_method": "MEM",
              "season_start_week": MEM_START_WEEK, "training_seasons": [year for year, _ in seasons],
              "threshold_provisional": False, "threshold_basis": "complete_seasons",
              "grade_version": GRADE_VERSION}
    if len(seasons) < MEM_MIN_SEASONS:
        return result
    points = max(1, round(30 / len(seasons)))
    pre_epidemic = []
    epidemic = []
    for _, weeks in seasons:
        start, end = epidemic_period(weeks)
        pre_epidemic.extend(sorted(weeks[:start], reverse=True)[:points])
        epidemic.extend(sorted(weeks[start:end], reverse=True)[:points])
    if len(pre_epidemic) < 2 or len(epidemic) < 2:
        return result
    return {**result, **_mem_boundaries(pre_epidemic, epidemic)}


def _mem_boundaries(pre_epidemic, epidemic):
    baseline = mean(pre_epidemic)
    epidemic_entry = baseline + NormalDist().inv_cdf(0.95) * (stdev(pre_epidemic) if len(pre_epidemic) > 1 else 0)
    shift = 1 if 0 in epidemic else 0
    logarithms = [math.log(value + shift) for value in epidemic]
    centre = mean(logarithms)
    deviation = stdev(logarithms) if len(logarithms) > 1 else 0
    intensity = [math.exp(centre + NormalDist().inv_cdf(level) * deviation) - shift
                 for level in MEM_INTENSITY_LEVELS]
    # Grade 2 starts just above normal baseline; MEM intensities split grades 3–5.
    boundaries = [round(max(0.0, baseline), 6)]
    for index, value in enumerate(intensity):
        floor = epidemic_entry if index == 0 else boundaries[-1]
        boundaries.append(max(boundaries[-1] + 1.0, round(max(floor, value), 6)))
    return {"baseline": baseline, "alert_threshold": boundaries[0],
            "intensity_thresholds": boundaries[1:], "thresholds": boundaries}


def available_mem_threshold(counts: dict[str, int], as_of: date, reference=None) -> dict:
    """Provisional MEM-style estimates from available weeks, including partial seasons.

    This is explicitly an extension for short/sparse inputs, not a claim that
    the complete-season MEM training requirements have been met. Missing days
    are excluded; observed daily means are scaled to seven-day volume.
    """
    result = dict(reference or complete_mem_threshold({}, as_of))
    weeks = {}
    first = (as_of - timedelta(days=LOOKBACK_DAYS)).isoformat()
    last = as_of.isoformat()
    for stamp, value in counts.items():
        if not first <= stamp <= last:
            continue
        day = date.fromisoformat(stamp)
        monday = day - timedelta(days=day.weekday())
        weeks.setdefault((season_year(day), monday), []).append(value)
    result.update(threshold_provisional=True, threshold_basis="available_weeks",
                  threshold_as_of=last, threshold_observed_days=sum(map(len, weeks.values())))
    if not weeks:
        return result
    seasons = {}
    for (season, _), values in sorted(weeks.items()):
        seasons.setdefault(season, []).append(mean(values) * WEEK)
    points = max(1, round(30 / len(seasons)))
    pre_epidemic, epidemic = [], []
    for values in seasons.values():
        if sum(values) == 0:
            pre_epidemic.append(0)
            epidemic.append(0)
            continue
        start, end = epidemic_period(tuple(values))
        before = values[:start]
        # A short segment may start at its peak. Use its observed lower baseline
        # until a pre-epidemic segment is available; keep the provisional flag.
        pre_epidemic.extend(sorted(before, reverse=True)[:points] or [min(values)])
        epidemic.extend(sorted(values[start:end], reverse=True)[:points])
    return {**result, **_mem_boundaries(pre_epidemic, epidemic),
            "training_seasons": sorted(seasons)}


def mem_threshold(counts: dict[str, int], as_of: date) -> dict:
    reference = complete_mem_threshold(counts, as_of)
    return reference if len(reference["thresholds"]) == 4 else available_mem_threshold(counts, as_of, reference)


def classify_week(current: int | None, previous: int | None, thresholds: list[float]) -> dict:
    change = current - previous if current is not None and previous is not None else None
    growth = change / previous if change is not None and previous else None
    details = {"weekly_value": current, "previous_week_value": previous,
               "weekly_change": change, "weekly_growth": growth}
    if current is None or len(thresholds) != 4:
        reason = "连续7日观测不足" if current is None else "MEM完整历史季节不足"
        return {**details, "level": "insufficient", "warning_grade": None, "reason": reason}
    grade = 1 + sum(current > threshold for threshold in thresholds)
    return {**details, "level": "alert" if grade >= 2 else "normal", "warning_grade": grade,
            "reason": f"{grade}级预警" if grade >= 2 else "1级正常"}


def anomaly(values: list[int], thresholds: dict) -> dict:
    current = sum(values[-WEEK:]) if len(values) >= WEEK else None
    previous = sum(values[-2 * WEEK:-WEEK]) if len(values) >= 2 * WEEK else None
    state = classify_week(current, previous, thresholds["thresholds"])
    observed_days = min(WEEK, len(values))
    warning_value = current
    if current is None and values:
        warning_value = mean(values[-WEEK:]) * WEEK
        grade = classify_week(warning_value, None, thresholds["thresholds"])
        state.update(level=grade["level"], warning_grade=grade["warning_grade"], reason=grade["reason"])
    return {**thresholds, **state, "warning_value": warning_value, "warning_observed_days": observed_days}


def analyse(values: list[int], thresholds: dict, horizon: int = HORIZON) -> dict:
    status = {**anomaly(values, thresholds), "forecast_threshold": thresholds["alert_threshold"]}
    if len(values) < MIN_HISTORY:
        return {**status, "model": None, "forecast": [], "backtest": []}
    candidates = {model: evaluate(values, model, horizon) for model in ("seasonal_naive", "exponential_smoothing")}

    def score(model):
        points = candidates[model]
        samples = sum(point["samples"] for point in points)
        return sum((point["mae"] or 0) * point["samples"] for point in points) / samples if samples else math.inf

    model = min(candidates, key=score)
    forecasts = []
    projected = list(values)
    for value, point in zip(predict(values, model, horizon), candidates[model]):
        projected.append(value)
        radius = point["error_radius"]
        state = classify_week(sum(projected[-WEEK:]), sum(projected[-2 * WEEK:-WEEK]), status["thresholds"])
        forecasts.append({"horizon": point["horizon"], "value": value,
                          "lower": max(0, value - radius) if radius is not None else None,
                          "upper": value + radius if radius is not None else None,
                          **state})
    return {**status, "model": model, "forecast": forecasts, "backtest": candidates[model]}
