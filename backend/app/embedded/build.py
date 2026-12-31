"""Build a complete immutable snapshot, then atomically publish its manifest."""
import json
import logging
import os
import time
import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path

import pymysql.cursors

from app.dicts.repo import load_normalizer
from app.embedded.store import FORMAT, identity, options
from app.sync.runner import sync_lock
from app.sync.source import MySQLSource

log = logging.getLogger(__name__)


def read_warning_batches(source, connection, table, stopped, batch_size=1000):
    """Drain each bounded result before local insertion, retaining the read snapshot."""
    from app.analytics.volume_publication import SCHEMA_VERSION
    from app.analytics.volume_warning import MODEL_VERSION, RULE_VERSION
    from app.dicts.volume_keywords import DICTIONARY_VERSION
    from app.dicts.volume_keywords import KEYWORD_CATEGORY
    from app.analytics.forecast_table import ARRAY_COLUMNS, response_row
    metadata = {"schema_version": SCHEMA_VERSION, "model_version": MODEL_VERSION,
                "rule_version": RULE_VERSION, "dictionary_version": DICTIONARY_VERSION}
    keys = ("country_code", "province_code", "keyword", "origin_date")
    with connection.cursor(pymysql.cursors.DictCursor) as cursor:
        source._run(cursor, "SHOW COLUMNS FROM " + table)
        available = {row["Field"] for row in cursor.fetchall()}
    fields = [*keys, *metadata, "payload", "generated_at"]
    flat = set(ARRAY_COLUMNS).issubset(available)
    missing = set(fields) - available - metadata.keys() - ({'payload'} if flat else set())
    if missing:
        raise ValueError("Missing prediction fields: " + ",".join(sorted(missing)))
    projection = ",".join([*(name for name in fields if name in available), *(ARRAY_COLUMNS if flat else ())])
    last = None
    while True:
        stopped()
        params = []
        where = ""
        if last is not None:
            clauses = []
            for index, key in enumerate(keys):
                clauses.append("(" + " AND ".join([*(f"{prior}=%s" for prior in keys[:index]), f"{key}>%s"]) + ")")
                params.extend(last[:index+1])
            where = " WHERE " + " OR ".join(clauses)
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            order = ",".join(keys)
            source._run(cursor, f"SELECT {projection} FROM {table}{where} ORDER BY {order} LIMIT %s",
                        (*params, batch_size))
            rows = list(cursor.fetchall())
        if not rows:
            return
        for row in rows:
            for name, value in metadata.items():
                if name not in available:
                    row[name] = value
            if flat:
                adapted = response_row(row, KEYWORD_CATEGORY)
                row['payload'] = json.dumps(adapted['payload'], ensure_ascii=False)
        yield rows
        last = tuple(rows[-1][key] for key in keys)


def now():
    return datetime.now(timezone.utc).isoformat()


def refresh_delay(settings, engine):
    """Avoid rebuilding a fresh snapshot every time the API process restarts."""
    try:
        root = Path(settings.embedded_directory)
        info = json.loads((root / 'current.json').read_text(encoding='utf-8'))
        if (info['format'] != FORMAT or 'news' not in info.get('rows', {}) or 'news_monitoring' not in info
                or info['identity'] != identity(settings)
                or info['dictionary_version'] != load_normalizer(engine).version()
                or Path(info['file']).name != info['file'] or not (root / info['file']).is_file()):
            return 0
        age = (datetime.now(timezone.utc)-datetime.fromisoformat(info['source_snapshot_at'])).total_seconds()
        return max(0, 3600-age) if age >= 0 else 0
    except (OSError, ValueError, KeyError):
        return 0


