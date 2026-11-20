from typing import Any, Callable, Iterator, Literal, Protocol

import pymysql
import pymysql.cursors

from app.core.config import Settings
from app.core.readonly import assert_readonly

Scope = Literal["domestic", "overseas"]

TABLE_OPINION = {
    "domestic": "`all_world_virus_prediction`.`public_opinion_domestic`",
    "overseas": "`all_world_virus_prediction`.`public_opinion_overseas`",
}
TABLE_DAILY_COUNT = "`all_world_virus_prediction`.`public_opinion_daily_count`"
TABLE_FLU_WARNING = "`global_chinese_public_opinion`.`public_opinion_flu_warning`"

OPINION_COLUMNS = ("id", "_id", "doc_id", "headline", "content", "summry", "keyword", "province", "city",
                   "country", "source", "pub_type", "pub_time", "doc_url", "like_cnt", "forward_cnt",
                   "reply_cnt", "view_cnt")
WARNING_COLUMNS = ("id", "region_code", "region_name", "record_type", "forecast_type", "year", "week",
                   "start_date", "end_date", "origin_year", "origin_week", "forecast_origin_date", "horizon",
                   "actual_rate", "predicted_rate", "threshold_rate", "level_code", "level_name", "is_alarm",
                   "risk_score", "model_version", "rule_version", "source_metadata")


class OpinionSource(Protocol):
    def fetch_opinions(self, scope: Scope) -> Iterator[dict]: ...
    def fetch_flu_warning(self) -> list[dict]: ...
    def count_daily_count(self) -> int: ...


class MySQLSource:
    """Read-only access to the RDS tables. Every statement passes assert_readonly first."""

    def __init__(self, settings: Settings, connect: Callable[..., Any] = pymysql.connect):
        self._settings = settings
        self._connect = connect

    def _conn(self):
        s = self._settings
        return self._connect(host=s.mysql_host, port=s.mysql_port, user=s.mysql_user, password=s.mysql_password,
                             charset="utf8mb4", connect_timeout=15, read_timeout=300)

    def _run(self, cur, sql: str):
        assert_readonly(sql)
        cur.execute(sql)

    def fetch_opinions(self, scope: Scope) -> Iterator[dict]:
        cols = ", ".join(f"`{c}`" for c in OPINION_COLUMNS)
        sql = f"SELECT {cols} FROM {TABLE_OPINION[scope]}"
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
        cols = ", ".join(f"`{c}`" for c in WARNING_COLUMNS)
        sql = f"SELECT {cols} FROM {TABLE_FLU_WARNING} WHERE `is_current` = 1"
        conn = self._conn()
        try:
            cur = conn.cursor()
            try:
                self._run(cur, sql)
                return [dict(zip(WARNING_COLUMNS, r)) for r in cur.fetchall()]
            finally:
                cur.close()
        finally:
            conn.close()

    def count_daily_count(self) -> int:
        conn = self._conn()
        try:
            cur = conn.cursor()
            try:
                self._run(cur, f"SELECT COUNT(*) FROM {TABLE_DAILY_COUNT}")
                row = cur.fetchone()
                return int(row[0]) if row else 0
            finally:
                cur.close()
        finally:
            conn.close()
