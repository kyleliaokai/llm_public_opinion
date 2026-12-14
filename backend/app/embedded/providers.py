import copy
import json
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException

from app.core.date_ranges import latest_three_years
from app.dicts.repo import list_pathogens, list_provinces
from app.embedded.store import current
from app.providers.results import ResultSource
from app.providers.volume import RealVolumeProvider


class EmbeddedResults(ResultSource):
    _bound = None

    def bind(self):
        result = copy.copy(self)
        result._bound = current()
        return result

    @property
    def snapshot(self):
        return self._bound or current()

    def query_local(self, sql, params=()):
        return self.snapshot.query(sql, params)

    def snapshot_id(self):
        return self.snapshot.manifest['id']

    def news_monitoring(self, end):
        if 'news_monitoring' in self.snapshot.manifest:
            return self.snapshot.manifest['news_monitoring']
        # Older complete snapshots stay readable during the first upgraded build.
        return super().news_monitoring(end)

    def news_identity(self):
        return super().news_identity() + ':local-true-news-v1:' + self.snapshot_id()

    def news_rows(self, scope, year, separator, start, end, conditions, values, size, after=None):
        if 'news' not in self.snapshot.manifest.get('rows', {}):
            raise HTTPException(503, '本地新闻副本正在准备，请等待首次完整同步完成')
        if scope not in ('domestic', 'overseas') or separator not in ('-', '/'):
            raise ValueError('Invalid news scope or date separator')
        lower = max(start, date(year, 1, 1)).isoformat().replace('-', separator)
        upper = ((end + timedelta(days=1)).isoformat().replace('-', separator)
                 if end.year == year and end < date(year, 12, 31) else f'{year:04d}{separator}12{separator}32')
        # Adapt the existing alias membership predicate, preserving parameter order.
        mysql_membership = "FIND_IN_SET(%s, REPLACE(REPLACE(LOWER(keyword), ' ', ''), ';', ','))"
        local_membership = "list_position(string_split(REPLACE(REPLACE(LOWER(keyword), ' ', ''), ';', ','), ','), %s)"
        clauses = ['scope=?', 'pub_time>=?', 'pub_time<?', "classification_label='真'"]
        clauses.extend(clause.replace(mysql_membership, local_membership)
                       .replace('LOWER(TRIM(country))', 'strip_accents(LOWER(TRIM(country)))')
                       .replace('LOWER(TRIM(province))', 'strip_accents(LOWER(TRIM(province)))')
                       .replace('LOWER(keyword)', 'strip_accents(LOWER(keyword))')
                       .replace(' LIKE ', ' ILIKE ').replace('%s', '?') for clause in conditions)
        parameters = [scope, lower, upper, *values]
        offset = 0
        if after:
            stamp, identifier, offset = after
            if identifier is None:
                clauses.append('(pub_time<? OR (pub_time=? AND _id IS NULL))')
                parameters.extend([stamp, stamp])
            else:
                clauses.append('(pub_time<? OR (pub_time=? AND (_id<=? OR _id IS NULL)))')
                parameters.extend([stamp, stamp, identifier])
        return self.query_local('SELECT _id,pub_time,LEFT(headline,2000) AS headline,LEFT(summry,2000) AS summary,'
                                'keyword,country,province,source,pub_type,doc_url FROM news WHERE '
                                + ' AND '.join(clauses) + ' ORDER BY pub_time DESC,_id DESC LIMIT ? OFFSET ?',
                                [*parameters, size, offset])

    def remote_daily_counts(self, start, end):
        return self.query_local('SELECT stat_date,scope,keyword,province_name,country,SUM(opinion_count) AS opinion_count '
                                'FROM volume WHERE stat_date BETWEEN ? AND ? GROUP BY ALL', [start, end])

    def daily_counts(self, start, end):
        return self.remote_daily_counts(start, end)

    def table_status(self):
        result = {}
        for dataset in ('domestic', 'overseas'):
            row = self.query_local('SELECT SUM(total) AS rows,MIN(day) AS first,MAX(day) AS latest,COUNT(*) AS days '
                                   'FROM news_daily WHERE dataset=?', [dataset])[0]
            result[dataset] = {**row, 'rows': int(row['rows'] or 0), 'estimated': False}
        row = self.query_local('SELECT COUNT(*) AS rows,MIN(stat_date) AS first,MAX(stat_date) AS latest,'
                               'COUNT(DISTINCT stat_date) AS days FROM volume')[0]
        result['daily_count'] = {**row, 'first': str(row['first']) if row['first'] else None,
                                 'latest': str(row['latest']) if row['latest'] else None, 'estimated': False}
        return result

    def ingest_total(self, dataset):
        if dataset in ('domestic', 'overseas'):
            rows = self.query_local('SELECT SUM(total) AS total FROM news_daily WHERE dataset=?', [dataset])
        else:
            table, amount = {'daily_count': ('volume', 'opinion_count'), 'veracity': ('facts', 'amount')}[dataset]
            rows = self.query_local(f'SELECT SUM({amount}) AS total FROM {table}')
        return {'total': int(rows[0]['total'] or 0), 'estimated': False,
                'updated_at': self.snapshot.manifest['source_snapshot_at']}

    def publication_status(self, dataset):
        if dataset == 'veracity':
            row = self.query_local('SELECT COUNT(*) AS days,SUM(sample_count) AS rows,MIN(stat_date) AS first,'
                                   'MAX(stat_date) AS latest,MAX(updated_at) AS updated_at FROM publication')[0]
        elif dataset == 'volume_warning':
            row = self.query_local('SELECT COUNT(DISTINCT origin_date) AS days,COUNT(*) AS rows,MIN(origin_date) AS first,'
                                   'MAX(origin_date) AS latest,MAX(generated_at) AS updated_at FROM warnings')[0]
        else:
            raise ValueError('Unknown publication dataset')
        return {key: int(value or 0) if key in ('days', 'rows') else str(value) if value is not None else None
                for key, value in row.items()}

    def ingest_daily_series(self, dataset):
        if dataset in ('domestic', 'overseas'):
            rows = self.query_local('SELECT day,total FROM news_daily WHERE dataset=? ORDER BY day', [dataset])
        else:
            table, day, amount = {'veracity': ('facts', 'stat_date', 'SUM(amount)'),
                                   'daily_count': ('volume', 'stat_date', 'SUM(opinion_count)'),
                                   'volume_warning': ('warnings', 'origin_date', 'COUNT(*)')}[dataset]
            rows = self.query_local(f'SELECT CAST({day} AS VARCHAR) AS day,{amount} AS total FROM {table} GROUP BY {day} ORDER BY {day}')
            if dataset == 'veracity':
                values = {row['day']: row['total'] for row in rows}
                for row in self.query_local('SELECT stat_date FROM publication WHERE sample_count=0'):
                    values.setdefault(str(row['stat_date']), 0)
                rows = [dict(day=day, total=total) for day, total in sorted(values.items())]
        for row in rows:
            date.fromisoformat(row['day'])
            if row['total'] < 0:
                raise ValueError('Negative ingestion total')
        return rows

    def ingest_country_volume(self, start, end):
        if start is None:
            latest = self.query_local('SELECT MAX(stat_date) AS latest FROM volume')[0]['latest']
            end = latest or date.today()
            start = end - timedelta(days=119)
        return {'start': start, 'end': end, 'rows': self.query_local(
            'SELECT stat_date,country,SUM(opinion_count) AS total FROM volume WHERE stat_date BETWEEN ? AND ? '
            'GROUP BY stat_date,country ORDER BY stat_date,country', [start, end])}

    def volume_warning_rows(self, country, province, keywords, start, end, *, include_history=True):
        from app.analytics.volume_publication import SCHEMA_VERSION
        from app.analytics.volume_warning import MODEL_VERSION, RULE_VERSION
        from app.dicts.volume_keywords import DICTIONARY_VERSION
        if not keywords:
            return {'first': None, 'latest': None}, []
        where = ('country_code=? AND province_code=? AND schema_version=? AND model_version=? AND rule_version=? '
                 'AND dictionary_version=? AND keyword IN (SELECT unnest(?::VARCHAR[]))')
        values = [country or '', province or '', SCHEMA_VERSION, MODEL_VERSION, RULE_VERSION, DICTIONARY_VERSION, list(keywords)]
        coverage = self.query_local(f'SELECT MIN(origin_date) AS first,MAX(origin_date) AS latest FROM warnings WHERE {where}', values)[0]
        if start is None:
            start, end = latest_three_years(coverage.get('latest'), end)
        origin = min(end, datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=1))
        # One local query returns compact history, retaining complete latest/cutoff predictions.
        projection = ("CASE WHEN origin_date=latest OR origin_date=? THEN payload "
                      "WHEN json_extract(payload,'$._forecast_columns')='true'::JSON THEN "
                      "json_object('_forecast_columns',true,'forecast',CASE "
                      "WHEN json_extract(payload,'$.forecast[0]') IS NULL THEN json_array() "
                      "ELSE json_array(json_extract(payload,'$.forecast[0]')) END) "
                      "ELSE json_object('observation',json_extract(payload,'$.observation'),"
                      "'forecast_first',json_extract(payload,'$.forecast[0]')) END")
        sql = (f'SELECT origin_date,keyword,{projection} AS payload,generated_at FROM '
               f'(SELECT *,MAX(origin_date) OVER(PARTITION BY keyword) AS latest FROM warnings '
               f'WHERE {where} AND origin_date BETWEEN ? AND ?)')
        params = [origin, *values, start - timedelta(days=1) if include_history else start, end]
        if not include_history:
            sql += ' WHERE origin_date=latest OR origin_date=?'
            params.append(origin)
        rows = self.query_local(sql + ' ORDER BY origin_date,keyword', params)
        from app.providers.forecast_observations import hydrate_rows
        # Flat-table snapshots carry a small adapter object, rather than upstream payload.
        for row in rows:
            payload = json.loads(row['payload']) if isinstance(row['payload'], str) else row['payload']
            if payload and payload.get('_forecast_columns'):
                row['payload'] = payload
        if any(isinstance(row['payload'], dict) and row['payload'].get('_forecast_columns') for row in rows):
            # Historical display needs the first saved forecast; only latest/cutoff
            # rows need all fourteen. Keep this projection through hydration.
            rows = hydrate_rows(self, rows, country, province, start, end, include_history=include_history)
        return coverage, rows

    def warning_observation_data(self, country, province, keywords, start, end):
        where = 'keyword IN (SELECT unnest(?::VARCHAR[])) AND stat_date BETWEEN ? AND ?'
        values = [list(keywords), start, end]
        if country:
            where += ' AND country_iso3=?'
            values.append(country)
        if province:
            where += ' AND province_code=?'
            values.append(province)
        rows = self.query_local('SELECT stat_date,keyword,country,province_name,opinion_count FROM volume WHERE '+where, values)
        days = self.query_local('SELECT stat_date FROM publication WHERE stat_date BETWEEN ? AND ?', [start, end])
        return rows, [str(row['stat_date']) for row in days]

    def volume_warning_keyword_coverage(self, country, province):
        from app.providers.warning_coverage import keyword_coverage
        bounds = self.query_local('SELECT MIN(stat_date) AS first,MAX(stat_date) AS latest FROM publication')[0]
        if not bounds['latest']:
            return {'query_start': None, 'query_end': None, 'items': []}
        end = min(date.fromisoformat(str(bounds['latest'])[:10]), date.today())
        start, end = latest_three_years(end, date.today())
        days = self.query_local('SELECT stat_date FROM publication WHERE stat_date BETWEEN ? AND ?', [start, end])
        where, params = ['stat_date<=?'], [end]
        if country:
            where.append('country_iso3=?')
            params.append(country)
        if province:
            where.append('province_code=?')
            params.append(province)
        rows = self.query_local('SELECT keyword,country_iso3,province_code,MIN(stat_date) AS first_record '
                                'FROM volume WHERE '+' AND '.join(where)+' GROUP BY keyword,country_iso3,province_code', params)
        first_seen = {}
        for row in rows:
            keyword, first = row['keyword'], row['first_record']
            if keyword not in first_seen or first < first_seen[keyword]:
                first_seen[keyword] = first
        return keyword_coverage(first_seen, [row['stat_date'] for row in days], date.today())

    def volume_warning_country_forecasts(self, country, province, keywords, origin):
        from app.analytics.volume_publication import SCHEMA_VERSION
        from app.analytics.volume_warning import MODEL_VERSION, RULE_VERSION
        from app.dicts.volume_keywords import DICTIONARY_VERSION
        if not keywords:
            return []
        region = 'country_code=?' if country else "country_code<>''"
        params = ([country] if country else []) + [province or '', origin, SCHEMA_VERSION,
                  MODEL_VERSION, RULE_VERSION, DICTIONARY_VERSION, list(keywords)]
        return self.query_local('SELECT country_code,province_code,keyword,payload FROM warnings '
            f'WHERE {region} AND province_code=? AND origin_date=? AND schema_version=? AND model_version=? '
            'AND rule_version=? AND dictionary_version=? AND keyword IN (SELECT unnest(?::VARCHAR[]))', params)


