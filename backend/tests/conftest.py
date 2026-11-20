import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(sync_enabled=False, local_db_path=str(tmp_path / "t.db")))
    with TestClient(app) as c:
        yield c
