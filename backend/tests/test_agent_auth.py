import asyncio
import inspect

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import agent as agent_api
from app.core.config import Settings
from app.dify.auth import SESSION_COOKIE, SESSION_TTL_S, sign_session, verify_session
from app.main import create_app
from tests.dify_fixtures import BASE_URL, FakeDify


def _app(tmp_path, code):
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
    return create_app(settings, dify_transport=FakeDify().transport)


def _client(tmp_path, code):
    return TestClient(_app(tmp_path, code))


def _cookie(token):
    return {"Cookie": f"{SESSION_COOKIE}={token}"}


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
    assert c.delete("/api/agent/conversations/648a0831-9f7d-42f4-9f57-3719798a78e5").status_code == 401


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
    t = sign_session("s", "c", now=1000.0)
    assert verify_session("s", "c", t, 1000.0 + SESSION_TTL_S - 1) and not verify_session("s", "c", t, 1000.0 + SESSION_TTL_S + 1)
    assert not verify_session("s2", "c", t, 1001.0) and not verify_session("s", "c", t.replace(".", ".0"), 1001.0)
    assert not verify_session("s", "c", None, 1.0) and not verify_session("s", "c2", t, 1001.0) and not verify_session("s", "", t, 1001.0)
    assert not verify_session("s", "c", "garbage", 1.0) and not verify_session("s", "c", "x.y", 1.0) and not verify_session("s", "c", "", 1.0)


def test_changing_access_code_invalidates_cookie(tmp_path):
    token = _client(tmp_path, "甲").post("/api/agent/auth", json={"code": "甲"}).cookies[SESSION_COOKIE]
    same = _client(tmp_path, "甲")  # 同密钥同访问码重建：旧 Cookie 仍有效（对照）
    assert same.get("/api/agent/parameters", headers=_cookie(token)).status_code == 200
    changed = _client(tmp_path, "乙")
    r = changed.get("/api/agent/parameters", headers=_cookie(token))
    assert r.status_code == 401 and r.json()["detail"] == "需要访问码"
    assert changed.get("/api/agent/auth", headers=_cookie(token)).json()["data"] == {"required": True, "ok": False}


def test_cookie_issued_without_code_rejected_once_code_set(tmp_path):
    token = _client(tmp_path, "").post("/api/agent/auth", json={"code": ""}).cookies[SESSION_COOKIE]
    assert _client(tmp_path, "暗号").get("/api/agent/parameters", headers=_cookie(token)).status_code == 401


def test_lockout_reads_every_forwarded_for_line(c):
    # 代理另起一行追加真实 IP 时，伪造的第一行不能换掉计数用的 IP
    for i in range(5):
        h = [("x-forwarded-for", f"198.51.100.{i}"), ("x-forwarded-for", "203.0.113.4")]
        assert c.post("/api/agent/auth", json={"code": "错"}, headers=h).status_code == 401
    h = [("x-forwarded-for", "198.51.100.99"), ("x-forwarded-for", "203.0.113.4")]
    assert c.post("/api/agent/auth", json={"code": "错"}, headers=h).status_code == 429


def test_secure_cookie_reads_every_forwarded_proto_line(c):
    h = [("x-forwarded-proto", "http"), ("x-forwarded-proto", "https")]
    assert "secure" in c.post("/api/agent/auth", json={"code": "暗号"}, headers=h).headers["set-cookie"].lower()


def test_login_is_async_and_reads_as_of_off_the_event_loop(c, monkeypatch):
    # 限流的读改写在事件循环里一气呵成；唯一的磁盘读取（as_of）放到线程池
    assert inspect.iscoroutinefunction(agent_api.login)
    real, seen = agent_api.get_as_of, []

    def spy(*args):
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")
        return real(*args)

    monkeypatch.setattr(agent_api, "get_as_of", spy)
    assert c.post("/api/agent/auth", json={"code": "暗号"}).status_code == 200
    assert seen == ["thread"]


@pytest.mark.anyio
async def test_concurrent_wrong_codes_lock_after_exactly_five(tmp_path):
    transport = httpx.ASGITransport(app=_app(tmp_path, "暗号"))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        h = {"X-Forwarded-For": "203.0.113.4"}
        rs = await asyncio.gather(*(ac.post("/api/agent/auth", json={"code": "错"}, headers=h) for _ in range(12)))
    codes = sorted(r.status_code for r in rs)
    assert codes == [401] * 5 + [429] * 7
