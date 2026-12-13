import copy
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.dify.store import load_traces, save_trace
from app.main import create_app
from tests.dify_fixtures import BASE_URL, FIXTURES, FakeDify

CID = "648a0831-9f7d-42f4-9f57-3719798a78e5"
MID = "c3d38796-5ba3-48eb-b6ed-2a244cbc2d74"
PNG_ID = "cb9b3aaa-9f1a-4939-996c-beebf5bfc60c"
TASK = "55555555-5555-5555-5555-555555555555"
DOCX_ID = "42e672cc-742c-4482-bf16-19c455630ddb"


def _app(tmp_path, base_url, transport):
    settings = Settings(
        sync_enabled=False,
        local_db_path=str(tmp_path / "t.db"),
        agent_db_path=str(tmp_path / "agent.db"),
        dify_base_url=base_url,
        dify_api_key="k" if base_url else "",
        dify_user="u",
        agent_access_code="",
        agent_session_secret="s",
    )
    return create_app(settings, dify_transport=transport)


@pytest.fixture
def api(tmp_path):
    fake = FakeDify()
    with TestClient(_app(tmp_path, BASE_URL, fake.transport)) as c:
        yield c, fake


@pytest.fixture
def open_c(tmp_path):
    with TestClient(_app(tmp_path, "", None)) as c:
        yield c


def _chat(c, query="广东和湖北26年声量对比"):
    with c.stream("POST", "/api/agent/chat", json={"query": query, "conversation_id": None}) as r:
        return r, "".join(r.iter_text())


def _end_files(text):
    return json.loads(text.split("event: end\ndata: ")[1].split("\n")[0])["files"]


def test_not_configured_503(open_c):
    r = open_c.get("/api/agent/parameters")
    assert r.status_code == 503 and r.json()["detail"] == "未配置 Dify"


def test_parameters_cached(api):
    c, fake = api
    d = c.get("/api/agent/parameters").json()["data"]
    c.get("/api/agent/parameters")
    assert d["suggested_questions"] and d["opening_statement"]
    assert sum(r.url.path == "/v1/parameters" for r in fake.calls) == 1


def test_chat_stream_then_history_has_trace(api):
    c, fake = api
    r, text = _chat(c)
    assert r.headers["x-accel-buffering"] == "no" and r.headers["cache-control"] == "no-cache"
    assert text.startswith("event: meta") and text.count("event: node") == 34 and "event: end" in text
    cid = json.loads(text.split("event: meta\ndata: ")[1].split("\n")[0])["conversation_id"]
    items = c.get(f"/api/agent/conversations/{cid}/messages").json()["data"]["items"]
    assert items[0]["trace"]["status"] == "succeeded" and "dify.example" not in items[0]["answer"]
    assert items[0]["files"][1]["url"].startswith(f"/api/agent/files/{cid}/")
    assert items[0]["feedback"] is None


def test_history_trace_null_and_feedback_mapped(api):
    c, fake = api
    page = copy.deepcopy(fake.messages_pages[0])
    older = copy.deepcopy(page["data"][0])
    older.update(id="a" * 8 + "-0000-0000-0000-000000000000", created_at=1, feedback={"rating": "like"})
    page["data"] = [page["data"][0], older]
    fake.messages_pages = [page]
    items = c.get(f"/api/agent/conversations/{CID}/messages").json()["data"]["items"]
    assert [i["created_at"] for i in items] == sorted(i["created_at"] for i in items)
    assert items[0]["feedback"] == "like" and items[0]["trace"] is None


def test_conversation_name_falls_back_to_first_query(api):
    c, fake = api
    c1, c2 = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
    fake.conversations_page = {
        "has_more": True,
        "data": [
            {"id": c1, "name": " ", "updated_at": 5},
            {"id": c2, "name": "", "updated_at": 4},
        ],
    }
    save_trace(c.app.state.agent_engine, {"message_id": "m1", "conversation_id": c1, "query": "那湖南呢",
                                          "status": "succeeded", "created_at": "2026-01-01"})
    d = c.get("/api/agent/conversations?limit=20").json()["data"]
    assert [i["name"] for i in d["items"]] == ["那湖南呢", "新对话"] and d["has_more"] is True
    assert d["items"][0] == {"id": c1, "name": "那湖南呢", "updated_at": 5}
    assert c.get("/api/agent/conversations?limit=0").status_code == 422
    assert c.get("/api/agent/conversations?limit=101").status_code == 422


