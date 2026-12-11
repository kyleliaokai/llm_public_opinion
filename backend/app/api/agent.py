import hmac
import json
import re
import time
from typing import Literal
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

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
from app.dify.client import DifyClient, DifyError
from app.dify.runner import start_chat
from app.dify.sanitize import map_files, rewrite_file_links
from app.dify.store import delete_traces, first_queries, load_traces

PARAMS_TTL_S = 600
FILE_LOOKUP_MAX_PAGES = 10
_UUID = re.compile(r"[0-9a-f-]{36}")

auth_router = APIRouter(prefix="/api/agent", tags=["agent"])
router = APIRouter(prefix="/api/agent", tags=["agent"], dependencies=[Depends(require_agent_access)])


class AuthBody(BaseModel):
    code: str


@auth_router.get("/auth")
def auth_status(request: Request):
    state = request.app.state
    code = state.settings.agent_access_code
    ok = not code or verify_session(state.session_secret, code, request.cookies.get(SESSION_COOKIE), time.time())
    return envelope({"required": bool(code), "ok": ok}, source="real",
                    as_of=get_as_of(state.engine, state.settings))


@auth_router.post("/auth")
async def login(body: AuthBody, request: Request, response: Response):
    # async：限流计数的读改写在事件循环里完成，中间没有 await，不会与其他请求交错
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
        SESSION_COOKIE, sign_session(state.session_secret, expected, now),
        max_age=SESSION_TTL_S, httponly=True, samesite="lax", path="/api/agent", secure=is_https(request),
    )
    as_of = await run_in_threadpool(get_as_of, state.engine, state.settings)  # 读本地库，不占事件循环
    return envelope({"required": bool(expected), "ok": True}, source="real", as_of=as_of)


@auth_router.post("/logout")
def logout(request: Request, response: Response):
    state = request.app.state
    response.delete_cookie(SESSION_COOKIE, path="/api/agent")
    return envelope({"ok": True}, source="real", as_of=get_as_of(state.engine, state.settings))


def get_dify(request: Request) -> DifyClient:
    dify: DifyClient = request.app.state.dify
    if not dify.configured:
        raise HTTPException(503, "未配置 Dify")
    return dify


def _env(request: Request, data):
    state = request.app.state
    return envelope(data, source="real", as_of=get_as_of(state.engine, state.settings))


def _check_ids(*values: str, detail: str = "资源不存在") -> None:
    # 这些 id 来自浏览器并会拼进上游路径，必须是 UUID 形状
    if not all(_UUID.fullmatch(v) for v in values):  # fullmatch：`$` 会放过结尾的换行
        raise HTTPException(404, detail)


def _http_error(e: DifyError) -> HTTPException:
    return HTTPException(e.status if e.status in (400, 404) else 502, f"Dify：{e.message}")


async def _call(coro):
    try:
        return await coro
    except DifyError as e:
        raise _http_error(e) from e


