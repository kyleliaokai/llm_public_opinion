import logging
import asyncio
import secrets
from contextlib import asynccontextmanager, ExitStack

import httpx
import pymysql
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from app.api import agent as agent_api
from app.api import meta as meta_api
from app.api import ingest as ingest_api
from app.api import opinions as opinions_api
from app.api import overview as overview_api
from app.api import warning as warning_api
from app.api import veracity as veracity_api
from app.core.config import Settings
from app.dicts.seed import SEEDS_DIR, seed_dicts
from app.dify.auth import LoginLimiter
from app.dify.client import DifyClient
from app.dify.runner import FileUrlCache
from app.dify.store import make_agent_engine
from app.providers.results import ResultSource
from app.providers.cache import QueryCache
from app.providers.page_cache import PageQueryCache
from app.providers.publications import PublicationEvents
from app.providers.volume import DirectVolumeProvider, MockVolumeProvider, RealVolumeProvider
from app.store.db import init_schema, make_engine
from app.sync.runner import cache_is_empty, run_sync
from app.sync.source import MySQLSource
from app.sync.worker import BackgroundWorker

log = logging.getLogger(__name__)


def _start_scheduler(app: FastAPI) -> BackgroundScheduler:
    # 旧的单进程定时同步，当前不启用：后台任务由 _start_worker 负责。保留以便需要时切回。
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


def _start_worker(app: FastAPI) -> BackgroundWorker:
    worker = BackgroundWorker(app.state.settings)
    worker.start()
    return worker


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
        worker = _start_worker(app) if settings.sync_enabled and not settings.offline else None
        try:
            yield
        finally:
            if worker:
                worker.shutdown(wait=False)
            await dify.aclose()

    app = FastAPI(title="舆情多智能体研判平台", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.veracity_cache = QueryCache(ttl=settings.result_cache_seconds, engine=engine, namespace="veracity")
    app.state.overview_warning_cache = QueryCache(ttl=settings.result_cache_seconds, engine=engine, namespace="overview-warning")
    app.state.volume_warning_cache = QueryCache(ttl=settings.result_cache_seconds, engine=engine, namespace="volume-warning")
    app.state.symptoms_cache = QueryCache(engine=engine, namespace="symptoms")
    app.state.page_cache = PageQueryCache(settings, engine)
    app.state.publications = PublicationEvents(engine, settings)
    app.state.results = None if settings.offline else ResultSource(settings, engine=engine)
    # 需要切回模拟声量时，把下面这行换成 app.state.volume = MockVolumeProvider(engine)
    app.state.volume = (DirectVolumeProvider(engine, app.state.results) if app.state.results is not None
                        else RealVolumeProvider(engine))

    app.state.dify = dify
    app.state.agent_engine = make_agent_engine(settings.agent_db_path)
    app.state.file_cache = FileUrlCache()
    app.state.agent_tasks = set()
    app.state.params_cache = None
    app.state.login_limiter = LoginLimiter()
    app.state.session_secret = settings.agent_session_secret or secrets.token_hex(32)

    if settings.query_engine == 'embedded':
        from app.embedded.store import SnapshotStore
        from app.embedded.providers import EmbeddedResults, EmbeddedVolume
        store = SnapshotStore(settings, engine)
        direct_results, direct_volume = app.state.results, app.state.volume
        app.state.results = EmbeddedResults(settings, engine=engine)
        app.state.volume = EmbeddedVolume(engine)
        analytical_slots = asyncio.Semaphore(2)

        @app.middleware('http')
        async def analytical_snapshot(request, call_next):
            path = request.url.path
            applies = (path.startswith('/api/overview/') or path.startswith('/api/meta/')
                       or path in {'/api/warning/volume', '/api/warning/volume/keyword-coverage', '/api/veracity/summary', '/api/veracity/symptoms', '/api/veracity/samples', '/api/opinions',
                                   '/api/ingest/status', '/api/ingest/coverage', '/api/ingest/country-volume'})
            if not applies:
                return await call_next(request)
            async with analytical_slots:
                # Only snapshot acquisition can trigger fallback. Handler failures must
                # propagate normally, without executing the endpoint a second time.
                with ExitStack() as stack:
                    try:
                        stack.enter_context(store.pin())
                    except Exception as exc:
                        log.debug("Analytical snapshot unavailable; using database providers: %s", exc)
                        request.state.results = direct_results
                        request.state.volume = direct_volume
                        version = await app.state.publications.snapshot()
                        return await app.state.page_cache.respond(request, call_next, version)
                    else:
                        request.state.results = app.state.results
                        request.state.volume = app.state.volume
                        if path == '/api/veracity/samples':
                            from app.embedded.store import current
                            return await app.state.page_cache.respond(
                                request, call_next, current().manifest['id'])
                    return await call_next(request)

    @app.exception_handler(pymysql.MySQLError)
    async def database_error(request, exc):
        log.exception("result table query failed", exc_info=exc)
        return JSONResponse(status_code=503, content={"detail": "数据库查询失败，请重试"})
    app.include_router(agent_api.auth_router)
    app.include_router(agent_api.router)
    app.include_router(meta_api.router)
    app.include_router(opinions_api.router)
    app.include_router(overview_api.router)
    app.include_router(warning_api.router)
    app.include_router(veracity_api.router)
    app.include_router(ingest_api.router)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