def build_snapshot(settings, engine, stop=None):
    import duckdb
    import pyarrow as pa

    root = Path(settings.embedded_directory)
    root.mkdir(parents=True, exist_ok=True)
    with sync_lock(engine, 'embedded-build') as acquired:
        if not acquired:
            return None
        identifier = uuid.uuid4().hex
        path = root / (identifier + '.duckdb')
        normalizer = load_normalizer(engine)
        region = lru_cache(maxsize=8192)(normalizer.region)
        pathogens = lru_cache(maxsize=65536)(lambda raw: normalizer.pathogens(raw))
        source = MySQLSource(settings)
        connection = source._conn()
        db = duckdb.connect(str(path), config=options())
        started, counts = time.monotonic(), {}
        manifest = {'format': FORMAT, 'id': identifier, 'file': path.name, 'identity': identity(settings),
                    'dictionary_version': normalizer.version(), 'source_snapshot_at': now()}
        published_ok = False

        def stopped():
            if stop is not None and stop.is_set():
                raise InterruptedError('Snapshot build stopped')

        def table(name):
            return f'`{settings.mysql_database}`.`{getattr(settings, "mysql_" + name + "_table")}`'

        def read(sql, params=(), batch_size=10000):
            with connection.cursor(pymysql.cursors.SSDictCursor) as cursor:
                source._run(cursor, sql, params)
                while batch := cursor.fetchmany(batch_size):
                    stopped()
                    yield batch

        def insert(name, rows, schema):
            db.register('incoming', pa.Table.from_pylist(rows, schema=schema))
            try:
                db.execute(f'INSERT INTO {name} SELECT * FROM incoming').fetchall()
            finally:
                db.unregister('incoming')
            counts[name] = counts.get(name, 0) + len(rows)

        def schema(fields):
            types = {'str': pa.string(), 'date': pa.date32(), 'int': pa.int64(), 'codes': pa.list_(pa.string())}
            return pa.schema([(name, types[kind]) for name, kind in fields])

        try:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
            db.execute('CREATE TABLE publication(stat_date DATE, sample_count BIGINT, revision VARCHAR, updated_at VARCHAR)')
            pub_schema = schema([('stat_date', 'date'), ('sample_count', 'int'), ('revision', 'str'), ('updated_at', 'str')])
            published = {}
            for batch in read(f'SELECT stat_date,sample_count,revision,updated_at FROM {table("publication")} '
                              "WHERE status='published' AND schema_version=2"):
                rows = [{**row, 'sample_count': int(row['sample_count']), 'updated_at': str(row['updated_at'])} for row in batch]
                published.update({row['stat_date']: row['sample_count'] for row in rows})
                insert('publication', rows, pub_schema)

            db.execute('CREATE TABLE facts(stat_date DATE, platform VARCHAR, codes VARCHAR[], label VARCHAR, '
                       'country VARCHAR, province VARCHAR, amount BIGINT)')
            fact_schema = schema([('stat_date', 'date'), ('platform', 'str'), ('codes', 'codes'), ('label', 'str'),
                                  ('country', 'str'), ('province', 'str'), ('amount', 'int')])
            totals = defaultdict(int)
            for batch in read(f'SELECT stat_date,scope,country,province,source,keywords,label,sample_count FROM {table("veracity")}'):
                rows = []
                for raw in batch:
                    iso, province = region(raw['country'], raw['province'] if raw['scope'] != 'overseas' else None)
                    codes, _ = pathogens(';'.join(json.loads(raw['keywords'])))
                    amount = int(raw['sample_count'])
                    if amount < 0:
                        raise ValueError('Negative sample count')
                    totals[raw['stat_date']] += amount
                    rows.append(dict(stat_date=raw['stat_date'], platform=(raw['source'] or '').strip() or '未知来源',
                                     codes=codes, label={'真': 'true', '假': 'false', '存疑': 'uncertain'}.get(raw['label'], 'unknown'),
                                     country=iso, province=province, amount=amount))
                insert('facts', rows, fact_schema)
                if counts['facts'] % 500000 == 0:
                    log.info('embedded facts: %s rows', counts['facts'])
            if any(totals.get(day, 0) != amount for day, amount in published.items()):
                raise ValueError('Facts and publication counts differ')
            manifest['sample_count'] = sum(totals.values())
            log.info('embedded facts validated: %s rows, %s published days', counts.get('facts', 0), len(published))

            db.execute('CREATE TABLE volume(stat_date DATE,scope VARCHAR,keyword VARCHAR,province_name VARCHAR,country VARCHAR,'
                       'opinion_count BIGINT,country_iso3 VARCHAR,province_code VARCHAR,pathogen_code VARCHAR)')
            volume_schema = schema([('stat_date', 'date'), ('scope', 'str'), ('keyword', 'str'), ('province_name', 'str'),
                                    ('country', 'str'), ('opinion_count', 'int'), ('country_iso3', 'str'),
                                    ('province_code', 'str'), ('pathogen_code', 'str')])
            for batch in read('SELECT stat_date,scope,keyword,province_name,country,opinion_count '
                              f'FROM {source.true_volume_table}'):
                rows = []
                for raw in batch:
                    iso, province = region((raw['country'] or '').strip(), (raw['province_name'] or '').strip())
                    codes, missed = pathogens(raw['keyword'])
                    rows.append({**raw, 'opinion_count': int(raw['opinion_count']), 'country_iso3': iso,
                                 'province_code': province, 'pathogen_code': codes[0] if len(codes) == 1 and not missed else None})
                insert('volume', rows, volume_schema)
            log.info('embedded volume: %s rows', counts.get('volume', 0))

            warning_fields = [('country_code', 'str'), ('province_code', 'str'), ('keyword', 'str'), ('origin_date', 'date'),
                              ('schema_version', 'int'), ('model_version', 'str'), ('rule_version', 'str'),
                              ('dictionary_version', 'str'), ('payload', 'str'), ('generated_at', 'str')]
            db.execute('CREATE TABLE warnings(country_code VARCHAR,province_code VARCHAR,keyword VARCHAR,origin_date DATE,'
                       'schema_version BIGINT,model_version VARCHAR,rule_version VARCHAR,dictionary_version VARCHAR,'
                       'payload VARCHAR,generated_at VARCHAR)')
            for batch in read_warning_batches(source, connection, table("volume_warning"), stopped):
                rows = [{**row, 'generated_at': str(row['generated_at'])} for row in batch]
                insert('warnings', rows, schema(warning_fields))
                if counts['warnings'] % 100000 == 0:
                    log.info('embedded warnings: %s rows', counts['warnings'])

            db.execute('CREATE TABLE news(scope VARCHAR,_id VARCHAR,pub_time VARCHAR,headline VARCHAR,summry VARCHAR,'
                       'keyword VARCHAR,country VARCHAR,province VARCHAR,source VARCHAR,pub_type VARCHAR,doc_url VARCHAR,'
                       'classification_label VARCHAR,content VARCHAR)')
            news_fields = ['_id', 'pub_time', 'headline', 'summry', 'keyword', 'country', 'province', 'source',
                           'pub_type', 'doc_url', 'classification_label', 'content']
            news_schema = schema([('scope', 'str'), *((name, 'str') for name in news_fields)])
            counts['news'] = 0
            manifest['true_news_rows'] = {}
            for dataset in ('domestic', 'overseas'):
                with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                    source._run(cursor, f'SELECT COUNT(*) AS amount FROM {table(dataset)} WHERE classification_label=%s', ('真',))
                    expected = int(cursor.fetchone()['amount'])
                imported = 0
                log.info('embedded true news: reading %s, %s rows', dataset, expected)
                for batch in read('SELECT ' + ','.join(news_fields) + f' FROM {table(dataset)} WHERE classification_label=%s',
                                  ('真',), batch_size=1000):
                    if any((row['classification_label'] or '').strip() != '真' for row in batch):
                        raise ValueError('News replica contains a non-true classification')
                    rows = [{**row, 'scope': dataset, 'classification_label': '真'} for row in batch]
                    insert('news', rows, news_schema)
                    imported += len(rows)
                if imported != expected:
                    raise ValueError('News replica count differs from the source snapshot: ' + dataset)
                manifest['true_news_rows'][dataset] = imported
                log.info('embedded true news validated: %s, %s rows', dataset, imported)

            db.execute('CREATE TABLE news_daily(dataset VARCHAR,day VARCHAR,total BIGINT)')
            for dataset in ('domestic', 'overseas'):
                log.info('embedded inventory: reading %s', dataset)
                for batch in read("SELECT LEFT(REPLACE(pub_time,'/','-'),10) AS day,COUNT(*) AS total "
                                  f'FROM {table(dataset)} GROUP BY day'):
                    insert('news_daily', [dict(dataset=dataset, day=row['day'], total=int(row['total'])) for row in batch],
                           schema([('dataset', 'str'), ('day', 'str'), ('total', 'int')]))
            from app.providers.news_monitoring import read_news_monitoring
            latest_news = db.execute('SELECT MAX(day) FROM news_daily').fetchone()[0]
            manifest['news_monitoring'] = read_news_monitoring(source, normalizer,
                date.fromisoformat(latest_news) if latest_news else None,
                connection=connection, stopped=stopped)
            stopped()
            if load_normalizer(engine).version() != manifest['dictionary_version']:
                raise ValueError('Dictionary changed during snapshot build')
            for name in ('facts', 'publication', 'volume', 'warnings', 'news', 'news_daily'):
                if db.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0] != counts.get(name, 0):
                    raise ValueError('Snapshot row count mismatch: ' + name)
            db.execute('CHECKPOINT')
            db.close()
            db = None
            manifest.update(rows=counts, build_seconds=time.monotonic()-started, published_at=now(), bytes=path.stat().st_size)
            staging = root / (identifier + '.json.tmp')
            with staging.open('w', encoding='utf-8') as stream:
                json.dump(manifest, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(staging, root / 'current.json')
            published_ok = True
            log.info('embedded snapshot published: %s, %.1f seconds', identifier, manifest['build_seconds'])
            # Keep the new and previous file. Windows refuses deleting an open reader;
            # Linux readers already hold their database handle. Failed deletes retry next hour.
            old = sorted((item for item in root.glob('*.duckdb')
                          if len(item.stem) == 32 and all(char in '0123456789abcdef' for char in item.stem)),
                         key=lambda item: item.stat().st_mtime, reverse=True)
            for candidate in old[2:]:
                try:
                    candidate.unlink()
                except OSError:
                    log.info('Snapshot still in use: %s', candidate.name)
            return manifest
        finally:
            try:
                connection.rollback()
            finally:
                connection.close()
                if db is not None:
                    db.close()
                if not published_ok:
                    for suffix in ('', '.wal'):
                        try:
                            Path(str(path)+suffix).unlink(missing_ok=True)
                        except OSError:
                            log.warning('Could not remove unpublished snapshot %s', path.name)
