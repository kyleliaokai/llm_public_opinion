from datetime import date
from unittest.mock import Mock

import duckdb
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.core.filters import Filters
from app.dicts.repo import load_normalizer
from app.embedded.providers import EmbeddedResults
from app.embedded.store import CURRENT, Snapshot
from app.providers.opinions import query_result_opinions
from tests.test_true_news import filters, news_source  # shared MySQL SQL reference fixture


@pytest.fixture
def local_news(news_source):
    reference, connection = news_source
    with duckdb.connect() as db:
        db.execute('CREATE TABLE news(scope VARCHAR,_id VARCHAR,pub_time VARCHAR,headline VARCHAR,summry VARCHAR,'
                   'keyword VARCHAR,country VARCHAR,province VARCHAR,source VARCHAR,pub_type VARCHAR,doc_url VARCHAR,'
                   'classification_label VARCHAR,content VARCHAR)')
        for scope in ('domestic', 'overseas'):
            for row in connection.execute(f'SELECT * FROM {scope}'):
                db.execute('INSERT INTO news VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)', [scope, *tuple(row)])
        snapshot = Snapshot(db, {'id': 'snapshot-one', 'rows': {'news': 6}})
        token = CURRENT.set(snapshot)
        try:
            source = EmbeddedResults(Settings(_env_file=None))
            source._conn = Mock(side_effect=AssertionError('Local news must never connect to MySQL'))
            source.query = Mock(side_effect=AssertionError('Local news must never issue remote queries'))
            yield reference, source, db, snapshot
        finally:
            CURRENT.reset(token)


def test_local_news_matches_existing_filters_sorting_and_pagination(engine, local_news):
    reference, source, _, _ = local_news
    code = load_normalizer(engine).pathogens('流感')[0][0]
    for selected, scope, query in [
        (filters(), 'all', None), (filters(), 'domestic', None), (filters(), 'overseas', None),
        (filters(country='CHN', province='110000', pathogens=(code,)), 'all', '医院'),
    ]:
        expected = query_result_opinions(engine, reference, selected, scope, query, 20, None)
        actual = query_result_opinions(engine, source, selected, scope, query, 20, None)
        assert actual['items'] == expected['items']
    first = query_result_opinions(engine, source, filters(), 'all', None, 1, None)
    second = query_result_opinions(engine, source, filters(), 'all', None, 1, first['next_cursor'])
    assert [first['items'][0]['headline'], second['items'][0]['headline']] == ['美国流感消息', '医院流感通报']
    source.query.assert_not_called()
    source._conn.assert_not_called()


def test_local_news_keeps_unknowns_null_ids_duplicates_and_case_insensitive_search(engine, local_news):
    _, source, db, _ = local_news
    for _ in range(2):
        db.execute('INSERT INTO news(scope,_id,pub_time,headline,keyword,country,classification_label,content) '
                   "VALUES ('domestic',NULL,'2026-12-07 13:00:00','TEST headline','流感',NULL,'真','Body search')")
    first = query_result_opinions(engine, source, filters(), 'domestic', 'test', 1, None)
    second = query_result_opinions(engine, source, filters(), 'domestic', 'test', 1, first['next_cursor'])
    assert len(first['items']) == len(second['items']) == 1
    assert first['items'][0]['id'] != second['items'][0]['id']
    assert first['items'][0]['country'] is None
    found = query_result_opinions(engine, source, filters(), 'domestic', 'BODY', 20, None)
    assert len(found['items']) == 2


def test_local_news_normalizes_accented_country_aliases(engine, local_news):
    _, source, db, _ = local_news
    db.execute('INSERT INTO news(scope,_id,pub_time,headline,keyword,country,classification_label) '
               "VALUES ('overseas','mexico','2026-12-07 12:00:00','Mexico news','流感','México','真')")
    found = query_result_opinions(engine, source, filters(country='MEX'), 'all', None, 20, None)
    assert len(found['items']) == 1 and found['items'][0]['country'] == 'MEX'


def test_local_news_does_not_fall_back_when_not_ready_and_rejects_old_version_cursor(engine, local_news):
    _, source, _, snapshot = local_news
    first = query_result_opinions(engine, source, filters(), 'all', None, 1, None)
    snapshot.manifest['id'] = 'snapshot-two'
    with pytest.raises(ValueError, match='翻页位置无效'):
        query_result_opinions(engine, source, filters(), 'all', None, 1, first['next_cursor'])
    snapshot.manifest['rows'] = {}
    with pytest.raises(HTTPException, match='本地新闻副本正在准备'):
        query_result_opinions(engine, source, filters(), 'all', None, 20, None)


def test_empty_local_news_is_ready_and_search_keeps_full_text_beyond_display_limit(engine, local_news):
    _, source, db, snapshot = local_news
    db.execute('DELETE FROM news')
    snapshot.manifest['rows']['news'] = 0
    assert query_result_opinions(engine, source, filters(), 'all', None, 20, None)['items'] == []
    headline = 'A' * 2100 + 'needle'
    db.execute('INSERT INTO news(scope,_id,pub_time,headline,content,classification_label) VALUES (?,?,?,?,?,?)',
               ['domestic', 'long', '2026-12-07 13:00:00', headline, 'B' * 3000 + 'bodyneedle', '真'])
    for query in ('needle', 'BODYNEEDLE'):
        result = query_result_opinions(engine, source, filters(), 'all', query, 20, None)
        assert len(result['items']) == 1
        assert result['items'][0]['headline'] == headline[:2000]
