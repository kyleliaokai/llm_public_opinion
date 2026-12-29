import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterator, Literal, Protocol

import pymysql
import pymysql.cursors

from app.core.config import Settings
from app.core.readonly import assert_readonly

Scope = Literal["domestic", "overseas"]

OPINION_COLUMNS = ("id", "_id", "doc_id", "headline", "content", "summry", "keyword", "province", "city",
                   "country", "source", "pub_type", "pub_time", "doc_url", "like_cnt", "forward_cnt",
                   "reply_cnt", "view_cnt")
WARNING_COLUMNS = ("id", "region_code", "region_name", "record_type", "forecast_type", "year", "week",
                   "start_date", "end_date", "origin_year", "origin_week", "forecast_origin_date", "horizon",
                   "actual_rate", "predicted_rate", "threshold_rate", "level_code", "level_name", "is_alarm",
                   "risk_score", "model_version", "rule_version", "source_metadata")
DAILY_COUNT_COLUMNS = ("id", "stat_date", "scope", "keyword", "province_name", "country", "opinion_count")
VERACITY_COLUMNS = ("scope", "pub_time", "keyword", "country", "province", "source", "headline", "content",
                    "classification_label", "classification_score")
STAT_TIMEZONE = timezone(timedelta(hours=8))


def publication_date(value) -> date:
    if isinstance(value, datetime):
        stamp = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    elif isinstance(value, str):
        stamp = datetime.fromisoformat(value.strip().replace("/", "-").replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=STAT_TIMEZONE)
    else:
        raise ValueError("新闻发布时间缺失或格式不支持")
    return stamp.astimezone(STAT_TIMEZONE).date()


class OpinionSource(Protocol):
    def fetch_opinions(self, scope: Scope) -> Iterator[dict]: ...
    def fetch_flu_warning(self) -> list[dict]: ...
    def fetch_daily_count(self) -> Iterator[dict]: ...
    def count_daily_count(self) -> int: ...


class VeracitySource(Protocol):
    def news_identity(self) -> str: ...
    def news_date_bounds(self) -> tuple[date, date] | None: ...
    def fetch_veracity_day(self, day: date) -> Iterator[dict]: ...


