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


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(sync_enabled=False, local_db_path=str(tmp_path / "t.db")))
    with TestClient(app) as c:
        yield c
