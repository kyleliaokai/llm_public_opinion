import json
import threading
import time
from collections import OrderedDict
from collections.abc import Iterable
from concurrent.futures import Future
from datetime import date, datetime, timedelta

import pymysql.cursors
from sqlalchemy import Integer, cast, func, select, union_all

from app.store.db import meta_get
from app.store.results import prepared_days
from app.store.schema import result_daily, result_day_state, result_volume
from app.core.date_ranges import latest_three_years
from app.dicts.volume_keywords import canonical_keyword
from app.providers.cache import QueryCache
from app.sync.source import MySQLSource


class ResultSource(MySQLSource):
    def __init__(self, settings, engine=None, read_timeout=None, **kwargs):
        super().__init__(settings.model_copy(update={"mysql_read_timeout": read_timeout or min(settings.mysql_read_timeout, 15)}),
                         **kwargs)
        self._engine = engine
        self._cache = OrderedDict()
        self._lock = threading.RLock()
        self._pending = {}
        self._ttl = settings.result_cache_seconds
        self._daily_cache = QueryCache(ttl=self._ttl)
        self._news_monitor_source = MySQLSource(settings, **kwargs)
        self._news_monitor_cache = QueryCache(ttl=3600, limit=4, engine=engine, namespace='news-monitoring-v1')

    def news_monitoring(self, end):
        from app.dicts.repo import load_normalizer
        from app.providers.news_monitoring import read_news_monitoring
        normalizer = load_normalizer(self._engine)
        key = (self.ingest_identity(), normalizer.version(), end)
        return self._news_monitor_cache.get(key, lambda: read_news_monitoring(
            self._news_monitor_source, normalizer, end))

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        conn = self._conn()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                self._run(cur, sql, params)
                return list(cur.fetchall())
        finally:
            conn.close()

    def _cached(self, key: tuple, load):
        with self._lock:
            entry = self._cache.get(key)
            if entry and time.monotonic() - entry[0] < self._ttl:
                self._cache.move_to_end(key)
                return entry[1]
            pending = self._pending.get(key)
            owner = pending is None
            if owner:
                pending = self._pending[key] = Future()
        if not owner:
            return pending.result()
        try:
            value = load()
            with self._lock:
                self._cache[key] = (time.monotonic(), value)
                self._cache.move_to_end(key)
                while len(self._cache) > 16:
                    self._cache.popitem(last=False)
            pending.set_result(value)
            return value
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            with self._lock:
                del self._pending[key]

    def daily_counts(self, start: date, end: date) -> Iterable[dict]:
        if self._engine is not None:
            return self.cached_rows("daily_count", start, end)
        return self.remote_daily_counts(start, end)

    def remote_daily_counts(self, start: date, end: date) -> list[dict]:
        """Online queries must not mistake old empty local partitions for source data."""
        def load():
            # GROUP BY includes the day, so disjoint batches need no further aggregation.
            # Keep them in one transaction and only cache a complete result.
            sql = ("SELECT stat_date, scope, keyword, province_name, country, SUM(opinion_count) AS opinion_count "
                   f"FROM {self.true_volume_table} WHERE stat_date >= %s AND stat_date < %s "
                   "GROUP BY stat_date, scope, keyword, province_name, country")
            rows = []
            lower, stop = start, end + timedelta(days=1)
            connection = self._conn()
            try:
                connection.begin()
                with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                    while lower < stop:
                        upper = lower + min(timedelta(days=15), stop - lower)
                        self._run(cursor, sql, (lower.isoformat(), upper.isoformat()))
                        rows.extend(cursor.fetchall())
                        lower = upper
                return rows
            finally:
                connection.close()

        return self._daily_cache.get((start, end), load)

    def ingest_country_volume(self, start: date | None, end: date | None) -> dict:
        def load():
            connection = self._conn()
            try:
                connection.begin()
                with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                    lower, upper = start, end
                    if lower is None:
                        self._run(cursor, f"SELECT MAX(stat_date) AS latest FROM {self.true_volume_table}")
                        latest = cursor.fetchone()["latest"]
                        upper = date.fromisoformat(str(latest)[:10]) if latest else date.today()
                        lower = upper - timedelta(days=119)
                    self._run(cursor, "SELECT stat_date, country, SUM(opinion_count) AS total "
                              f"FROM {self.true_volume_table} WHERE stat_date >= %s AND stat_date < %s "
                              "GROUP BY stat_date, country ORDER BY stat_date, country",
                              (lower.isoformat(), (upper + timedelta(days=1)).isoformat()))
                    return {"start": lower, "end": upper, "rows": list(cursor.fetchall())}
            finally:
                try:
                    connection.rollback()
                finally:
                    connection.close()

        return self._cached(("ingest-country-volume", start, end), load)

    def warning_date(self) -> date | None:
        """The weekly warning source has been retired."""
        return None

    def volume_warning_rows(self, country, province, keywords, start, end, *, include_history=True):
        table = f"`{self._settings.mysql_database}`.`{self._settings.mysql_volume_warning_table}`"
        conditions = ["country_code = %s", "province_code = %s"]
        values = [country or "", province or ""]
        if not keywords:
            return {"first": None, "latest": None}, []
        conditions.append("keyword IN (" + ",".join(["%s"] * len(keywords)) + ")")
        values.extend(keywords)
        where = " AND ".join(conditions)
        connection = self._conn()
        try:
            connection.begin()
            with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                self._run(cursor, f"SELECT MIN(origin_date) AS first, MAX(origin_date) AS latest FROM {table} WHERE {where}",
                          tuple(values))
                coverage = cursor.fetchone()
                if start is None:
                    start, end = latest_three_years(coverage.get("latest"), end)
            from app.providers.warning_reader import read_forecast_rows
            from app.providers.forecast_observations import hydrate_rows
            rows = read_forecast_rows(self, connection, table, where, values, start, end, include_history=include_history)
            return coverage, hydrate_rows(self, rows, country, province, start, end, include_history=include_history)
        finally:
            try:
                connection.rollback()
            finally:
                connection.close()

    def volume_warning_keyword_coverage(self, country, province):
        params = (country or '', province or '')
        key = ('volume-warning-keyword-published-coverage-v2', *params)

        def load():
            publication = f"`{self._settings.mysql_database}`.`{self._settings.mysql_publication_table}`"
            bounds = self.query(f"SELECT MIN(stat_date) AS first,MAX(stat_date) AS latest FROM {publication} "
                                "WHERE status='published' AND schema_version=2")[0]
            if not bounds['latest']:
                return {'query_start': None, 'query_end': None, 'items': []}
            from app.core.date_ranges import latest_three_years
            from app.dicts.repo import load_normalizer
            from app.providers.warning_coverage import keyword_coverage
            end = min(date.fromisoformat(str(bounds['latest'])[:10]), date.today())
            start, end = latest_three_years(end, date.today())
            days = self.query(f"SELECT stat_date FROM {publication} WHERE status='published' AND schema_version=2 "
                              "AND stat_date BETWEEN %s AND %s", (start, end))
            rows = self.query('SELECT keyword,country,province_name,MIN(stat_date) AS first_record '
                              f'FROM {self.true_volume_table} WHERE opinion_count>=0 AND stat_date<=%s '
                              'GROUP BY keyword,country,province_name', (end,))
            normalizer = load_normalizer(self._engine)
            first_seen = {}
            for row in rows:
                iso, code = normalizer.region(row.get('country'), row.get('province_name'))
                if country and iso != country:
                    continue
                if province and code != province:
                    continue
                keyword, first = row['keyword'], row['first_record']
                if keyword not in first_seen or first < first_seen[keyword]:
                    first_seen[keyword] = first
            return keyword_coverage(first_seen, [row['stat_date'] for row in days], date.today())

        return self._cached(key, load)

    def volume_warning_country_forecasts(self, country, province, keywords, origin):
        from app.analytics.forecast_table import COLUMNS, response_row
        from app.dicts.volume_keywords import KEYWORD_CATEGORY
        if not keywords:
            return []
        table = f"`{self._settings.mysql_database}`.`{self._settings.mysql_volume_warning_table}`"
        # None selects the country carousel, while '' selects the global aggregate.
        region = 'country_code=%s' if country is not None else "country_code<>''"
        params = ((country,) if country is not None else ()) + (province or '', origin, *keywords)
        sql = (f"SELECT {','.join(COLUMNS)} FROM {table} WHERE {region} "
               'AND province_code=%s AND origin_date=%s AND keyword IN (' + ','.join(['%s'] * len(keywords)) + ')')
        return self._cached(('overview-country-forecasts-arrays-v1', *params),
                            lambda: [response_row(row, KEYWORD_CATEGORY) for row in self.query(sql, params)])

    def _warning_spellings(self):
        # Resolve actual spellings once so the history query can use (scope, keyword, stat_date).
        rows = self.query(f'SELECT DISTINCT scope,keyword FROM {self.daily_count_table}')
        return [(row['scope'], row['keyword'], canonical_keyword(row['keyword'])) for row in rows]

    def warning_observation_data(self, country, province, keywords, start, end):
        selected = set(keywords)
        spellings = self._cached(('warning-spellings',), self._warning_spellings)
        scopes = sorted({scope for scope, _, word in spellings if word in selected})
        aliases = sorted({raw for _, raw, word in spellings if word in selected})
        if not aliases:
            return [], []
        scope_params = ','.join(['%s'] * len(scopes))
        keyword_params = ','.join(['%s'] * len(aliases))
        raw = self.query('SELECT stat_date,keyword,country,province_name,SUM(opinion_count) AS opinion_count '
                         f'FROM {self.true_volume_table} WHERE scope IN ({scope_params}) AND keyword IN ({keyword_params}) '
                         'AND stat_date BETWEEN %s AND %s AND opinion_count>=0 '
                         'GROUP BY stat_date,keyword,country,province_name', (*scopes, *aliases, start, end))
        table = f'`{self._settings.mysql_database}`.`{self._settings.mysql_publication_table}`'
        days = self.query(f"SELECT stat_date FROM {table} WHERE status='published' AND schema_version=2 "
                          'AND stat_date BETWEEN %s AND %s', (start, end))
        return raw, [str(row['stat_date'])[:10] for row in days]

    def publication_status(self, dataset):
        settings = self._settings
        if dataset == "veracity":
            table = settings.mysql_publication_table
            query = ("SELECT COUNT(*) AS days,NULL AS rows_count,MIN(stat_date) AS first,"
                     "MAX(stat_date) AS latest,MAX(updated_at) AS updated_at FROM "
                     f"`{settings.mysql_database}`.`{table}` WHERE status='published' AND schema_version=2")
        elif dataset == "volume_warning":
            table = settings.mysql_volume_warning_table
            query = ("SELECT COUNT(DISTINCT origin_date) AS days,COUNT(*) AS rows_count,MIN(origin_date) AS first,"
                     "MAX(origin_date) AS latest,MAX(generated_at) AS updated_at FROM "
                     f"`{settings.mysql_database}`.`{table}`")
        else:
            raise ValueError("Unknown publication dataset")
        row = self._cached(("publication-status", dataset), lambda: self.query(query)[0])
        return {"days": int(row["days"]), "rows": int(row["rows_count"]) if row["rows_count"] is not None else None,
                **{name: str(row[name]) if row[name] is not None else None for name in ("first", "latest", "updated_at")}}

    def ingest_total(self, dataset: str) -> dict:
        """Whole-table business totals, independent of local partitions and page filters."""
        settings = self._settings
        if dataset == "veracity":
            total = sum(row["total"] for row in self.ingest_daily_series(dataset))
            return {"total": total, "estimated": False}
        table, expression = {
            "domestic": (self._opinion_tables["domestic"], "COUNT(*)"),
            "overseas": (self._opinion_tables["overseas"], "COUNT(*)"),
            "daily_count": (self.true_volume_table, "COALESCE(SUM(opinion_count), 0)"),
        }[dataset]

        def load():
            # Exact whole-table counts may take longer than a filtered result query.
            connection = MySQLSource(settings.model_copy(update={
                "mysql_read_timeout": settings.result_count_timeout_seconds}), self._connect)._conn()
            try:
                with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                    self._run(cursor, f"SELECT {expression} AS total FROM {table}")
                    total = int(cursor.fetchone()["total"])
                return {"total": total, "estimated": False,
                        "updated_at": datetime.now().astimezone().isoformat(timespec="seconds")}
            finally:
                connection.close()

        return self._cached(("ingest-total", dataset), load)

    def ingest_daily_series(self, dataset: str) -> list[dict]:
        settings = self._settings
        if dataset in self._opinion_tables:
            table = self._opinion_tables[dataset]
            day = "LEFT(REPLACE(pub_time, '/', '-'), 10)"
            sql = f"SELECT {day} AS day, COUNT(*) AS total FROM {table} GROUP BY {day}"
        elif dataset == "veracity":
            sql = (f"SELECT p.stat_date AS day, COALESCE(d.total, 0) AS total FROM {self.publication_table} p "
                   f"LEFT JOIN (SELECT stat_date, SUM(opinion_count) AS total FROM {self.daily_count_table} "
                   "WHERE volume_type='total' GROUP BY stat_date) d ON d.stat_date=p.stat_date "
                   "WHERE p.status='published' AND p.schema_version=2")
        else:
            table, day, amount = {
                "daily_count": (self.true_volume_table, "stat_date", "SUM(opinion_count)"),
                "volume_warning": (f"`{settings.mysql_database}`.`{settings.mysql_volume_warning_table}`", "origin_date", "COUNT(*)"),
            }[dataset]
            sql = f"SELECT {day} AS day, {amount} AS total FROM {table} GROUP BY {day}"

        def load():
            connection = MySQLSource(settings.model_copy(update={
                "mysql_read_timeout": settings.result_count_timeout_seconds}), self._connect)._conn()
            try:
                connection.begin()
                with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                    self._run(cursor, sql)
                    values = {str(row["day"])[:10]: int(row["total"]) for row in cursor.fetchall()}
                    for day, total in values.items():
                        date.fromisoformat(day)
                        if total < 0:
                            raise ValueError("Negative ingestion total")
                    return [{"day": day, "total": total} for day, total in sorted(values.items())]
            finally:
                try:
                    connection.rollback()
                finally:
                    connection.close()

        return self._cached(("ingest-daily-series", dataset), load)

    def warning_rows(self, start: date | None = None, end: date | None = None) -> list[dict]:
        """Do not read retired weekly results or their old cache."""
        return []

    def news_rows(self, scope: str, year: int, separator: str, start: date, end: date,
                  conditions: list[str], values: list, size: int, after: list | None = None) -> list[dict]:
        lower = max(start, date(year, 1, 1)).isoformat().replace("-", separator)
        upper = ((end + timedelta(days=1)).isoformat().replace("-", separator)
                 if end.year == year and end < date(year, 12, 31)
                 else f"{year:04d}{separator}12{separator}32")
        clauses, params = ["pub_time >= %s", "pub_time < %s", *conditions], [lower, upper, *values]
        offset = 0
        if after:
            stamp, identifier, offset = after
            if identifier is None:
                clauses.append("(pub_time < %s OR (pub_time = %s AND _id IS NULL))")
                params.extend([stamp, stamp])
            else:
                clauses.append("(pub_time < %s OR (pub_time = %s AND (_id <= %s OR _id IS NULL)))")
                params.extend([stamp, stamp, identifier])
        columns = ("_id", "pub_time", "LEFT(headline, 2000) AS headline", "LEFT(summry, 2000) AS summary",
                   "keyword", "country", "province", "source", "pub_type", "doc_url")
        return self.query(f"SELECT {', '.join(columns)} FROM {self._opinion_tables[scope]} "
                          f"WHERE {' AND '.join(clauses)} ORDER BY pub_time DESC, _id DESC LIMIT %s OFFSET %s",
                          (*params, size, offset))

    def table_status(self) -> dict:
        if self._engine is not None:
            tables = {}
            for key in ("domestic", "overseas", "daily_count"):
                raw = meta_get(self._engine, "result_table:" + key)
                saved = json.loads(raw) if raw else {}
                tables[key] = (saved if saved.get("identity") == self.ingest_identity() else
                               {"rows": None, "estimated": False, "first": None, "latest": None, "days": None})
            return tables
        def load():
            tables = {}
            for scope, table in self._opinion_tables.items():
                count = self.query("SELECT TABLE_ROWS AS amount FROM information_schema.TABLES "
                                   "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
                                   (self._settings.mysql_database, getattr(self._settings, f"mysql_{scope}_table")))
                bounds = []
                for order in ("ASC", "DESC"):
                    row = self.query(f"SELECT pub_time FROM {table} WHERE pub_time > %s "
                                     f"ORDER BY pub_time {order} LIMIT 1", ("",))
                    if row:
                        year = int(str(row[0]["pub_time"])[:4])
                        for separator in ("-", "/"):
                            found = self.query(f"SELECT pub_time FROM {table} WHERE pub_time >= %s AND pub_time < %s "
                                               f"ORDER BY pub_time {order} LIMIT 1",
                                               (f"{year:04d}{separator}01{separator}01", f"{year:04d}{separator}12{separator}32"))
                            if found:
                                bounds.append(str(found[0]["pub_time"])[:10].replace("/", "-"))
                tables[scope] = {"rows": int(count[0]["amount"]) if count and count[0]["amount"] is not None else None,
                                 "estimated": True, "first": min(bounds) if bounds else None,
                                 "latest": max(bounds) if bounds else None, "days": None}
            for key, table, column in (("daily_count", self.true_volume_table, "stat_date"),):
                row = self.query(f"SELECT COUNT(*) AS amount, MIN({column}) AS first, MAX({column}) AS latest, "
                                 f"COUNT(DISTINCT {column}) AS days FROM {table}")[0]
                tables[key] = {"rows": int(row["amount"]), "estimated": False, "days": int(row["days"]),
                               "first": str(row["first"])[:10] if row["first"] else None,
                               "latest": str(row["latest"])[:10] if row["latest"] else None}
            return tables
        return self._cached(("tables",), load)

    def news_distribution(self, scope: str, end: date) -> Iterable[dict]:
        start = end - timedelta(days=119)
        if self._engine is not None:
            return self.cached_rows(scope, start, end)
        rows = []
        for year in range(start.year, end.year + 1):
            for separator in ("-", "/"):
                lower = max(start, date(year, 1, 1)).isoformat().replace("-", separator)
                upper = (min(end, date(year, 12, 31)) + timedelta(days=1)).isoformat().replace("-", separator)
                if end.year > year or end.month == 12 and end.day == 31:
                    upper = f"{year:04d}{separator}12{separator}32"
                rows.extend(self.query(
                    "SELECT LEFT(REPLACE(pub_time, '/', '-'), 10) AS d, source, country, province, COUNT(*) AS n "
                    f"FROM {self._opinion_tables[scope]} WHERE pub_time >= %s AND pub_time < %s "
                    "GROUP BY d, source, country, province", (lower, upper)))
        return rows

    def cached_rows(self, dataset: str, start: date, end: date):
        query = select(result_daily.c.payload).join(result_day_state,
            (result_daily.c.dataset == result_day_state.c.dataset)
            & (result_daily.c.stat_date == result_day_state.c.stat_date)).where(
                result_daily.c.dataset == dataset, result_day_state.c.identity == self.ingest_identity(),
                result_daily.c.stat_date >= start.isoformat(), result_daily.c.stat_date <= end.isoformat())
        with self._engine.connect() as conn:
            for row in conn.execute(query).yield_per(self._settings.result_batch_size):
                yield json.loads(row.payload)

    def volume_table(self):
        prepared = prepared_days(self.ingest_identity())
        columns = [result_daily.c.stat_date]
        for name in ("scope", "keyword", "country", "province_name", "country_iso3", "province_code", "pathogen_code"):
            columns.append(func.json_extract(result_daily.c.payload, "$." + name).label(name))
        columns.append(cast(func.json_extract(result_daily.c.payload, "$.opinion_count"), Integer).label("opinion_count"))
        legacy = select(*columns).join(result_day_state,
            (result_daily.c.dataset == result_day_state.c.dataset)
            & (result_daily.c.stat_date == result_day_state.c.stat_date)).where(
                result_daily.c.dataset == "daily_count", result_day_state.c.identity == self.ingest_identity())
        if not self._settings.result_structured_enabled:
            return legacy.subquery()
        legacy = legacy.where(result_daily.c.stat_date.not_in(prepared))
        typed = select(*(result_volume.c[column.name] for column in columns)).where(
            result_volume.c.stat_date.in_(prepared))
        return union_all(typed, legacy).subquery()

    def iter_day(self, dataset: str, day: date):
        ranges = [(day.isoformat(), (day + timedelta(days=1)).isoformat())]
        if dataset == "daily_count":
            sql = ("SELECT stat_date, scope, keyword, province_name, country, SUM(opinion_count) AS opinion_count "
                   f"FROM {self.true_volume_table} WHERE stat_date >= %s AND stat_date < %s "
                   "GROUP BY stat_date, scope, keyword, province_name, country")
        else:
            if day.month == 12 and day.day == 31:
                ranges = [(day.isoformat(), f"{day.year:04d}-12-32")]
            ranges += [(lower.replace("-", "/"), upper.replace("-", "/")) for lower, upper in ranges]
            sql = ("SELECT LEFT(REPLACE(pub_time, '/', '-'), 10) AS d, source, country, province, COUNT(*) AS n "
                   f"FROM {self._opinion_tables[dataset]} WHERE pub_time >= %s AND pub_time < %s "
                   "GROUP BY d, source, country, province")
        for bounds in ranges:
            conn = self._conn()
            try:
                with conn.cursor(pymysql.cursors.SSDictCursor) as cur:
                    self._run(cur, sql, bounds)
                    while batch := cur.fetchmany(self._settings.result_batch_size):
                        yield from batch
            finally:
                conn.close()

    def date_bounds(self, dataset: str) -> dict:
        bounds = []
        if dataset in self._opinion_tables:
            table, column = self._opinion_tables[dataset], "pub_time"
            for order in ("ASC", "DESC"):
                row = self.query(f"SELECT pub_time FROM {table} WHERE pub_time > %s ORDER BY pub_time {order} LIMIT 1", ("",))
                if row:
                    year = int(str(row[0][column])[:4])
                    for separator in ("-", "/"):
                        found = self.query(f"SELECT pub_time FROM {table} WHERE pub_time >= %s AND pub_time < %s "
                                           f"ORDER BY pub_time {order} LIMIT 1",
                                           (f"{year:04d}{separator}01{separator}01", f"{year:04d}{separator}12{separator}32"))
                        if found:
                            bounds.append(str(found[0][column])[:10].replace("/", "-"))
        elif dataset == "daily_count":
            table, column = self.true_volume_table, "stat_date"
            row = self.query(f"SELECT MIN({column}) AS first, MAX({column}) AS latest FROM {table}")[0]
            bounds = [str(row[key])[:10] for key in ("first", "latest") if row[key]]
        else:
            raise ValueError("Unknown dataset")
        return {"first": min(bounds) if bounds else None, "latest": max(bounds) if bounds else None}

    def exact_count(self, dataset: str) -> int:
        table = {**self._opinion_tables, "daily_count": self.true_volume_table}[dataset]
        return int(self.query(f"SELECT COUNT(*) AS amount FROM {table}")[0]["amount"])
