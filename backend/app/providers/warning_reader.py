"""Read every requested historical observation, without retransmitting each full forecast."""
import json
from datetime import datetime, timedelta, timezone

import pymysql.cursors


def read_forecast_rows(source, connection, table, where, values, start, end, include_history=True):
    from app.analytics.forecast_table import COLUMNS
    lower = start - timedelta(days=1) if include_history else start
    sql = f"SELECT {','.join(COLUMNS)} FROM {table} WHERE {where} AND origin_date BETWEEN %s AND %s"
    with connection.cursor(pymysql.cursors.DictCursor) as cursor:
        source._run(cursor, sql + ' ORDER BY origin_date,keyword', (*values, lower, end))
        rows = list(cursor.fetchall())
    if not include_history:
        latest = {}
        for row in rows:
            latest[row['keyword']] = max(latest.get(row['keyword'], row['origin_date']), row['origin_date'])
        rows = [row for row in rows if row['origin_date'] in (latest[row['keyword']], end)]
    return rows


def read_warning_rows(source, connection, table, where, values, start, end, include_history=True):
    if not include_history:
        return read_warning_summary(source, connection, table, where, values, start, end)
    rows, latest = [], {}
    with connection.cursor(pymysql.cursors.SSDictCursor) as cursor:
        source._run(cursor, f"SELECT origin_date,keyword,JSON_EXTRACT(payload,'$.observation') AS observation,"
                    f"JSON_EXTRACT(payload,'$.forecast[0]') AS forecast_first,"
                    f"generated_at FROM {table} WHERE {where} AND origin_date BETWEEN %s AND %s", (*values, start - timedelta(days=1), end))
        while batch := cursor.fetchmany(2000):
            for row in batch:
                observation = json.loads(row['observation']) if isinstance(row['observation'], str) else row['observation']
                first = row.get('forecast_first')
                first = json.loads(first) if isinstance(first, str) else first
                rows.append(dict(origin_date=row['origin_date'], keyword=row['keyword'],
                                 generated_at=row['generated_at'], payload={'observation': observation, 'forecast_first': first}))
                stamp = row['origin_date']
                if row['keyword'] not in latest or stamp > latest[row['keyword']]:
                    latest[row['keyword']] = stamp
    if not rows:
        return []
    origin = min(end, datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=1))
    required = {(keyword, stamp) for keyword, stamp in latest.items()} | {(keyword, origin) for keyword in latest}
    # At most two rows per keyword; no long-history JSON bodies in this query.
    predicates = ' OR '.join('(keyword=%s AND origin_date=%s)' for _ in required)
    parameters = [value for pair in sorted(required) for value in pair]
    with connection.cursor(pymysql.cursors.DictCursor) as cursor:
        source._run(cursor, f'SELECT origin_date,keyword,payload FROM {table} WHERE {where} AND ({predicates})',
                    (*values, *parameters))
        details = {(str(row['origin_date']), row['keyword']): row['payload'] for row in cursor.fetchall()}
    for row in rows:
        full = details.get((str(row['origin_date']), row['keyword']))
        if full is not None:
            row['payload'] = full
        elif row['origin_date'] == latest[row['keyword']]:
            raise ValueError('Latest prediction row missing from consistent query snapshot')
    return sorted(rows, key=lambda row: (row['origin_date'], row['keyword']))


def read_warning_summary(source, connection, table, where, values, start, end):
    with connection.cursor(pymysql.cursors.DictCursor) as cursor:
        source._run(cursor, f'SELECT keyword,MAX(origin_date) AS latest FROM {table} WHERE {where} '
                    'AND origin_date BETWEEN %s AND %s GROUP BY keyword', (*values, start, end))
        latest = {row['keyword']: row['latest'] for row in cursor.fetchall()}
        if not latest:
            return []
        origin = min(end, datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=1))
        required = {(keyword, stamp) for keyword, stamp in latest.items()} | {(keyword, origin) for keyword in latest}
        predicates = ' OR '.join('(keyword=%s AND origin_date=%s)' for _ in required)
        parameters = [value for pair in sorted(required) for value in pair]
        source._run(cursor, f'SELECT origin_date,keyword,payload,generated_at FROM {table} WHERE {where} '
                    f'AND origin_date BETWEEN %s AND %s AND ({predicates})', (*values, start, end, *parameters))
        rows = list(cursor.fetchall())
        found = {(row['keyword'], row['origin_date']) for row in rows}
        if not all((keyword, stamp) in found for keyword, stamp in latest.items()):
            raise ValueError('Latest prediction row missing from consistent query snapshot')
        return sorted(rows, key=lambda row: (row['origin_date'], row['keyword']))
