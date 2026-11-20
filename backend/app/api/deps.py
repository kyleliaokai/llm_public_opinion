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
    return request.app.state.volume


def get_as_of(engine: Engine, settings: Settings) -> date:
    if settings.as_of_override:
        return settings.as_of_override
    v = meta_get(engine, "as_of")
    return date.fromisoformat(v) if v else date.today()
