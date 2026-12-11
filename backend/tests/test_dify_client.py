import json

import httpx
import pytest

from app.dify.client import DifyClient, DifyError
from tests.dify_fixtures import BASE_URL, FakeDify

pytestmark = pytest.mark.anyio


async def test_requests_carry_key_and_user():
    fake = FakeDify()
    c = DifyClient(BASE_URL, "test-key", "u1", fake.transport)
    await c.conversations(limit=5)
    r = fake.calls[-1]
    assert r.headers["authorization"] == "Bearer test-key" and r.url.params["user"] == "u1" and r.url.params["limit"] == "5"


async def test_stream_chat_parses_data_lines_and_skips_ping():
    fake = FakeDify()
    c = DifyClient(BASE_URL, "k", "u", fake.transport)
    evs = [e async for e in c.stream_chat("问", None)]
    assert evs[0]["event"] == "workflow_started" and evs[-1]["event"] == "workflow_finished"
    assert all(e["event"] != "ping" for e in evs)
    body = json.loads(fake.calls[-1].content)
    assert body == {"inputs": {}, "query": "问", "response_mode": "streaming", "user": "u", "conversation_id": ""}


async def test_stream_chat_skips_ping_and_non_data_lines():
    raw = b'event: ping\n\ndata: {"event": "ping"}\n\n: comment\ndata: {"event": "x"}\n\n'
    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(lambda r: httpx.Response(200, content=raw)))
    assert [e async for e in c.stream_chat("q", "cid")] == [{"event": "x"}]


async def test_stream_chat_sends_existing_conversation_id():
    fake = FakeDify()
    c = DifyClient(BASE_URL, "k", "u", fake.transport)
    [e async for e in c.stream_chat("问", "cid-1")]
    assert json.loads(fake.calls[-1].content)["conversation_id"] == "cid-1"


async def test_stream_chat_http_error_becomes_dify_error():
    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(lambda r: httpx.Response(400, json={"message": "bad"})))
    with pytest.raises(DifyError) as e:
        [x async for x in c.stream_chat("q", None)]
    assert e.value.status == 400 and e.value.message == "bad"


async def test_mid_stream_error_becomes_502():
    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"event": "a"}\n\n'
            raise httpx.ReadError("cut")

    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(lambda r: httpx.Response(200, stream=Broken())))
    got = []
    with pytest.raises(DifyError) as e:
        async for ev in c.stream_chat("q", None):
            got.append(ev)
    assert got == [{"event": "a"}] and e.value.status == 502 and "无法连接 Dify" in e.value.message


async def test_http_error_becomes_dify_error():
    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(lambda r: httpx.Response(404, json={"message": "Conversation Not Exists."})))
    with pytest.raises(DifyError) as e:
        await c.messages("nope")
    assert e.value.status == 404 and e.value.message == "Conversation Not Exists."


async def test_non_json_error_uses_text_prefix():
    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(lambda r: httpx.Response(500, text="x" * 500)))
    with pytest.raises(DifyError) as e:
        await c.parameters()
    assert e.value.status == 500 and e.value.message == "x" * 200


async def test_connect_error_becomes_502():
    def boom(r):
        raise httpx.ConnectError("x")

    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(boom))
    with pytest.raises(DifyError) as e:
        await c.parameters()
    assert e.value.status == 502 and "无法连接 Dify" in e.value.message


async def test_stop_and_feedback_bodies():
    fake = FakeDify()
    c = DifyClient(BASE_URL, "k", "u", fake.transport)
    await c.stop("t1")
    await c.feedback("m1", "dislike", "表格缺列")
    assert fake.calls[-2].url.path == "/v1/chat-messages/t1/stop" and json.loads(fake.calls[-2].content) == {"user": "u"}
    assert json.loads(fake.calls[-1].content) == {"rating": "dislike", "user": "u", "content": "表格缺列"}


async def test_delete_conversation_sends_user_and_accepts_empty_204():
    fake = FakeDify()
    c = DifyClient(BASE_URL, "k", "u", fake.transport)
    await c.delete_conversation("c1")
    req = fake.calls[-1]
    assert req.method == "DELETE" and req.url.path == "/v1/conversations/c1"
    assert json.loads(req.content) == {"user": "u"} and req.headers["authorization"] == "Bearer k"


async def test_configured_and_origin():
    assert DifyClient(BASE_URL, "k", "u").configured
    assert not DifyClient("", "k", "u").configured
    assert not DifyClient(BASE_URL, "", "u").configured
    assert DifyClient(BASE_URL + "/", "k", "u").origin == "http://dify.example"


async def test_messages_pages_in_order_then_repeat_last():
    fake = FakeDify()
    p1, p2 = {"data": [1], "has_more": True}, {"data": [2], "has_more": False}
    fake.messages_pages = [p1, p2]
    c = DifyClient(BASE_URL, "k", "u", fake.transport)
    got = [await c.messages("c"), await c.messages("c", first_id="a"), await c.messages("c")]
    assert got == [p1, p2, p2]
    assert fake.calls[-2].url.params["first_id"] == "a" and fake.calls[-1].url.params["conversation_id"] == "c"


async def test_fake_defaults():
    fake = FakeDify()
    c = DifyClient(BASE_URL, "k", "u", fake.transport)
    p = await c.parameters()
    assert p["opening_statement"] and len(p["suggested_questions"]) == 3
    conv = (await c.conversations())["data"]
    assert len(conv) == 1 and conv[0]["name"] == "广东湖北26年声量对比" and isinstance(conv[0]["updated_at"], int)


async def test_open_file_streams_without_authorization():
    fake = FakeDify()
    c = DifyClient(BASE_URL, "secret", "u", fake.transport)
    url = "http://dify.example/files/tools/abc.png?timestamp=1&nonce=0&sign=x"
    r = await c.open_file(url)
    try:
        assert r.headers["content-type"] == "image/png" and await r.aread() == b"PNGDATA"
    finally:
        await r.aclose()
    assert "authorization" not in fake.calls[-1].headers


async def test_open_file_error_status_by_sign():
    fake = FakeDify()
    fake.file_status["x"] = 403
    c = DifyClient(BASE_URL, "k", "u", fake.transport)
    with pytest.raises(DifyError) as e:
        await c.open_file("http://dify.example/files/tools/abc.png?timestamp=1&nonce=0&sign=x")
    assert e.value.status == 403
    r = await c.open_file("http://dify.example/files/tools/abc.png?timestamp=1&nonce=0&sign=fresh")
    await r.aclose()
    await c.aclose()


async def test_timeouts_short_for_requests_long_for_stream_and_files():
    seen = {}

    def handler(r):
        seen[r.url.path] = r.extensions["timeout"]
        if r.url.path == "/v1/chat-messages":
            return httpx.Response(200, content=b'data: {"event": "x"}\n\n')
        return httpx.Response(200, json={})

    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(handler))
    await c.parameters()
    await c.stop("t1")
    [e async for e in c.stream_chat("q", None)]
    r = await c.open_file("http://dify.example/files/tools/abc.png?sign=x")
    await r.aclose()
    await c.aclose()
    short = {"connect": 15.0, "read": 15.0, "write": 15.0, "pool": 15.0}
    assert seen["/v1/parameters"] == short and seen["/v1/chat-messages/t1/stop"] == short
    assert seen["/v1/chat-messages"] == {**short, "read": 300.0}
    assert seen["/files/tools/abc.png"] == {**short, "read": 60.0}
