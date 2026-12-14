import sqlite3
from datetime import date

import pytest

from app.core.config import Settings
from app.core.filters import Filters
from app.dicts.repo import load_normalizer
from app.providers.opinions import query_result_opinions
from app.providers.results import ResultSource


@pytest.fixture
def news_source():
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.create_function('FIND_IN_SET', 2, lambda word, words: int(word in (words or '').split(',')))
    for table in ('domestic', 'overseas'):
        connection.execute(f'CREATE TABLE {table} (_id TEXT,pub_time TEXT,headline TEXT,summry TEXT,'
                           'keyword TEXT,country TEXT,province TEXT,source TEXT,pub_type TEXT,doc_url TEXT,classification_label TEXT,content TEXT)')
    rows = [
        ('domestic', 'true-cn', '2026-12-03 12:00:00', '医院流感通报', '中国', '北京市', '真'),
        ('domestic', 'false-cn', '2026-12-07 12:00:00', '较新的假消息', '中国', '北京市', '假'),
        ('domestic', 'uncertain', '2026-12-06 12:00:00', '存疑消息', '中国', '北京市', '存疑'),
        ('overseas', 'true-us', '2026/12/05 12:00:00', '美国流感消息', '美国', '', '真'),
        ('overseas', 'unclassified', '2026-12-07 13:00:00', '未分类消息', '美国', '', None),
        ('domestic', 'old', '2025-12-07 12:00:00', '范围外旧消息', '中国', '北京市', '真'),
    ]
    for table, identifier, stamp, headline, country, province, label in rows:
        connection.execute(f'INSERT INTO {table} (_id,pub_time,headline,summry,keyword,country,province,source,pub_type,doc_url,classification_label) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                           (identifier, stamp, headline, '', '流感', country, province, '测试来源', 'news', None, label))
    source = ResultSource(Settings(_env_file=None, mysql_database='main', mysql_domestic_table='domestic',
                                   mysql_overseas_table='overseas'))

    def query(sql, params=()):
        sql = sql.replace('%s', '?').replace('LEFT(headline, 2000)', 'substr(headline,1,2000)')
        sql = sql.replace('LEFT(summry, 2000)', 'substr(summry,1,2000)')
        return [dict(row) for row in connection.execute(sql, params)]

    source.query = query
    yield source, connection
    connection.close()


def filters(**kwargs):
    return Filters(kwargs.get('pathogens', ()), kwargs.get('country'), kwargs.get('province'),
                   date(2026, 12, 1), date(2026, 12, 7))


def test_only_true_news_from_both_tables_in_descending_date_order(engine, news_source):
    source, _ = news_source
    result = query_result_opinions(engine, source, filters(), 'all', None, 20, None)
    assert [item['headline'] for item in result['items']] == ['美国流感消息', '医院流感通报']
    assert result['next_cursor'] is None


def test_true_news_filter_is_retained_on_next_page(engine, news_source):
    source, _ = news_source
    first = query_result_opinions(engine, source, filters(), 'all', None, 1, None)
    assert first['items'][0]['headline'] == '美国流感消息'
    assert first['next_cursor']
    second = query_result_opinions(engine, source, filters(), 'all', None, 1, first['next_cursor'])
    assert second['items'][0]['headline'] == '医院流感通报'


def test_true_news_preserves_region_pathogen_and_text_filters(engine, news_source):
    source, _ = news_source
    code = load_normalizer(engine).pathogens('流感')[0][0]
    selected = filters(country='CHN', province='110000', pathogens=(code,))
    result = query_result_opinions(engine, source, selected, 'all', '医院', 20, None)
    assert [item['headline'] for item in result['items']] == ['医院流感通报']


def test_no_true_news_returns_empty_instead_of_other_labels(engine, news_source):
    source, connection = news_source
    for table in ('domestic', 'overseas'):
        connection.execute(f'DELETE FROM {table} WHERE classification_label=?', ('真',))
    result = query_result_opinions(engine, source, filters(), 'all', None, 20, None)
    assert result['items'] == []
    assert result['next_cursor'] is None
