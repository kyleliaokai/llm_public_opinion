import hashlib
import json
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date

import pymysql.cursors

from app.sync.source import MySQLSource


class InvalidVolumeCounts(ValueError):
    pass


def volume_counts(total, true, doubtful):
    total, true, doubtful = int(total), int(true), int(doubtful)
    residual = total - true - doubtful
    if min(true, doubtful, residual) < 0:
        raise InvalidVolumeCounts("声量数据异常，判真、存疑或推算判假声量为负，请核对两张声量表")
    return {"total": total, "true": true, "uncertain": doubtful, "false": residual, "unknown": 0}


@dataclass(frozen=True)
class MySQLPublication:
    day: date
    revision: str


class MySQLVeracitySource(MySQLSource):
    def __init__(self, settings, heartbeat=None, retry_days=(), connect=None):
        if connect is None:
            super().__init__(settings)
        else:
            super().__init__(settings, connect)
        self._heartbeat = heartbeat
        self.retry_days = set(retry_days)
        self._days = {}
        self.timings = {"read_seconds": 0.0, "aggregate_seconds": 0.0}

    def news_identity(self) -> str:
        settings = self._settings
        value = ("mysql-veracity-volumes-v1", settings.mysql_host, settings.mysql_port,
                 self.daily_count_table, self.doubtful_table, self.publication_table)
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()

    def _query(self, connection, sql, parameters=()):
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            self._run(cursor, sql, parameters)
            return cursor.fetchall()

    def _volume_groups(self, connection, days, regions):
        dimensions = "stat_date, source, keyword"
        if regions:
            dimensions += ", country, province_name"
        # UNION ALL keeps each measure independent even when one class has no row.
        sql = f"""
            SELECT {dimensions},
                   SUM(CASE WHEN metric = 'total' THEN opinion_count ELSE 0 END) AS total_count,
                   SUM(CASE WHEN metric = 'true' THEN opinion_count ELSE 0 END) AS true_count,
                   SUM(CASE WHEN metric = 'uncertain' THEN opinion_count ELSE 0 END) AS doubtful_count
            FROM (
                SELECT {dimensions}, volume_type AS metric, opinion_count
                FROM {self.daily_count_table} WHERE stat_date BETWEEN %s AND %s
                UNION ALL
                SELECT {dimensions}, 'uncertain' AS metric, opinion_count
                FROM {self.doubtful_table} WHERE stat_date BETWEEN %s AND %s
            ) AS volumes
            WHERE stat_date IN (SELECT stat_date FROM {self.publication_table}
                                WHERE status = 'published' AND schema_version = 2)
            GROUP BY {dimensions}
        """
        # Bound the UNION's temporary table and stream large region breakdowns.
        with connection.cursor(pymysql.cursors.SSDictCursor) as cursor:
            for index in range(0, len(days), 7):
                batch = days[index:index + 7]
                start, end = batch[0], batch[-1]
                self._run(cursor, sql, (start, end, start, end))
                yield from cursor

    @contextmanager
    def query_summary(self, start: date, end: date, regions=False):
        settings = self._settings.model_copy(update={
            "mysql_connect_timeout": min(self._settings.mysql_connect_timeout, 5),
        })
        connection = MySQLSource(settings, self._connect)._conn()
        try:
            connection.begin()
            coverage = self._query(connection, "SELECT MIN(stat_date) AS first, MAX(stat_date) AS latest FROM " +
                                   self.publication_table + " WHERE status = %s AND schema_version = %s",
                                   ("published", 2))[0]
            days = self._query(connection, "SELECT stat_date FROM " + self.publication_table +
                               " WHERE status = %s AND schema_version = %s AND stat_date BETWEEN %s AND %s"
                               " ORDER BY stat_date", ("published", 2, start, end))
            with closing(self._volume_groups(connection, [row["stat_date"] for row in days], regions)) as rows:
                yield coverage, days, rows
        finally:
            try:
                connection.rollback()
            finally:
                connection.close()

    def list_published(self, start: date | None = None, end: date | None = None) -> dict:
        conditions = ["status = %s", "schema_version = %s"]
        parameters = ["published", 2]
        if start:
            conditions.append("stat_date >= %s")
            parameters.append(start)
        if end:
            conditions.append("stat_date <= %s")
            parameters.append(end)
        connection = self._conn()
        try:
            rows = self._query(connection, "SELECT stat_date, revision FROM " +
                               self.publication_table + " WHERE " + " AND ".join(conditions) +
                               " ORDER BY stat_date", tuple(parameters))
        finally:
            connection.close()
        self._days = {}
        for row in rows:
            day = date.fromisoformat(str(row["stat_date"])[:10])
            if len(row["revision"]) != 64:
                raise ValueError("MySQL 声量发布记录无效")
            self._days[day] = MySQLPublication(day, row["revision"])
        return self._days

    def _verify(self, connection, publication):
        rows = self._query(connection, "SELECT revision FROM " + self.publication_table +
                           " WHERE stat_date = %s AND status = %s AND schema_version = %s",
                           (publication.day, "published", 2))
        if len(rows) != 1 or rows[0]["revision"] != publication.revision:
            raise ValueError(f"{publication.day} MySQL 声量已更新，等待下次同步")

    def verify(self, publication):
        connection = self._conn()
        try:
            self._verify(connection, publication)
        finally:
            connection.close()

    def fetch_veracity_groups(self, day: date, normalizer):
        from app.sync.veracity import _group

        publication = self._days[day]
        started = time.perf_counter()
        deadline = time.monotonic() + self._settings.veracity_day_timeout_seconds
        connection = self._conn()
        try:
            self._verify(connection, publication)
            rows = list(self._volume_groups(connection, [day], regions=True))
            self._verify(connection, publication)
        finally:
            connection.close()
        self.timings["read_seconds"] += time.perf_counter() - started
        groups = {}
        started = time.perf_counter()
        for row in rows:
            if self._heartbeat:
                self._heartbeat()
            if time.monotonic() > deadline:
                raise TimeoutError("单日声量汇总超过时间限制，下次重试")
            counts = volume_counts(row["total_count"], row["true_count"], row["doubtful_count"])
            for label, metric in (("真", "true"), ("存疑", "uncertain"), ("假", "false")):
                if not counts[metric]:
                    continue
                group = _group({"scope": "unknown", "country": row["country"], "province": row["province_name"],
                                "source": row["source"], "keyword": row["keyword"],
                                "classification_label": label}, normalizer)
                target = groups.setdefault(group["group_key"], {**group, "sample_count": 0})
                target["sample_count"] += counts[metric]
        self.timings["aggregate_seconds"] += time.perf_counter() - started
        yield list(groups.values())
        self.verify(publication)
