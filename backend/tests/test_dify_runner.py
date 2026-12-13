import asyncio

import httpx
import pytest

from app.dify.client import DifyClient
from app.dify.runner import FileUrlCache, run_chat, start_chat
from app.dify.store import first_queries, load_traces, make_agent_engine, save_trace
from tests.dify_fixtures import BASE_URL, FakeDify, broken_transport

pytestmark = pytest.mark.anyio


async def test_run_saves_trace_and_caches_urls(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db")); cache = FileUrlCache(); out = []
    st = await run_chat(DifyClient(BASE_URL, "k", "u", FakeDify().transport), eng, cache, "问", None, lambda n, d: out.append(n))
    rec = load_traces(eng, [st.meta["message_id"]])[st.meta["message_id"]]
    assert rec["status"] == "succeeded" and len(rec["nodes"]) == 17 and rec["query"] == "问"
    assert st.signed_urls and all(cache.get(fid) for fid in st.signed_urls) and out[-1] == "end"


async def test_run_completes_and_saves_when_consumer_gone(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db")); tasks = set()
    q = start_chat(DifyClient(BASE_URL, "k", "u", FakeDify().transport), eng, FileUrlCache(), tasks, "问", None)
    first = await q.get()
    assert first[0] == "meta"
    await asyncio.gather(*tasks)
    assert load_traces(eng, [first[1]["message_id"]])[first[1]["message_id"]]["status"] == "succeeded" and not tasks
    last = None
    while not q.empty():
        last = q.get_nowait()
    assert last is None


async def test_midstream_read_error_emits_error_end_and_saves_failed_trace(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db")); out = []
    st = await run_chat(DifyClient(BASE_URL, "k", "u", broken_transport(after_events=6)), eng, FileUrlCache(), "问", None, lambda n, d: out.append((n, d)))
    assert [n for n, _ in out][-2:] == ["error", "end"] and out[-1][1]["status"] == "failed"
    rec = load_traces(eng, [st.meta["message_id"]])[st.meta["message_id"]]
    assert rec["status"] == "failed" and rec["nodes"][-1]["status"] == "failed"


async def test_error_before_any_event_emits_error_end_without_saving(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db")); out = []
    t = httpx.MockTransport(lambda r: httpx.Response(404, json={"message": "Conversation Not Exists."}))
    await run_chat(DifyClient(BASE_URL, "k", "u", t), eng, FileUrlCache(), "问", "bad", lambda n, d: out.append((n, d)))
    assert out[0] == ("error", {"message": "Dify：Conversation Not Exists."}) and out[1][1]["status"] == "failed"
    assert out[1][1]["message_id"] is None and load_traces(eng, ["x"]) == {}


async def test_stream_ending_without_done_fails(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db")); out = []
    t = httpx.MockTransport(lambda r: httpx.Response(200, content=b""))
    await run_chat(DifyClient(BASE_URL, "k", "u", t), eng, FileUrlCache(), "问", None, lambda n, d: out.append((n, d)))
    assert out[0] == ("error", {"message": "Dify 连接意外结束"})


def test_first_queries_upsert_and_cache_ttl(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db"))
    base = {"conversation_id": "c1", "workflow_run_id": "w", "status": "succeeded", "elapsed_s": 1.0, "total_tokens": 3, "nodes": [{"a": 1}]}
    save_trace(eng, {**base, "message_id": "m2", "query": "后", "created_at": "2026-01-02T00:00:00"})
    save_trace(eng, {**base, "message_id": "m1", "query": "先", "created_at": "2026-01-01T00:00:00"})
    save_trace(eng, {**base, "message_id": "m1", "query": "先", "created_at": "2026-01-01T00:00:00", "status": "failed"})
    assert first_queries(eng, ["c1", "zz"]) == {"c1": "先"}
    assert load_traces(eng, ["m1"])["m1"]["status"] == "failed" and load_traces(eng, ["m1"])["m1"]["nodes"] == [{"a": 1}]
    cache = FileUrlCache()
    cache.put("f", "u", "n", now=100)
    assert cache.get("f", now=339) == ("u", "n") and cache.get("f", now=341) is None
    cache.put("g", "u", now=0); cache.drop("g")
    assert cache.get("g", now=1) is None


async def test_cancelled_run_is_saved_as_failed(tmp_path):
    import anyio

    from tests.dify_fixtures import sse_bytes

    blocks = [b for b in sse_bytes("chat_ok.sse").decode("utf-8").split("\n\n") if b.startswith("data:")]
    head = "".join(b + "\n\n" for b in blocks[:6]).encode("utf-8")

    class _Hang(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield head
            await anyio.Event().wait()

    t = httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=_Hang()))
    eng = make_agent_engine(str(tmp_path / "a.db")); tasks = set()
    q = start_chat(DifyClient(BASE_URL, "k", "u", t), eng, FileUrlCache(), tasks, "问", None)
    first = await q.get()
    assert first[0] == "meta"
    (task,) = tasks
    await asyncio.sleep(0.05)  # 让前几个事件都被消费，流停在阻塞处
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    rec = load_traces(eng, [first[1]["message_id"]])[first[1]["message_id"]]
    assert rec["status"] == "failed" and rec["nodes"][-1]["status"] == "failed"
