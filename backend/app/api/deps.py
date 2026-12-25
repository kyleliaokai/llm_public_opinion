from datetime import date

from fastapi import Request
from sqlalchemy import Engine

from app.core.config import Settings
from app.providers.volume import VolumeProvider
from app.store.db import meta_get


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


def get_volume(request: Request) -> VolumeProvider:
    return getattr(request.state, "volume", request.app.state.volume)


def get_as_of(engine: Engine, settings: Settings, source=None) -> date:
    if settings.as_of_override:
        return settings.as_of_override
    if source is not None:
        tables = source.table_status()
        dates = [tables[key]["latest"] for key in ("domestic", "overseas", "daily_count") if tables[key]["latest"]]
        return date.fromisoformat(max(dates)) if dates else date.today()
    v = meta_get(engine, "as_of")
    return date.fromisoformat(v) if v else date.today()


def get_results(request: Request):
    return getattr(request.state, "results", request.app.state.results)
