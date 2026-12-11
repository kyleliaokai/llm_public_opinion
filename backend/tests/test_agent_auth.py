import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.dify.auth import SESSION_TTL_S, sign_session, verify_session
from app.main import create_app
from tests.dify_fixtures import BASE_URL, FakeDify


def _client(tmp_path, code):
    settings = Settings(
        sync_enabled=False,
        local_db_path=str(tmp_path / "t.db"),
        agent_db_path=str(tmp_path / "agent.db"),
        dify_base_url=BASE_URL,
        dify_api_key="k",
        dify_user="test",
        agent_access_code=code,
        agent_session_secret="test-secret",
    )
    return TestClient(create_app(settings, dify_transport=FakeDify().transport))


@pytest.fixture
def c(tmp_path):
    return _client(tmp_path, "暗号")


@pytest.fixture
def open_c(tmp_path):
    return _client(tmp_path, "")


def test_status_and_gate(c):
    assert c.get("/api/agent/auth").json()["data"] == {"required": True, "ok": False}
    assert c.get("/api/agent/parameters").status_code == 401
    assert c.get("/api/agent/parameters").json()["detail"] == "需要访问码"


def test_login_sets_cookie_then_access(c):
    r = c.post("/api/agent/auth", json={"code": "暗号"})
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 200 and "httponly" in cookie and "path=/api/agent" in cookie
    assert "samesite=lax" in cookie and f"max-age={SESSION_TTL_S}" in cookie
    assert c.get("/api/agent/auth").json()["data"]["ok"] is True and c.get("/api/agent/parameters").status_code == 200


def test_wrong_code_401_and_secure_cookie_behind_https(c):
    assert c.post("/api/agent/auth", json={"code": "错"}).json()["detail"] == "访问码不正确"
    r = c.post("/api/agent/auth", json={"code": "暗号"}, headers={"X-Forwarded-Proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()


def test_lockout_uses_rightmost_forwarded_ip(c):
    for i in range(5):
        c.post("/api/agent/auth", json={"code": "错"}, headers={"X-Forwarded-For": f"198.51.100.{i}, 203.0.113.4"})
    assert c.post("/api/agent/auth", json={"code": "错"}, headers={"X-Forwarded-For": "198.51.100.99, 203.0.113.4"}).status_code == 429
    assert c.post("/api/agent/auth", json={"code": "暗号"}, headers={"X-Forwarded-For": "203.0.113.5"}).status_code == 200


def test_correct_code_rejected_while_locked(c):
    h = {"X-Forwarded-For": "203.0.113.4"}
    for _ in range(5):
        c.post("/api/agent/auth", json={"code": "错"}, headers=h)
    r = c.post("/api/agent/auth", json={"code": "暗号"}, headers=h)
    assert r.status_code == 429 and r.json()["detail"] == "尝试次数过多，请 10 分钟后再试"


def test_success_resets_failures(c):
    h = {"X-Forwarded-For": "203.0.113.4"}
    for _ in range(4):
        c.post("/api/agent/auth", json={"code": "错"}, headers=h)
    assert c.post("/api/agent/auth", json={"code": "暗号"}, headers=h).status_code == 200
    for _ in range(4):
        c.post("/api/agent/auth", json={"code": "错"}, headers=h)
    assert c.post("/api/agent/auth", json={"code": "错"}, headers=h).status_code == 401


def test_logout_clears_cookie(c):
    c.post("/api/agent/auth", json={"code": "暗号"})
    assert c.get("/api/agent/parameters").status_code == 200
    r = c.post("/api/agent/logout")
    assert r.status_code == 200 and r.json()["data"] == {"ok": True}
    assert "path=/api/agent" in r.headers["set-cookie"].lower()
    assert c.get("/api/agent/parameters").status_code == 401


def test_no_code_configured_means_open(open_c):
    assert open_c.get("/api/agent/auth").json()["data"] == {"required": False, "ok": True}
    assert open_c.get("/api/agent/parameters").status_code == 200


def test_session_expiry_and_tamper():
    t = sign_session("s", now=1000.0)
    assert verify_session("s", t, 1000.0 + SESSION_TTL_S - 1) and not verify_session("s", t, 1000.0 + SESSION_TTL_S + 1)
    assert not verify_session("s2", t, 1001.0) and not verify_session("s", t.replace(".", ".0"), 1001.0) and not verify_session("s", None, 1.0)
    assert not verify_session("s", "garbage", 1.0) and not verify_session("s", "x.y", 1.0) and not verify_session("s", "", 1.0)
