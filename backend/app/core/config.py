from datetime import date
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(REPO_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore")

    mysql_host: str = ""
    mysql_port: int = 6033
    mysql_user: str = ""
    mysql_password: str = ""
    local_db_path: str = "backend/local.db"
    sync_enabled: bool = True
    sync_interval_minutes: int = 60
    as_of_override: date | None = None
    offline: bool = False
    dify_base_url: str = ""
    dify_api_key: str = ""
    dify_user: str = "yuqing-platform"
    agent_db_path: str = "backend/agent.db"
    agent_access_code: str = ""
    agent_session_secret: str = ""

    @field_validator("local_db_path", "agent_db_path")
    @classmethod
    def _absolute(cls, v: str) -> str:
        p = Path(v)
        return str(p if p.is_absolute() else REPO_ROOT / p)