class MySQLSource:
    """Read-only access to the RDS tables. Every statement passes assert_readonly first."""

    def __init__(self, settings: Settings, connect: Callable[..., Any] = pymysql.connect):
        self._settings = settings
        self._connect = connect
        self._opinion_tables = {
            "domestic": f"`{settings.mysql_database}`.`{settings.mysql_domestic_table}`",
            "overseas": f"`{settings.mysql_database}`.`{settings.mysql_overseas_table}`",
        }
        self.daily_count_table = f"`{settings.mysql_database}`.`{settings.mysql_daily_count_table}`"
        self.doubtful_table = f"`{settings.mysql_database}`.`{settings.mysql_doubtful_daily_count_table}`"
        self.publication_table = f"`{settings.mysql_database}`.`{settings.mysql_publication_table}`"
        # 'total' already includes 'true'. Filter before any grouping or snapshot copy.
        self.true_volume_table = f"(SELECT * FROM {self.daily_count_table} WHERE volume_type = 'true') AS true_volume"
        # Retained only in the cache fingerprint so existing main-database caches stay valid.
        self._legacy_warning_identity = f"`{settings.mysql_warning_database}`.`{settings.mysql_warning_table}`"

    def _conn(self):
        s = self._settings
        return self._connect(host=s.mysql_host, port=s.mysql_port, user=s.mysql_user, password=s.mysql_password,
                             charset=s.mysql_charset, connect_timeout=s.mysql_connect_timeout,
                             read_timeout=s.mysql_read_timeout)

    def ingest_identity(self) -> str:
        settings = self._settings
        values = (settings.mysql_host, settings.mysql_port, settings.mysql_user,
                  self._opinion_tables, self.true_volume_table, self._legacy_warning_identity)
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()

    def _run(self, cur, sql: str, params: tuple | None = None):
        assert_readonly(sql)
        if params is None:
            cur.execute(sql)
        else:
            cur.execute(sql, params)

    def news_identity(self) -> str:
        settings = self._settings
        values = (settings.mysql_host, settings.mysql_port, self._opinion_tables, settings.mysql_charset)
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()

    def fetch_veracity_candidates(self, scope: Scope, start: date, end: date, separator: str,
                                  label: str | None, limit: int, after: list | None = None,
                                  year: int | None = None) -> list[dict]:
        if separator not in ("-", "/") or not 1 <= limit <= 200:
            raise ValueError("无效样本查询参数")
        year = year or start.year
        first = date.fromordinal(max(date.min.toordinal(), start.toordinal() - 2))
        last = date.fromordinal(min(date.max.toordinal(), end.toordinal() + 2))
        lower = max(first, date(year, 1, 1)).isoformat().replace("-", separator)
        upper = (last.isoformat().replace("-", separator) if last.year == year
                 else f"{year:04d}{separator}12{separator}32")
        conditions = ["`pub_time` >= %s", "`pub_time` < %s"]
        params = [lower, upper]
        if label:
            conditions.append("`classification_label` = %s")
            params.append(label)
        offset = 0
        if after:
            stamp, identifier, offset = after
            if identifier is None:
                conditions.append("(`pub_time` < %s OR (`pub_time` = %s AND `_id` IS NULL))")
                params.extend([stamp, stamp])
            else:
                conditions.append("(`pub_time` < %s OR (`pub_time` = %s AND (`_id` <= %s OR `_id` IS NULL)))")
                params.extend([stamp, stamp, identifier])
        columns = ("`pub_time`", "`_id`", "LEFT(`headline`, 2000) AS headline", "`keyword`", "`country`",
                   "`province`" if scope == "domestic" else "NULL AS province", "`source`",
                   "`classification_label`", "`classification_score`")
        sql = (f"SELECT {', '.join(columns)} FROM {self._opinion_tables[scope]} "
               f"WHERE {' AND '.join(conditions)} ORDER BY `pub_time` DESC, `_id` DESC LIMIT %s OFFSET %s")
        params.extend([limit, offset])
        conn = self._conn()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            try:
                self._run(cur, sql, tuple(params))
                return list(cur.fetchall())
            finally:
                cur.close()
        finally:
            conn.close()

    def news_date_bounds(self) -> tuple[date, date] | None:
        days = []
        conn = self._conn()
        try:
            cur = conn.cursor()
            try:
                for table in self._opinion_tables.values():
                    for order in ("ASC", "DESC"):
                        self._run(cur, f"SELECT `pub_time` FROM {table} WHERE `pub_time` > %s "
                                       f"ORDER BY `pub_time` {order} LIMIT 1", ("",))
                        row = cur.fetchone()
                        if row:
                            value = row[0]
                            days.append(date.fromisoformat(str(value)[:10].replace("/", "-")))
            finally:
                cur.close()
        finally:
            conn.close()
        if not days:
            return None
        first, last = date(min(days).year, 1, 1), date(max(days).year, 12, 31)
        return first - timedelta(days=2), last + timedelta(days=2)

    def fetch_veracity_day(self, day: date) -> Iterator[dict]:
        prefixes = []
        for offset in (-2, -1, 0, 1):
            prefix = (day + timedelta(days=offset)).isoformat()
            prefixes.extend((prefix + "%", prefix.replace("-", "/") + "%"))
        cols = ", ".join(f"`{name}`" for name in VERACITY_COLUMNS[1:])
        where = " OR ".join("`pub_time` LIKE %s" for _ in prefixes)
        statements = []
        params = []
        for scope, table in self._opinion_tables.items():
            statements.append(f"SELECT %s AS scope, {cols} FROM {table} WHERE {where}")
            params.extend((scope, *prefixes))
        conn = self._conn()
        try:
            cur = conn.cursor(pymysql.cursors.SSCursor)
            try:
                self._run(cur, " UNION ALL ".join(statements), tuple(params))
                for values in cur:
                    row = dict(zip(VERACITY_COLUMNS, values))
                    if publication_date(row["pub_time"]) == day:
                        yield row
            finally:
                cur.close()
        finally:
            conn.close()

    def fetch_opinions(self, scope: Scope) -> Iterator[dict]:
        cols = ", ".join(f"`{c}`" for c in OPINION_COLUMNS)
        sql = f"SELECT {cols} FROM {self._opinion_tables[scope]}"
        conn = self._conn()
        try:
            cur = conn.cursor(pymysql.cursors.SSCursor)
            try:
                self._run(cur, sql)
                for row in cur:
                    yield dict(zip(OPINION_COLUMNS, row))
            finally:
                cur.close()
        finally:
            conn.close()

    def fetch_flu_warning(self) -> list[dict]:
        """Compatibility for the old sync runner; the weekly source is retired."""
        return []

    def fetch_daily_count(self) -> Iterator[dict]:
        cols = ", ".join(f"`{c}`" for c in DAILY_COUNT_COLUMNS)
        conn = self._conn()
        try:
            cur = conn.cursor(pymysql.cursors.SSCursor)
            try:
                self._run(cur, f"SELECT {cols} FROM {self.true_volume_table}")
                for row in cur:
                    yield dict(zip(DAILY_COUNT_COLUMNS, row))
            finally:
                cur.close()
        finally:
            conn.close()

    def count_daily_count(self) -> int:
        conn = self._conn()
        try:
            cur = conn.cursor()
            try:
                self._run(cur, f"SELECT COUNT(*) FROM {self.true_volume_table}")
                row = cur.fetchone()
                return int(row[0]) if row else 0
            finally:
                cur.close()
        finally:
            conn.close()
