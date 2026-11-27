import json
import threading
import time
from collections import OrderedDict
from collections.abc import Iterable
from concurrent.futures import Future
from datetime import date, timedelta

import pymysql.cursors
from sqlalchemy import Integer, cast, func, select, union_all

from app.store.db import meta_get
from app.store.results import prepared_days
from app.store.schema import result_daily, result_day_state, result_volume
from app.sync.source import MySQLSource, WARNING_COLUMNS


class ResultSource(MySQLSource):
    def __init__(self, settings, engine=None, read_timeout=None, **kwargs):
        super().__init__(settings.model_copy(update={"mysql_read_timeout": read_timeout or min(settings.mysql_read_timeout, 15)}),
                         **kwargs)
        self._engine = engine
        self._cache = OrderedDict()
        self._lock = threading.RLock()
        self._pending = {}
        self._ttl = settings.result_cache_seconds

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
        with self._lock:
            for key, (stamp, rows) in reversed(self._cache.items()):
                if (key[0] == "daily" and time.monotonic() - stamp < self._ttl
                        and key[1] <= start and key[2] >= end):
                    return [row for row in rows if start.isoformat() <= str(row["stat_date"])[:10] <= end.isoformat()]
        return self._cached(("daily", start, end), lambda: self.query(
            "SELECT stat_date, scope, keyword, province_name, country, SUM(opinion_count) AS opinion_count "
            f"FROM {self._daily_count_table} WHERE stat_date >= %s AND stat_date < %s "
            "GROUP BY stat_date, scope, keyword, province_name, country",
            (start.isoformat(), (end + timedelta(days=1)).isoformat())))

    def warning_date(self) -> date | None:
        def load():
            rows = self.query("SELECT MAX(CASE WHEN record_type='history' THEN end_date "
                              "WHEN record_type='forecast' THEN forecast_origin_date END) AS latest "
                              f"FROM {self._warning_table}")
            value = rows[0]["latest"]
            return date.fromisoformat(str(value)[:10]) if value else None
        return self._cached(("warning-date",), load)

    def warning_rows(self, start: date | None = None, end: date | None = None) -> list[dict]:
        conditions, params = [], []
        value = "CASE WHEN record_type='history' THEN end_date WHEN record_type='forecast' THEN forecast_origin_date END"
        if start:
            conditions.append(f"({value}) >= %s")
            params.append(start.isoformat())
        if end:
            conditions.append(f"({value}) < %s")
            params.append((end + timedelta(days=1)).isoformat())
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        sql = f"SELECT {', '.join('`' + name + '`' for name in WARNING_COLUMNS)} FROM {self._warning_table}"
        return self._cached(("warning", start, end), lambda: self.query(
            sql + where + " ORDER BY start_date, id", tuple(params)))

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
            for key in ("domestic", "overseas", "daily_count", "warning"):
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
            for key, table, column in (("daily_count", self._daily_count_table, "stat_date"),
                                       ("warning", self._warning_table, "end_date")):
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
                   f"FROM {self._daily_count_table} WHERE stat_date >= %s AND stat_date < %s "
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
        else:
            table = self._daily_count_table if dataset == "daily_count" else self._warning_table
            column = "stat_date" if dataset == "daily_count" else "end_date"
            row = self.query(f"SELECT MIN({column}) AS first, MAX({column}) AS latest FROM {table}")[0]
            bounds = [str(row[key])[:10] for key in ("first", "latest") if row[key]]
        return {"first": min(bounds) if bounds else None, "latest": max(bounds) if bounds else None}

    def exact_count(self, dataset: str) -> int:
        table = {**self._opinion_tables, "daily_count": self._daily_count_table, "warning": self._warning_table}[dataset]
        return int(self.query(f"SELECT COUNT(*) AS amount FROM {table}")[0]["amount"])