def test_file_served_from_stream_cache_without_messages_call(api):
    c, fake = api
    _, text = _chat(c)
    png_url = next(f["url"] for f in _end_files(text) if f["type"] == "image")
    fake.calls.clear()
    r = c.get(png_url)
    assert r.status_code == 200 and r.content == b"PNGDATA" and r.headers["content-type"].startswith("image/")
    assert r.headers["content-disposition"].startswith("inline")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert not any(x.url.path == "/v1/messages" for x in fake.calls)


def test_svg_is_downloaded_never_inline(api):
    c, _ = api
    svg_id = "77777777-7777-7777-7777-777777777777"
    c.app.state.file_cache.put(svg_id, f"http://dify.example/files/tools/{svg_id}.svg?sign=x", "图.svg")
    r = c.get(f"/api/agent/files/{CID}/{MID}/{svg_id}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_expired_cached_url_falls_back_to_messages(api):
    c, fake = api
    _, text = _chat(c)
    docx_url = next(f["url"] for f in _end_files(text) if f["type"] == "document")
    fake.file_status["x"] = 403
    page = json.loads((FIXTURES / "messages.json").read_text(encoding="utf-8"))
    for f in page["data"][0]["message_files"]:
        f["url"] = f["url"].replace("sign=x", "sign=fresh")
    fake.messages_pages = [page]
    fake.calls.clear()
    r = c.get(docx_url)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert "filename*=UTF-8''" in r.headers["content-disposition"]
    assert any(x.url.path == "/v1/messages" for x in fake.calls)
    assert "sign=fresh" in c.app.state.file_cache.get(DOCX_ID)[0]


def test_file_lookup_pages_with_first_id_and_404(api):
    c, fake = api
    msg = json.loads((FIXTURES / "messages.json").read_text(encoding="utf-8"))["data"][0]
    other = {**msg, "id": "33333333-3333-3333-3333-333333333333", "created_at": 5, "message_files": []}
    older = {**msg, "id": "44444444-4444-4444-4444-444444444444", "created_at": 3, "message_files": []}
    fake.messages_pages = [
        {"has_more": True, "data": [older, other]},
        {"has_more": False, "data": [msg]},
    ]
    r = c.get(f"/api/agent/files/{CID}/{MID}/{DOCX_ID}")
    assert r.status_code == 200
    msgs = [x for x in fake.calls if x.url.path == "/v1/messages"]
    assert len(msgs) == 2 and "first_id" not in msgs[0].url.params
    assert msgs[1].url.params["first_id"] == older["id"]
    c.app.state.file_cache.drop(DOCX_ID)
    fake.messages_pages = [{"has_more": False, "data": [other]}]
    fake._messages_served = 0
    r = c.get(f"/api/agent/files/{CID}/{MID}/{DOCX_ID}")
    assert r.status_code == 404 and r.json()["detail"] == "文件不存在"


def test_file_foreign_origin_is_404_and_not_fetched(api):
    c, fake = api
    c.app.state.file_cache.put(PNG_ID, "http://198.51.100.7/files/tools/x.png?sign=x", "a.png")
    fake.calls.clear()
    page = {"has_more": False, "data": []}
    fake.messages_pages = [page]
    r = c.get(f"/api/agent/files/{CID}/{MID}/{PNG_ID}")
    assert r.status_code == 404
    assert not any(x.url.host == "198.51.100.7" for x in fake.calls)


def test_path_params_must_be_uuid_shaped(api):
    c, fake = api
    assert c.get(f"/api/agent/files/{CID}/{MID}/..%2Fx").status_code == 404
    assert c.get("/api/agent/conversations/not-a-uuid/messages").status_code == 404
    assert c.post("/api/agent/messages/bad_id/feedback", json={"rating": "like"}).status_code == 404
    assert not fake.calls


def test_stop_feedback_and_dify_errors(api):
    c, fake = api
    assert c.post("/api/agent/stop", json={"task_id": TASK}).json()["data"] == {"ok": True}
    assert c.post(f"/api/agent/messages/{MID}/feedback", json={"rating": "like", "content": None}).json()["data"] == {"ok": True}
    assert c.post(f"/api/agent/messages/{MID}/feedback", json={"rating": None, "content": None}).status_code == 200
    paths = [x.url.path for x in fake.calls]
    assert f"/v1/chat-messages/{TASK}/stop" in paths and f"/v1/messages/{MID}/feedbacks" in paths

    err = httpx.Response(404, json={"message": "no such message"})
    c.app.state.dify._client._transport = httpx.MockTransport(lambda r: err)
    r = c.post(f"/api/agent/messages/{MID}/feedback", json={"rating": "like"})
    assert r.status_code == 404 and r.json()["detail"] == "Dify：no such message"

    def boom(request):
        raise httpx.ConnectError("down")

    c.app.state.dify._client._transport = httpx.MockTransport(boom)
    r = c.post("/api/agent/stop", json={"task_id": TASK})
    assert r.status_code == 502 and r.json()["detail"].startswith("Dify：")


def test_dify_500_maps_to_502(api):
    c, _ = api
    c.app.state.dify._client._transport = httpx.MockTransport(lambda r: httpx.Response(500, json={"message": "x"}))
    assert c.get("/api/agent/conversations").status_code == 502


def test_chat_validates_query(api):
    c, _ = api
    assert c.post("/api/agent/chat", json={"query": "", "conversation_id": None}).status_code == 422
    assert c.post("/api/agent/chat", json={"query": "a" * 2001, "conversation_id": None}).status_code == 422


def test_stop_rejects_traversal_task_id(api):
    c, fake = api
    r = c.post("/api/agent/stop", json={"task_id": "x/../../conversations/abc/name#"})
    assert r.status_code == 404
    assert not any(x.url.path.endswith("/stop") for x in fake.calls)


def test_ids_with_trailing_newline_are_4xx_not_500(api):
    c, fake = api
    r = c.post("/api/agent/stop", json={"task_id": TASK + "\n"})
    assert r.status_code == 404
    assert c.get(f"/api/agent/conversations/{CID}%0A/messages").status_code == 404
    assert c.post(f"/api/agent/messages/{MID}%0A/feedback", json={"rating": "like"}).status_code == 404
    assert c.get(f"/api/agent/conversations?last_id={CID}%0A").status_code == 404
    assert not fake.calls


OTHER_CID = "22222222-2222-2222-2222-222222222222"


def _save(c, cid, mid):
    save_trace(c.app.state.agent_engine, {"message_id": mid, "conversation_id": cid, "query": "q",
                                          "status": "succeeded", "created_at": "2026-01-01"})


def test_delete_conversation_forwards_and_drops_its_local_traces(api):
    c, fake = api
    _save(c, CID, "m1")
    _save(c, OTHER_CID, "m2")
    r = c.delete(f"/api/agent/conversations/{CID}")
    assert r.status_code == 200 and r.json()["data"] == {"ok": True}
    assert fake.calls[-1].method == "DELETE" and fake.calls[-1].url.path == f"/v1/conversations/{CID}"
    assert set(load_traces(c.app.state.agent_engine, ["m1", "m2"])) == {"m2"}


def test_delete_conversation_already_gone_counts_as_deleted(api):
    c, fake = api
    fake.delete_status = 404
    _save(c, CID, "m1")
    assert c.delete(f"/api/agent/conversations/{CID}").status_code == 200
    assert load_traces(c.app.state.agent_engine, ["m1"]) == {}


def test_delete_conversation_dify_failure_keeps_local_traces(api):
    c, fake = api
    fake.delete_status = 500
    _save(c, CID, "m1")
    r = c.delete(f"/api/agent/conversations/{CID}")
    assert r.status_code == 502 and r.json()["detail"].startswith("Dify：")
    assert set(load_traces(c.app.state.agent_engine, ["m1"])) == {"m1"}


def test_delete_conversation_rejects_non_uuid_ids(api):
    c, fake = api
    assert c.delete("/api/agent/conversations/not-a-uuid").status_code == 404
    assert c.delete(f"/api/agent/conversations/{CID}%0A").status_code == 404
    assert not fake.calls