class ChatBody(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


class StopBody(BaseModel):
    task_id: str


class FeedbackBody(BaseModel):
    rating: Literal["like", "dislike"] | None = None
    content: str | None = None


@router.get("/parameters")
async def parameters(request: Request, dify: DifyClient = Depends(get_dify)):
    state = request.app.state
    cached = state.params_cache
    if cached is None or time.monotonic() - cached[0] > PARAMS_TTL_S:
        raw = await _call(dify.parameters())
        data = {
            "opening_statement": raw.get("opening_statement") or "",
            "suggested_questions": raw.get("suggested_questions") or [],
        }
        state.params_cache = cached = (time.monotonic(), data)
    return _env(request, cached[1])


@router.get("/conversations")
async def conversations(
    request: Request,
    last_id: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    dify: DifyClient = Depends(get_dify),
):
    if last_id:
        _check_ids(last_id)
    page = await _call(dify.conversations(last_id, limit))
    rows = page.get("data") or []
    queries = first_queries(request.app.state.agent_engine, [r["id"] for r in rows])
    items = [
        {"id": r["id"], "name": (r.get("name") or "").strip() or queries.get(r["id"]) or "新对话",
         "updated_at": r.get("updated_at")}
        for r in rows
    ]
    return _env(request, {"items": items, "has_more": bool(page.get("has_more"))})


@router.get("/conversations/{cid}/messages")
async def conversation_messages(cid: str, request: Request, dify: DifyClient = Depends(get_dify)):
    _check_ids(cid)
    rows = sorted((await _call(dify.messages(cid))).get("data") or [], key=lambda m: m.get("created_at") or 0)
    traces = load_traces(request.app.state.agent_engine, [m["id"] for m in rows])
    items = [
        {
            "id": m["id"],
            "query": m.get("query") or "",
            "answer": rewrite_file_links(m.get("answer") or "", dify.origin, cid, m["id"]),
            "files": map_files(m.get("message_files"), cid, m["id"]),
            "feedback": (m.get("feedback") or {}).get("rating"),
            "created_at": m.get("created_at"),
            "trace": traces.get(m["id"]),
        }
        for m in rows
    ]
    return _env(request, {"items": items})


@router.delete("/conversations/{cid}")
async def delete_conversation(cid: str, request: Request, dify: DifyClient = Depends(get_dify)):
    # 所有专家共用同一个 Dify 用户，删除对所有人生效
    _check_ids(cid)
    try:
        await dify.delete_conversation(cid)
    except DifyError as e:
        if e.status != 404:  # 404：已被别人删掉，按删除成功处理
            raise _http_error(e) from e
    await run_in_threadpool(delete_traces, request.app.state.agent_engine, cid)
    return _env(request, {"ok": True})


@router.post("/chat")
async def chat(body: ChatBody, request: Request, dify: DifyClient = Depends(get_dify)):
    state = request.app.state
    if body.conversation_id:
        _check_ids(body.conversation_id)
    queue = start_chat(dify, state.agent_engine, state.file_cache, state.agent_tasks,
                       body.query, body.conversation_id)

    async def events():
        # 客户端断开时这里只是停止；后台任务继续跑完并保存执行过程
        while (item := await queue.get()) is not None:
            name, data = item
            yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/stop")
async def stop(body: StopBody, request: Request, dify: DifyClient = Depends(get_dify)):
    _check_ids(body.task_id)
    await _call(dify.stop(body.task_id))
    return _env(request, {"ok": True})


@router.post("/messages/{mid}/feedback")
async def feedback(mid: str, body: FeedbackBody, request: Request, dify: DifyClient = Depends(get_dify)):
    _check_ids(mid)
    await _call(dify.feedback(mid, body.rating, body.content))
    return _env(request, {"ok": True})


def _same_origin(dify: DifyClient, url: str) -> bool:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" == dify.origin


async def _find_in_history(dify: DifyClient, cid: str, mid: str, file_id: str) -> tuple[str, str] | None:
    first_id = None
    for _ in range(FILE_LOOKUP_MAX_PAGES):
        page = await dify.messages(cid, first_id)
        rows = sorted(page.get("data") or [], key=lambda m: m.get("created_at") or 0)
        for m in rows:
            if m.get("id") == mid:
                for f in m.get("message_files") or []:
                    if f.get("upload_file_id") == file_id and f.get("url"):
                        return f["url"], f.get("filename") or ""
                return None
        if not page.get("has_more") or not rows:
            return None
        first_id = rows[0]["id"]
    return None


@router.get("/files/{cid}/{mid}/{file_id}")
async def download_file(cid: str, mid: str, file_id: str, request: Request, dify: DifyClient = Depends(get_dify)):
    _check_ids(cid, mid, file_id, detail="文件不存在")
    cache = request.app.state.file_cache
    resp = None
    filename = ""
    try:
        cached = cache.get(file_id)
        if cached:
            url, filename = cached
            try:
                if _same_origin(dify, url):
                    resp = await dify.open_file(url)
            except DifyError as e:
                if e.status not in (403, 404):
                    raise
            if resp is None:
                cache.drop(file_id)
        if resp is None:
            found = await _find_in_history(dify, cid, mid, file_id)
            if not found or not _same_origin(dify, found[0]):
                raise HTTPException(404, "文件不存在")
            url, filename = found
            cache.put(file_id, url, filename)
            resp = await dify.open_file(url)
    except DifyError as e:
        raise _http_error(e) from e
    content_type = resp.headers.get("content-type", "application/octet-stream")
    mime = content_type.split(";", 1)[0].strip().lower()
    if mime.startswith("image/") and mime != "image/svg+xml":  # SVG 可带脚本，只许下载
        disposition = "inline"
    else:
        name = filename or urlsplit(url).path.rsplit("/", 1)[-1]
        disposition = f"attachment; filename*=UTF-8''{quote(name)}"
    headers = {"Content-Disposition": disposition, "X-Content-Type-Options": "nosniff"}
    return StreamingResponse(resp.aiter_bytes(), media_type=content_type,
                             headers=headers, background=BackgroundTask(resp.aclose))
