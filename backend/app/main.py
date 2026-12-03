import logging
from contextlib import asynccontextmanager
import pymysql
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.api import meta as meta_api
from app.api import ingest as ingest_api
from app.api import opinions as opinions_api
from app.api import overview as overview_api
from app.api import warning as warning_api
from app.api import veracity as veracity_api
from app.core.config import Settings
from app.dicts.seed import SEEDS_DIR, seed_dicts
from app.providers.results import ResultSource
from app.providers.cache import QueryCache
from app.providers.publications import PublicationEvents
from app.providers.volume import DirectVolumeProvider, RealVolumeProvider
from app.store.db import init_schema, make_engine
from app.sync.worker import BackgroundWorker

log = logging.getLogger(__name__)


def _start_worker(app: FastAPI) -> BackgroundWorker:
    worker = BackgroundWorker(app.state.settings)
    worker.start()
    return worker


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = make_engine(settings.local_db_path)
    init_schema(engine)
    seed_dicts(engine, SEEDS_DIR)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = _start_worker(app) if settings.sync_enabled and not settings.offline else None
        try:
            yield
        finally:
            if worker:
                worker.shutdown(wait=False)

    app = FastAPI(title="舆情多智能体研判平台", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.veracity_cache = QueryCache(engine=engine, namespace="veracity")
    app.state.overview_warning_cache = QueryCache(engine=engine, namespace="overview-warning")
    app.state.volume_warning_cache = QueryCache(engine=engine, namespace="volume-warning")
    app.state.symptoms_cache = QueryCache(engine=engine, namespace="symptoms")
    app.state.publications = PublicationEvents(engine, settings)
    app.state.results = None if settings.offline else ResultSource(settings, engine=engine)
    app.state.volume = (DirectVolumeProvider(engine, app.state.results) if app.state.results is not None
                        else RealVolumeProvider(engine))

    @app.exception_handler(pymysql.MySQLError)
    async def database_error(request, exc):
        log.exception("result table query failed", exc_info=exc)
        return JSONResponse(status_code=503, content={"detail": "数据库查询失败，请重试"})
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
