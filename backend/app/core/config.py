from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(REPO_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore")

    mysql_host: str = ""
    mysql_port: int = 6033
    mysql_user: str = ""
    mysql_password: str = Field(default="", repr=False)
    mysql_database: str = "all_world_virus_prediction"
    # Legacy values are used only to preserve existing cache fingerprints, never for queries.
    mysql_warning_database: str = "global_chinese_public_opinion"
    mysql_daily_count_table: str = "public_opinion_daily_count"
    mysql_domestic_table: str = "public_opinion_domestic"
    mysql_overseas_table: str = "public_opinion_overseas"
    mysql_warning_table: str = "public_opinion_flu_warning"
    mysql_volume_warning_table: str = "public_opinion_volume_warning_daily"
    mysql_charset: str = "utf8mb4"
    mysql_connect_timeout: int = Field(default=15, ge=1, le=31536000)
    mysql_read_timeout: int = Field(default=300, ge=1)
    mysql_doubtful_daily_count_table: str = "public_opinion_doubtful_daily_count"
    mysql_publication_table: str = "public_opinion_publication_daily"
    local_db_path: str = "backend/local.db"
    sync_enabled: bool = True
    sync_interval_minutes: int = 60
    ingest_refresh_seconds: int = Field(default=30, ge=5, le=3600)
    result_cache_seconds: int = Field(default=30, ge=1, le=3600)
    result_sync_max_days: int = Field(default=7, ge=3, le=90)
    result_batch_size: int = Field(default=1000, ge=1, le=10000)
    result_structured_enabled: bool = True
    result_count_interval_minutes: int = Field(default=360, ge=1)
    result_count_timeout_seconds: int = Field(default=120, ge=1, le=3600)
    veracity_sync_enabled: bool = False
    veracity_sync_interval_minutes: int = Field(default=10, ge=1)
    veracity_batch_size: int = Field(default=10000, ge=10000, le=100000)
    veracity_parallel_days: int = Field(default=2, ge=1, le=4)
    veracity_sync_max_days: int = Field(default=7, ge=1, le=366)
    veracity_day_timeout_seconds: int = Field(default=600, ge=1)
    as_of_override: date | None = None
    offline: bool = False
    dify_base_url: str = ""
    dify_api_key: str = ""
    dify_user: str = "yuqing-platform"
    agent_db_path: str = "backend/agent.db"
    agent_access_code: str = ""
    agent_session_secret: str = ""

    query_engine: Literal['mysql', 'embedded'] = 'mysql'
    embedded_directory: str = 'backend/analytics-snapshots'

    @field_validator('embedded_directory')
    @classmethod
    def _embedded_absolute(cls, value: str) -> str:
        path = Path(value)
        return str(path if path.is_absolute() else REPO_ROOT / path)

    @field_validator("mysql_database", "mysql_warning_database", "mysql_daily_count_table",
                     "mysql_domestic_table", "mysql_overseas_table", "mysql_warning_table",
                     "mysql_doubtful_daily_count_table", "mysql_publication_table", "mysql_volume_warning_table")
    @classmethod
    def _identifier(cls, v: str) -> str:
        if not v or len(v) > 64 or not all(char.isascii() and (char.isalnum() or char == "_") for char in v):
            raise ValueError("数据库名和表名只能包含英文字母、数字和下划线，长度为 1 到 64")
        return v

    @field_validator("local_db_path", "agent_db_path")
    @classmethod
    def _absolute(cls, v: str) -> str:
        p = Path(v)
        return str(p if p.is_absolute() else REPO_ROOT / p)
