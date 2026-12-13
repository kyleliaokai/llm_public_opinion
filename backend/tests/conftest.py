import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.dicts.repo import load_normalizer
from app.dicts.seed import SEEDS_DIR, seed_dicts
from app.main import create_app
from app.store.db import init_schema, make_engine


@pytest.fixture
def engine(tmp_path):
    eng = make_engine(str(tmp_path / "t.db"))
    init_schema(eng)
    seed_dicts(eng, SEEDS_DIR)
    return eng


@pytest.fixture
def normalizer(engine):
    return load_normalizer(engine)




from sqlalchemy import func, select  # noqa: E402

from app.store import schema  # noqa: E402
from app.sync.runner import run_sync  # noqa: E402
from tests.fixtures import DOMESTIC, OVERSEAS, WARNING, FakeSource  # noqa: E402


@pytest.fixture
def synced_engine(engine):
    run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    return engine


def _where(table, eq):
    return [table.c[k] == v for k, v in eq.items()]


def count(engine, table, **eq):
    t = schema.metadata.tables[table]
    with engine.connect() as c:
        return c.execute(select(func.count()).select_from(t).where(*_where(t, eq))).scalar()


def one(engine, table, **eq):
    t = schema.metadata.tables[table]
    with engine.connect() as c:
        return c.execute(select(t).where(*_where(t, eq))).first()


def pending(engine, kind, alias_raw):
    t = schema.alias_pending
    with engine.connect() as c:
        return c.execute(select(t.c.count).where(t.c.kind == kind, t.c.alias_raw == alias_raw)).scalar()


def last_sync_log(engine):
    t = schema.sync_log
    with engine.connect() as c:
        return c.execute(select(t).order_by(t.c.id.desc()).limit(1)).first()


@pytest.fixture
def client(synced_engine, tmp_path):
    path = synced_engine.url.database
    app = create_app(
        Settings(
            sync_enabled=False,
            local_db_path=path,
            agent_db_path=str(tmp_path / "agent.db"),
            dify_base_url="",
            dify_api_key="",
            dify_user="test",
            agent_access_code="",
            agent_session_secret="",
        )
    )
    with TestClient(app) as c:
        yield c


@pytest.fixture
def anyio_backend():
    return "asyncio"
