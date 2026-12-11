from collections import Counter
import json
from pathlib import Path
from unittest.mock import Mock

import duckdb
import pytest

from app.core.config import Settings
from app.embedded.build import build_snapshot, refresh_delay
from app.sync.source import MySQLSource


@pytest.fixture
def source_connection(monkeypatch):
    records = {
        'domestic': [dict(_id='one', pub_time='2026-12-07 12:00:00', headline='真实通报', summry=None,
                          keyword='流感', country='中国', province='北京市', source='test', pub_type='news',
                          doc_url=None, classification_label='真', content='完整正文'),
                     dict(_id='two', pub_time='2026-12-07 13:00:00', classification_label='假')],
        'overseas': [dict(_id=None, pub_time='2026/12/06 12:00:00', headline=None, summry='summary',
                          keyword=None, country='México', province=None, source=None, pub_type=None,
                          doc_url=None, classification_label='真', content=None)],
    }
    state = {'mismatch': False}
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def execute(self, sql, params=()):
            self.rows = []
            if sql.startswith('SHOW COLUMNS'):
                self.rows = [{'Field': name} for name in ('country_code', 'province_code', 'keyword', 'origin_date',
                    'schema_version', 'model_version', 'rule_version', 'dictionary_version', 'payload', 'generated_at')]
            for scope, values in records.items():
                if f'`public_opinion_{scope}`' not in sql:
                    continue
                if 'COUNT(*) AS amount' in sql:
                    assert 'WHERE classification_label=%s' in sql and params == ('真',)
                    self.rows = [dict(amount=sum(row['classification_label'] == '真' for row in values)
                                      + int(state['mismatch'] and scope == 'domestic'))]
                elif 'GROUP BY day' in sql:
                    days = Counter(row['pub_time'].replace('/', '-')[:10] for row in values)
                    self.rows = [dict(day=day, total=total) for day, total in days.items()]
                else:
                    assert 'WHERE classification_label=%s' in sql and params == ('真',)
                    self.rows = [dict(row) for row in values if row['classification_label'] == '真']
        def fetchmany(self, size):
            result, self.rows = self.rows[:size], self.rows[size:]
            return result
        def fetchall(self): return self.rows
        def fetchone(self): return self.rows[0]
    connection = Mock()
    connection.cursor.side_effect = lambda *args: Cursor()
    monkeypatch.setattr(MySQLSource, '_conn', lambda source: connection)
    return records, state


def test_hourly_snapshot_includes_all_true_news_and_keeps_whole_table_inventory(engine, tmp_path, source_connection):
    settings = Settings(_env_file=None, local_db_path=engine.url.database, embedded_directory=str(tmp_path/'snapshots'))
    result = build_snapshot(settings, engine)
    assert result['rows']['news'] == 2
    assert result['true_news_rows'] == {'domestic': 1, 'overseas': 1}
    assert refresh_delay(settings, engine) > 3500
    with duckdb.connect(str(Path(settings.embedded_directory)/result['file']), read_only=True) as db:
        assert db.execute("SELECT COUNT(*) FROM news WHERE classification_label<>'真'").fetchone()[0] == 0
        assert db.execute('SELECT SUM(total) FROM news_daily').fetchone()[0] == 3
        assert db.execute("SELECT content FROM news WHERE _id='one'").fetchone()[0] == '完整正文'


def test_incomplete_news_import_preserves_the_previously_published_snapshot(engine, tmp_path, source_connection):
    _, state = source_connection
    settings = Settings(_env_file=None, local_db_path=engine.url.database, embedded_directory=str(tmp_path/'snapshots'))
    first = build_snapshot(settings, engine)
    manifest = Path(settings.embedded_directory)/'current.json'
    before = manifest.read_bytes()
    state['mismatch'] = True
    with pytest.raises(ValueError, match='News replica count differs'):
        build_snapshot(settings, engine)
    assert manifest.read_bytes() == before
    assert (Path(settings.embedded_directory)/first['file']).is_file()
    assert json.loads(before)['rows']['news'] == 2
