import logging
import secrets
from contextlib import asynccontextmanager

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI

from app.api import agent as agent_api
from app.api import meta as meta_api
from app.api import opinions as opinions_api
from app.api import overview as overview_api
from app.core.config import Settings
from app.dicts.seed import SEEDS_DIR, seed_dicts
from app.dify.auth import LoginLimiter
from app.dify.client import DifyClient
from app.dify.runner import FileUrlCache
from app.dify.store import make_agent_engine
from app.providers.volume import MockVolumeProvider
from app.store.db import init_schema, make_engine
from app.sync.runner import cache_is_empty, run_sync
from app.sync.source import MySQLSource

log = logging.getLogger(__name__)


def _start_scheduler(app: FastAPI) -> BackgroundScheduler:
    settings: Settings = app.state.settings
    engine = app.state.engine

    def job():
        result = run_sync(engine, MySQLSource(settings))
        log.info("sync finished: %s", result)

    sched = BackgroundScheduler(daemon=True)
    sched.add_job(job, "interval", minutes=settings.sync_interval_minutes, id="sync",
                  max_instances=1, coalesce=True)
    if cache_is_empty(engine):
        sched.add_job(job, id="sync-initial", max_instances=1)
    sched.start()
    return sched


def create_app(
    settings: Settings | None = None, dify_transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    settings = settings or Settings()
    engine = make_engine(settings.local_db_path)
    init_schema(engine)
    seed_dicts(engine, SEEDS_DIR)

    dify = DifyClient(settings.dify_base_url, settings.dify_api_key, settings.dify_user, transport=dify_transport)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        sched = _start_scheduler(app) if settings.sync_enabled and not settings.offline else None
        try:
            yield
        finally:
            if sched:
                sched.shutdown(wait=False)
            await dify.aclose()

    app = FastAPI(title="舆情多智能体研判平台", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.volume = MockVolumeProvider(engine)
    app.state.dify = dify
    app.state.agent_engine = make_agent_engine(settings.agent_db_path)
    app.state.file_cache = FileUrlCache()
    app.state.agent_tasks = set()
    app.state.params_cache = None
    app.state.login_limiter = LoginLimiter()
    app.state.session_secret = settings.agent_session_secret or secrets.token_hex(32)
    app.include_router(agent_api.auth_router)
    app.include_router(agent_api.router)
    app.include_router(meta_api.router)
    app.include_router(opinions_api.router)
    app.include_router(overview_api.router)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