class EmbeddedVolume(RealVolumeProvider):
    def _rows(self, f, provinces=False):
        codes = self._codes(f)
        conditions = ['stat_date BETWEEN ? AND ?', 'pathogen_code IN (SELECT unnest(?::VARCHAR[]))',
                      'country_iso3 IS NOT NULL', 'opinion_count>=0',
                      "(trim(coalesce(province_name,''))='' OR province_code IS NOT NULL)"]
        params = [f.start, f.end, codes]
        if f.country:
            conditions.append('country_iso3=?')
            params.append(f.country)
        if f.province:
            conditions.append('province_code=?')
            params.append(f.province)
        if provinces:
            conditions.append('province_code IS NOT NULL')
        sql = ('WITH grouped AS (SELECT stat_date,pathogen_code,country_iso3,province_code,SUM(opinion_count) AS amount '
               'FROM volume WHERE ' + ' AND '.join(conditions) + ' GROUP BY ALL) '
               'SELECT CAST(stat_date AS VARCHAR) AS stat_date,pathogen_code,country_iso3,province_code,amount FROM grouped g')
        if not provinces and not (f.country == 'CHN' and f.province):
            sql += (' WHERE province_code IS NULL OR NOT EXISTS (SELECT 1 FROM grouped n WHERE '
                    'n.stat_date=g.stat_date AND n.pathogen_code=g.pathogen_code AND n.country_iso3=g.country_iso3 AND n.province_code IS NULL)')
        return [tuple(row.values()) for row in current().query(sql, params)]


