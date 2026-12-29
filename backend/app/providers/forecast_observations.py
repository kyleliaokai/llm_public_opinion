"""Join saved predictions to observed counts; HTTP reads never fit a forecast."""
from datetime import date

from app.analytics.forecast_table import response_row
from app.analytics.volume_publication import INPUT_POLICY, aggregate_series, fill_published_zero_days
from app.analytics.volume_warning import LOOKBACK_DAYS, WEEK, anomaly, mem_threshold
from app.dicts.repo import load_normalizer
from app.dicts.volume_keywords import KEYWORD_CATEGORY, canonical_keyword


def _history_window_lookup(counts):
    """Index contiguous runs once; grading and rolling volumes need at most 14 values."""
    amounts, positions = [], {}
    previous, length = None, 0
    for stamp in sorted(counts):
        ordinal = date.fromisoformat(stamp).toordinal()
        length = min(length + 1, LOOKBACK_DAYS + 1) if previous == ordinal - 1 else 1
        positions[stamp] = (len(amounts), length)
        amounts.append(counts[stamp])
        previous = ordinal

    def window(stamp):
        found = positions.get(stamp)
        if found is None:
            return [], 0
        index, continuous_days = found
        return amounts[index + 1 - min(continuous_days, 2 * WEEK):index + 1], continuous_days

    return window


def hydrate_rows(source, rows, country, province, start, end, *, include_history=True):
    rows = [response_row(row, KEYWORD_CATEGORY) for row in rows]
    if not any(isinstance(row.get('payload'), dict) and row['payload'].get('_forecast_columns') for row in rows):
        return rows
    keywords = sorted({row['keyword'] for row in rows})
    origins = [date.fromisoformat(str(row['origin_date'])[:10]) for row in rows]
    # Full-history observations must include early dates, even outside the latest MEM training window.
    first = min(start, min(origins)) if include_history else max(origins)
    lower = date.fromordinal(max(1, first.toordinal() - LOOKBACK_DAYS))
    return _join_observations(source, rows, keywords, country, province, lower, start, end, include_history)


def observed_history(source, keyword, country, province, start, end):
    """A newly added keyword may have published counts before its first forecast batch."""
    lower = date.fromordinal(max(1, end.toordinal() - LOOKBACK_DAYS))
    return _join_observations(source, [], [keyword], country, province, min(lower, start), start, end, True)


def _join_observations(source, rows, keywords, country, province, lower, start, end, include_history):
    raw, days = source.warning_observation_data(country, province, keywords, lower, end)
    mapped = aggregate_series(raw, load_normalizer(source._engine), KEYWORD_CATEGORY, canonical_keyword)
    by_keyword = {word: {} for word in keywords}
    for row in rows:
        by_keyword[row['keyword']][str(row['origin_date'])[:10]] = row
    selected = {(country or '', province or '', word): mapped.get((country or '', province or '', word), {})
                for word in keywords}
    series = fill_published_zero_days(selected, days)
    output = []
    for keyword, records in by_keyword.items():
        key = (country or '', province or '', keyword)
        counts = series[key]
        if not records and selected[key].keys().isdisjoint(counts):
            continue
        history_window = _history_window_lookup(counts)
        reference_date = min(end, date.fromisoformat(max(records or counts)))
        reference = mem_threshold(counts, reference_date)
        stamps = set(records)
        if include_history:
            stamps.update(stamp for stamp in counts if str(start) <= stamp <= str(end))
        for stamp in sorted(stamps):
            row = records.get(stamp)
            if row is None:
                row = dict(origin_date=stamp, keyword=keyword, generated_at='',
                           payload=dict(forecast=[], backtest=[], model=None, horizon=14))
            payload = dict(row['payload'])
            payload.pop('_forecast_columns', None)
            values, continuous_days = history_window(stamp)
            status = anomaly(values, reference)
            observation = dict(date=stamp, value=counts.get(stamp), partial=False, **status)
            observation.update(grade_reference_date=str(reference_date), grade_basis='current_mem_retrospective')
            projected = list(values)
            forecasts = []
            for original in payload['forecast']:
                point = dict(original)
                projected.append(point['value'])
                # Preserve the saved grades; only rolling volume is derived for chart display.
                point.update(weekly_value=sum(projected[-WEEK:]) if len(projected)>=WEEK else None,
                             previous_week_value=sum(projected[-2*WEEK:-WEEK]) if len(projected)>=2*WEEK else None)
                forecasts.append(point)
            payload.update(status, keyword=keyword, category=KEYWORD_CATEGORY[keyword], current=counts.get(stamp),
                           current_date=stamp, observation=observation, forecast=forecasts, continuous_days=continuous_days,
                           input_policy=INPUT_POLICY, grade_reference_date=str(reference_date),
                           grade_basis='current_mem_retrospective', forecast_threshold=reference['alert_threshold'])
            output.append({**row, 'payload': payload})
    return sorted(output, key=lambda row: (str(row['origin_date']), row['keyword']))
