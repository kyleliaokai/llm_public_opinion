import hashlib
import json
import time
from dataclasses import dataclass
from datetime import date

import pymysql.cursors

from app.sync.source import MySQLSource


@dataclass(frozen=True)
class MySQLPublication:
    day: date
    revision: str
    sample_count: int


class MySQLVeracitySource(MySQLSource):
    def __init__(self, settings, heartbeat=None, retry_days=(), connect=None):
        if connect is None:
            super().__init__(settings)
        else:
            super().__init__(settings, connect)
        self._summary_table = f"`{settings.mysql_database}`.`{settings.mysql_veracity_table}`"
        self._publication_table = f"`{settings.mysql_database}`.`{settings.mysql_publication_table}`"
        self._heartbeat = heartbeat
        self.retry_days = set(retry_days)
        self._days = {}
        self.timings = {"read_seconds": 0.0, "aggregate_seconds": 0.0}

    def news_identity(self) -> str:
        settings = self._settings
        value = ("mysql-full-classification-v2", settings.mysql_host, settings.mysql_port,
                 self._summary_table, self._publication_table)
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()

    def _query(self, connection, sql, parameters=()):
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            self._run(cursor, sql, parameters)
            return cursor.fetchall()

    def query_summary(self, start: date, end: date, regions=False):
        settings = self._settings.model_copy(update={
            "mysql_connect_timeout": min(self._settings.mysql_connect_timeout, 5),
            # A full-range classification summary may scan and aggregate a large
            # published dataset. Honor the configured read timeout for this fallback.
            "mysql_read_timeout": self._settings.mysql_read_timeout,
        })
        connection = MySQLSource(settings, self._connect)._conn()
        try:
            connection.begin()
            coverage = self._query(connection, "SELECT MIN(stat_date) AS first, MAX(stat_date) AS latest FROM " +
                                   self._publication_table + " WHERE status = %s AND schema_version = %s",
                                   ("published", 2))[0]
            days = self._query(connection, "SELECT stat_date FROM " + self._publication_table +
                               " WHERE status = %s AND schema_version = %s AND stat_date BETWEEN %s AND %s"
                               " ORDER BY stat_date", ("published", 2, start, end))
            rows = []
            if days:
                dimensions = ["s.stat_date", "s.source", "s.keywords", "s.label"]
                if regions:
                    dimensions.extend(["s.scope", "s.country", "s.province"])
                rows = self._query(connection, "SELECT " + ", ".join(dimensions) +
                                   ", SUM(s.sample_count) AS sample_count FROM " + self._summary_table +
                                   " AS s JOIN " + self._publication_table +
                                   " AS p ON p.stat_date = s.stat_date WHERE p.status = %s"
                                   " AND p.schema_version = %s AND s.stat_date BETWEEN %s AND %s GROUP BY " +
                                   ", ".join(dimensions), ("published", 2, start, end))
            return coverage, days, rows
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
            rows = self._query(connection, "SELECT stat_date, revision, sample_count FROM " +
                               self._publication_table + " WHERE " + " AND ".join(conditions) +
                               " ORDER BY stat_date", tuple(parameters))
        finally:
            connection.close()
        self._days = {}
        for row in rows:
            day = date.fromisoformat(str(row["stat_date"])[:10])
            if len(row["revision"]) != 64 or row["sample_count"] < 0:
                raise ValueError("MySQL 分类发布记录无效")
            self._days[day] = MySQLPublication(day, row["revision"], row["sample_count"])
        return self._days

    def _verify(self, connection, publication):
        rows = self._query(connection, "SELECT revision, sample_count FROM " + self._publication_table +
                           " WHERE stat_date = %s AND status = %s AND schema_version = %s",
                           (publication.day, "published", 2))
        if (len(rows) != 1 or rows[0]["revision"] != publication.revision
                or rows[0]["sample_count"] != publication.sample_count):
            raise ValueError(f"{publication.day} MySQL 分类结果已更新，等待下次同步")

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
            rows = self._query(connection, "SELECT scope, country, province, source, keywords, label, "
                               "sample_count, scored_count FROM " + self._summary_table +
                               " WHERE stat_date = %s ORDER BY group_key", (day,))
            self._verify(connection, publication)
        finally:
            connection.close()
        self.timings["read_seconds"] += time.perf_counter() - started
        groups, count = {}, 0
        started = time.perf_counter()
        for row in rows:
            if self._heartbeat:
                self._heartbeat()
            if time.monotonic() > deadline:
                raise TimeoutError("单日分类汇总超过时间限制，下次重试")
            keywords = json.loads(row["keywords"]) if isinstance(row["keywords"], str) else row["keywords"]
            if (not isinstance(keywords, list) or any(not isinstance(word, str) for word in keywords)
                    or row["label"] not in ("真", "假", "存疑", "未分类")
                    or row["sample_count"] < 0 or not 0 <= row["scored_count"] <= row["sample_count"]):
                raise ValueError("MySQL 分类汇总字段不合法")
            group = _group({"scope": row["scope"], "country": row["country"], "province": row["province"],
                            "source": row["source"], "keyword": ";".join(keywords),
                            "classification_label": row["label"]}, normalizer)
            key = group["group_key"]
            if key not in groups:
                groups[key] = {**group, "sample_count": 0, "scored_count": 0}
            groups[key]["sample_count"] += row["sample_count"]
            groups[key]["scored_count"] += row["scored_count"]
            count += row["sample_count"]
        if count != publication.sample_count:
            raise ValueError("MySQL 分类汇总数量与发布记录不一致")
        self.timings["aggregate_seconds"] += time.perf_counter() - started
        yield list(groups.values())
        self.verify(publication)
