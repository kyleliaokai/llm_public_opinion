"""The public prediction table: three parallel arrays for the next fourteen days."""
import json
import math
from datetime import date, timedelta

from .volume_warning import HORIZON

COLUMNS = ('origin_date', 'country_code', 'province_code', 'keyword', 'generated_at',
           'forecast_date', 'forecast_value', 'forecast_warning_grade')
ARRAY_COLUMNS = COLUMNS[-3:]


def array(value):
    result = json.loads(value) if isinstance(value, (str, bytes)) else value
    if result is None:
        return []
    if not isinstance(result, list):
        raise ValueError('Prediction field must contain a JSON array')
    return result


def forecast_points(row):
    dates, values, grades = (array(row.get(name)) for name in ARRAY_COLUMNS)
    if not (len(dates) == len(values) == len(grades)) or len(dates) not in (0, HORIZON):
        raise ValueError('Prediction arrays must have matching lengths of zero or fourteen')
    origin = date.fromisoformat(str(row['origin_date'])[:10])
    points = []
    for offset, (stamp, value, grade) in enumerate(zip(dates, values, grades), 1):
        if stamp != (origin + timedelta(days=offset)).isoformat():
            raise ValueError('Prediction dates must be the fourteen days after origin_date')
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError('Prediction volume must be a finite nonnegative number')
        if isinstance(grade, bool) or not isinstance(grade, int) or not 1 <= grade <= 5:
            raise ValueError('Prediction grade must be an integer from one to five')
        points.append(dict(date=stamp, value=value, warning_grade=grade, horizon=offset,
                           level='alert' if grade >= 2 else 'normal', reason=f'{grade}级', lower=None, upper=None))
    return points


def stored_values(row, stamp):
    points = row['payload']['forecast']
    arrays = [[point[key] for point in points] for key in ('date', 'value', 'warning_grade')]
    check = dict(origin_date=row['origin_date'], **dict(zip(ARRAY_COLUMNS, arrays)))
    forecast_points(check)
    return (row['origin_date'], row['country_code'], row['province_code'], row['keyword'], stamp,
            *(json.dumps(values, ensure_ascii=False, allow_nan=False) for values in arrays))


def response_row(row, categories):
    """Adapt storage fields to the existing HTTP contract without predicting again."""
    if 'payload' in row:
        return row
    points = forecast_points(row)
    return {**row, 'payload': {'_forecast_columns': True, 'keyword': row['keyword'],
            'category': categories.get(row['keyword']), 'current_date': str(row['origin_date'])[:10],
            'forecast': points, 'backtest': [], 'horizon': HORIZON, 'model': None}}