def veracity_summary(engine, filters):
    snapshot = current()
    conditions = ['stat_date BETWEEN ? AND ?', 'stat_date IN (SELECT stat_date FROM publication)']
    params = [filters.start, filters.end]
    for field in ('country', 'province'):
        if getattr(filters, field):
            conditions.append(field + '=?')
            params.append(getattr(filters, field))
    if filters.pathogens:
        conditions.append('list_has_any(codes,?::VARCHAR[])')
        params.append(list(filters.pathogens))
    where = ' AND '.join(conditions)
    groups = snapshot.query(
        "SELECT CASE WHEN GROUPING(stat_date)=0 THEN 'daily' WHEN GROUPING(platform)=0 THEN 'platform' ELSE 'total' END AS kind,"
        "CASE WHEN GROUPING(stat_date)=0 THEN CAST(stat_date AS VARCHAR) WHEN GROUPING(platform)=0 THEN platform ELSE '' END AS key,"
        f'label,SUM(amount) AS amount FROM facts WHERE {where} '
        'GROUP BY GROUPING SETS ((label),(stat_date,label),(platform,label))', params)
    extra = ' WHERE code IN (SELECT unnest(?::VARCHAR[]))' if filters.pathogens else ''
    groups += snapshot.query("SELECT 'pathogen' AS kind,code AS key,label,SUM(amount) AS amount FROM "
                             f'(SELECT unnest(codes) AS code,label,amount FROM facts WHERE {where})'
                             + extra + ' GROUP BY code,label', params + ([list(filters.pathogens)] if filters.pathogens else []))
    def counts():
        return dict(total=0, true=0, false=0, uncertain=0, unknown=0)
    published = snapshot.query('SELECT stat_date FROM publication WHERE stat_date BETWEEN ? AND ? ORDER BY stat_date',
                                [filters.start, filters.end])
    daily = {str(row['stat_date']): {'date': str(row['stat_date']), **counts()} for row in published}
    buckets = {'total': {'': counts()}, 'daily': daily, 'platform': {}, 'pathogen': {}}
    for row in groups:
        target = buckets[row['kind']].setdefault(row['key'], counts())
        amount = int(row['amount'])
        target['total'] += amount
        target[row['label']] += amount
    names = {item['code']: item['name_zh'] for item in list_pathogens(engine)}
    def ranks(kind, names):
        values = [{'name': names.get(key, key), **value, 'rate': value['false']/value['total'] if value['total'] else 0}
                  for key, value in buckets[kind].items()]
        return sorted(values, key=lambda item: (-item['rate'], item['name']))
    coverage = snapshot.query('SELECT MIN(stat_date) AS first,MAX(stat_date) AS latest FROM publication')[0]
    first, latest = (str(coverage[key]) if coverage[key] else None for key in ('first', 'latest'))
    reason = None
    if not published:
        reason = f'所选日期范围没有已发布的真伪数据；可查询范围为 {first} 至 {latest}' if latest else '尚无已发布的全量真伪汇总数据'
    elif not buckets['total']['']['total']:
        reason = '所选日期已发布真伪数据，但当前地区或病原筛选下没有匹配记录'
    expected = (filters.end-filters.start).days+1
    return {'sum': buckets['total'][''], 'daily': list(daily.values()), 'platforms': ranks('platform', {})[:7],
            'pathogens': ranks('pathogen', names), 'completed_days': len(published), 'expected_days': expected,
            'complete': len(published)==expected, 'coverage_start': first, 'coverage_end': latest, 'reason': reason,
            'stale': snapshot.meta()['delayed']}


