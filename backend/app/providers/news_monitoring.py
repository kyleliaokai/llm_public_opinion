"""Portable news distributions, independent of machine-local monitor history."""
from datetime import date, timedelta

import pymysql.cursors


def read_news_monitoring(source, normalizer, end, *, connection=None, stopped=lambda: None):
    result = {'daily': [], 'sources': {'domestic': [], 'overseas': []}, 'provinces': [], 'countries': []}
    if end is None:
        return result
    start = end - timedelta(days=119)
    owned = connection is None
    connection = source._conn() if owned else connection
    daily, provinces, countries = {}, {}, {}
    try:
        for scope in ('domestic', 'overseas'):
            sources = {}
            table = source._opinion_tables[scope]
            province = 'province' if scope == 'domestic' else 'NULL AS province'
            for year in range(start.year, end.year + 1):
                for separator in ('-', '/'):
                    stopped()
                    lower = max(start, date(year, 1, 1)).isoformat().replace('-', separator)
                    upper = ((end + timedelta(days=1)).isoformat().replace('-', separator)
                             if end.year == year and end < date(year, 12, 31)
                             else f'{year:04d}{separator}12{separator}32')
                    sql = ("SELECT LEFT(REPLACE(pub_time,'/','-'),10) AS d,source,country,"
                           + province + ',COUNT(*) AS n FROM ' + table
                           + ' WHERE pub_time >= %s AND pub_time < %s GROUP BY d,source,country,province')
                    # Include all classifications: this is ingestion coverage, not true-news selection.
                    with connection.cursor(pymysql.cursors.SSDictCursor) as cursor:
                        source._run(cursor, sql, (lower, upper))
                        while batch := cursor.fetchmany(10000):
                            stopped()
                            for row in batch:
                                amount = int(row['n'])
                                day = str(row['d'])[:10]
                                date.fromisoformat(day)
                                if amount < 0:
                                    raise ValueError('Negative news distribution count')
                                entry = daily.setdefault(day, {'d': day, 'dom': 0, 'ovs': 0})
                                entry['dom' if scope == 'domestic' else 'ovs'] += amount
                                name = row['source'] or '未知来源'
                                sources[name] = sources.get(name, 0) + amount
                                iso, code = normalizer.region(row['country'], row['province'] if scope == 'domestic' else None)
                                if scope == 'domestic' and code:
                                    provinces[code] = provinces.get(code, 0) + amount
                                elif scope == 'overseas' and iso:
                                    countries[iso] = countries.get(iso, 0) + amount
            result['sources'][scope] = [{'name': name, 'n': amount} for name, amount in
                sorted(sources.items(), key=lambda item: (-item[1], item[0]))[:8]]
        result['daily'] = [daily[day] for day in sorted(daily)]
        for name, groups in (('provinces', provinces), ('countries', countries)):
            result[name] = [{'code': code, 'n': amount} for code, amount in
                sorted(groups.items(), key=lambda item: (-item[1], item[0]))]
        return result
    finally:
        if owned:
            connection.close()
