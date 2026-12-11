import hmac
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.api.deps import get_as_of
from app.core.envelope import envelope
from app.dify.auth import (
    SESSION_COOKIE,
    SESSION_TTL_S,
    client_ip,
    is_https,
    require_agent_access,
    sign_session,
    verify_session,
)

auth_router = APIRouter(prefix="/api/agent", tags=["agent"])
router = APIRouter(prefix="/api/agent", tags=["agent"], dependencies=[Depends(require_agent_access)])


class AuthBody(BaseModel):
    code: str


@auth_router.get("/auth")
def auth_status(request: Request):
    state = request.app.state
    required = bool(state.settings.agent_access_code)
    ok = not required or verify_session(state.session_secret, request.cookies.get(SESSION_COOKIE), time.time())
    return envelope({"required": required, "ok": ok}, source="real",
                    as_of=get_as_of(state.engine, state.settings))


@auth_router.post("/auth")
def login(body: AuthBody, request: Request, response: Response):
    state = request.app.state
    expected = state.settings.agent_access_code
    ip, now = client_ip(request), time.time()
    if expected:
        if state.login_limiter.locked(ip, now):
            raise HTTPException(429, "尝试次数过多，请 10 分钟后再试")
        if not hmac.compare_digest(body.code.encode("utf-8"), expected.encode("utf-8")):
            state.login_limiter.record_failure(ip, now)
            raise HTTPException(401, "访问码不正确")
        state.login_limiter.reset(ip)
    response.set_cookie(
        SESSION_COOKIE, sign_session(state.session_secret, now),
        max_age=SESSION_TTL_S, httponly=True, samesite="lax", path="/api/agent", secure=is_https(request),
    )
    return envelope({"required": bool(expected), "ok": True}, source="real",
                    as_of=get_as_of(state.engine, state.settings))


@auth_router.post("/logout")
def logout(request: Request, response: Response):
    state = request.app.state
    response.delete_cookie(SESSION_COOKIE, path="/api/agent")
    return envelope({"ok": True}, source="real", as_of=get_as_of(state.engine, state.settings))


@router.get("/ping")
def ping():
    # Temporary, removed in Task 7.
    return {"ok": True}
