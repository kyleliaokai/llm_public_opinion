from datetime import date, timedelta
from unittest.mock import Mock

from app.analytics.volume_warning import LOOKBACK_DAYS, WEEK, anomaly
from app.providers.forecast_observations import _history_window_lookup, hydrate_rows


def legacy_values(counts, stamp):
    cursor, values = date.fromisoformat(stamp), []
    while cursor.isoformat() in counts and len(values) <= LOOKBACK_DAYS:
        values.append(counts[cursor.isoformat()])
        cursor -= timedelta(days=1)
    return values[::-1]


def test_indexed_windows_preserve_grades_forecast_sums_and_capped_continuity():
    start = date(2015, 1, 1)
    counts = {(start + timedelta(days=i)).isoformat(): (i * 7) % 17 for i in range(LOOKBACK_DAYS + 60)}
    # Include explicit zero, leap day, gaps, short runs, and a run beyond the original cap.
    for day in ('2015-01-04', '2015-01-20'):
        counts.pop(day)
    window = _history_window_lookup(counts)
    reference = dict(thresholds=[10, 20, 40, 80], alert_threshold=10)
    for stamp in [*(str(start + timedelta(days=i)) for i in range(35)),
                  '2016-02-29', str(start + timedelta(days=LOOKBACK_DAYS + 59)), '2026-12-01']:
        original = legacy_values(counts, stamp)
        values, days = window(stamp)
        assert values == original[-2 * WEEK:]
        assert days == len(original)
        assert anomaly(values, reference) == anomaly(original, reference)
        projected, legacy_projected = list(values), list(original)
        for prediction in range(14):
            projected.append(prediction)
            legacy_projected.append(prediction)
            assert sum(projected[-WEEK:]) == sum(legacy_projected[-WEEK:])
            assert sum(projected[-2 * WEEK:-WEEK]) == sum(legacy_projected[-2 * WEEK:-WEEK])


def test_hydration_reads_early_history_and_preserves_saved_prediction_grades(monkeypatch):
    import app.providers.forecast_observations as module
    start, end = date(2015, 1, 1), date(2026, 12, 7)
    counts = {'2015-01-01': 0, '2015-01-02': 4, '2026-12-07': 9}
    reference = dict(thresholds=[10, 20, 40, 80], alert_threshold=10)
    monkeypatch.setattr(module, 'load_normalizer', lambda engine: None)
    monkeypatch.setattr(module, 'aggregate_series', lambda *args: {('CHN', '', '流感'): counts})
    monkeypatch.setattr(module, 'fill_published_zero_days', lambda series, days: series)
    monkeypatch.setattr(module, 'mem_threshold', lambda *args: reference)
    source = Mock()
    source.warning_observation_data.return_value = ([], [])
    row = dict(origin_date=end, keyword='流感', generated_at='published', payload={
        '_forecast_columns': True, 'forecast': [dict(date='2026-12-08', value=10, warning_grade=5, horizon=1)],
    })
    result = hydrate_rows(source, [row], 'CHN', None, start, end)
    assert source.warning_observation_data.call_args.args[-2] <= start
    assert result[0]['payload']['observation']['value'] == 0
    assert result[1]['payload']['observation']['value'] == 4
    assert result[-1]['payload']['forecast'][0]['warning_grade'] == 5
    assert result[-1]['payload']['forecast'][0]['value'] == 10
    assert row['payload']['_forecast_columns']  # Caller data was not mutated.


def test_warning_response_preserves_json_contract(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import warning
    from app.core.filters import Filters, FilterContext, parse_filters
    app = FastAPI()
    app.include_router(warning.router)
    app.state.engine = app.state.settings = app.state.results = app.state.volume_warning_cache = None
    filters = Filters((), 'CHN', None, date(2015, 1, 1), date(2026, 12, 7))
    app.dependency_overrides[parse_filters] = lambda: FilterContext(filters, None, filters.end)
    data = {'data_as_of': '2026-12-07', 'items': [{'keyword': '流感', 'history': [
        {'date': '2015-01-01', 'value': 0}, {'date': '2015-01-02', 'value': None},
    ]}]}
    monkeypatch.setattr(warning, 'published_volume_warning', lambda *args, **kwargs: data)
    with TestClient(app) as client:
        response = client.get('/api/warning/volume?history_mode=observed')
        assert response.status_code == 200
        assert response.json()['data'] == data
        assert response.json()['meta']['as_of'] == '2026-12-07'
        assert response.headers['content-type'] == 'application/json'


def test_flat_snapshot_reads_only_first_historical_forecast_without_second_full_scan(monkeypatch):
    import json
    import duckdb
    import app.providers.forecast_observations as observations
    from app.analytics.volume_publication import SCHEMA_VERSION
    from app.analytics.volume_warning import MODEL_VERSION, RULE_VERSION
    from app.core.config import Settings
    from app.dicts.volume_keywords import DICTIONARY_VERSION
    from app.embedded.providers import EmbeddedResults
    from app.embedded.store import CURRENT, Snapshot

    captured = []
    monkeypatch.setattr(observations, 'hydrate_rows', lambda source, rows, *args, **kwargs: captured.extend(rows) or rows)
    with duckdb.connect() as db:
        db.execute('CREATE TABLE warnings(country_code VARCHAR,province_code VARCHAR,keyword VARCHAR,origin_date DATE,'
                   'schema_version INTEGER,model_version VARCHAR,rule_version VARCHAR,dictionary_version VARCHAR,'
                   'payload VARCHAR,generated_at VARCHAR)')
        for stamp in (date(2026, 12, 3), date(2026, 12, 5), date(2026, 12, 7)):
            forecast = [dict(date=str(stamp+timedelta(days=i)), value=i, warning_grade=2, horizon=i) for i in range(1, 15)]
            payload = json.dumps({'_forecast_columns': True, 'forecast': forecast})
            db.execute('INSERT INTO warnings VALUES (?,?,?,?,?,?,?,?,?,?)',
                       ['CHN', '', '流感', stamp, SCHEMA_VERSION, MODEL_VERSION, RULE_VERSION,
                        DICTIONARY_VERSION, payload, 'published'])
        token = CURRENT.set(Snapshot(db, {}))
        try:
            source = EmbeddedResults(Settings(_env_file=None))
            source.query_local = Mock(wraps=source.query_local)
            _, rows = source.volume_warning_rows('CHN', None, ['流感'], date(2015, 1, 1), date(2026, 12, 7))
            assert [len(row['payload']['forecast']) for row in rows] == [1, 1, 14]
            assert all(row['payload']['_forecast_columns'] for row in rows)
            assert source.query_local.call_count == 2  # bounds plus one projected scan
            assert rows[0]['payload']['forecast'][0]['warning_grade'] == 2
            _, summary = source.volume_warning_rows('CHN', None, ['流感'], date(2015, 1, 1), date(2026, 12, 7), include_history=False)
            assert len(summary) == 1 and len(summary[0]['payload']['forecast']) == 14
        finally:
            CURRENT.reset(token)
