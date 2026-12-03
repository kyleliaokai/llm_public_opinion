import math
from statistics import mean, stdev

MODEL_VERSION = "keyword-daily-v2"
RULE_VERSION = "rolling-week-growth-v1"
MIN_HISTORY = 14
HORIZON = 7
WEEK = 7
MIN_BASELINE_WEEKS = 4
MAX_BASELINE_WEEKS = 8
LOOKBACK_DAYS = WEEK * (MAX_BASELINE_WEEKS + 2)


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
    for origin in range(max(MIN_HISTORY, len(values) - 28), len(values)):
        predicted = predict(values[:origin], model, horizon)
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


def weekly_threshold(observed: list[int]) -> dict:
    weeks = [sum(observed[-WEEK * (offset + 1):len(observed) - WEEK * offset])
             for offset in range(min(len(observed) // WEEK, MAX_BASELINE_WEEKS))]
    if len(weeks) < MIN_BASELINE_WEEKS:
        return {"baseline": None, "watch_threshold": None, "alert_threshold": None}
    baseline = mean(weeks)
    return {"baseline": baseline, "watch_threshold": None,
            "alert_threshold": round(baseline + 3 * max(1.0, stdev(weeks)), 6)}


def classify_week(current: int | None, previous: int | None, threshold: float | None) -> dict:
    change = current - previous if current is not None and previous is not None else None
    growth = change / previous if change is not None and previous else None
    details = {"weekly_value": current, "previous_week_value": previous,
               "weekly_change": change, "weekly_growth": growth}
    if current is None or previous is None or threshold is None:
        return {**details, "level": "insufficient", "reason": "周声量或历史基线不足"}
    if current <= threshold:
        return {**details, "level": "normal", "reason": "周声量未超过阈值"}
    if current > previous:
        return {**details, "level": "alert", "reason": "周声量超过阈值，且较前7天上升"}
    return {**details, "level": "watch", "reason": "声量偏高，未继续上升"}


def anomaly(values: list[int]) -> dict:
    status = weekly_threshold(values[:-2 * WEEK])
    current = sum(values[-WEEK:]) if len(values) >= WEEK else None
    previous = sum(values[-2 * WEEK:-WEEK]) if len(values) >= 2 * WEEK else None
    return {**status, **classify_week(current, previous, status["alert_threshold"])}


def analyse(values: list[int], horizon: int = HORIZON) -> dict:
    status = {**anomaly(values), "forecast_threshold": weekly_threshold(values[:-2 * WEEK])["alert_threshold"]}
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
        state = classify_week(sum(projected[-WEEK:]), sum(projected[-2 * WEEK:-WEEK]), status["forecast_threshold"])
        forecasts.append({"horizon": point["horizon"], "value": value,
                          "lower": max(0, value - radius) if radius is not None else None,
                          "upper": value + radius if radius is not None else None,
                          **state})
    return {**status, "model": model, "forecast": forecasts, "backtest": candidates[model]}