def symptom_summary(engine, filters, source):
    from app.providers.symptoms import SYMPTOMS
    result = dict(symptoms=list(SYMPTOMS), provinces=[], cells=[], completed_days=0,
                  expected_days=(filters.end-filters.start).days+1, available_cells=0, missing_cells=0,
                  invalid_cells=0, reason=None)
    if filters.country and filters.country != 'CHN':
        return {**result, 'reason': '请选择国内地区'}
    if filters.pathogens:
        return {**result, 'reason': '请将病原筛选切换为全部'}
    result['completed_days'] = source.query_local(
        'SELECT COUNT(DISTINCT stat_date) AS n FROM volume WHERE stat_date BETWEEN ? AND ?', [filters.start, filters.end])[0]['n']
    params = [filters.start, filters.end, list(SYMPTOMS)]
    where = ("stat_date BETWEEN ? AND ? AND scope IN ('china','domestic') AND country_iso3='CHN' "
             'AND province_code IS NOT NULL AND keyword IN (SELECT unnest(?::VARCHAR[]))')
    if filters.province:
        where += ' AND province_code=?'
        params.append(filters.province)
    rows = source.query_local('SELECT province_code,keyword,SUM(opinion_count) AS amount,BOOL_OR(opinion_count<0) AS invalid '
                              f'FROM volume WHERE {where} GROUP BY province_code,keyword', params)
    counts, totals = {}, {}
    for row in rows:
        code, amount, invalid = row['province_code'], int(row['amount']), row['invalid']
        counts.setdefault(code, {})[row['keyword']] = (amount, invalid)
        if not invalid:
            totals[code] = totals.get(code, 0)+amount
    names = {item['code']: item['name_zh'] for item in list_provinces(engine)}
    for code in sorted(counts):
        if code not in names:
            continue
        result['provinces'].append(dict(code=code, name=names[code], n=totals.get(code, 0)))
        for symptom in SYMPTOMS:
            amount, invalid = counts[code].get(symptom, (None, False))
            amount = None if invalid else amount
            result['cells'].append(dict(symptom=symptom, province=code, count=amount, rate=None))
            result['invalid_cells'] += int(invalid)
            result['missing_cells'] += int(amount is None and not invalid)
            result['available_cells'] += int(amount is not None)
    if not result['available_cells']:
        result['reason'] = '暂无症状统计数据'
    return result
