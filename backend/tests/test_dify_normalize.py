import json

from app.dify.normalize import RunState
from tests.dify_fixtures import ORIGIN, load_events


def run(name):
    st = RunState(ORIGIN, "q"); out = []
    for e in load_events(name): out += st.feed(e)
    return st, out


def test_ok_run_event_sequence():
    st, out = run("chat_ok.sse")
    names = [n for n, _ in out]
    assert names[0] == "meta" and names[-1] == "end" and names.count("end") == 1
    assert names.count("node") == 34 and names.count("answer") == 5
    end = out[-1][1]
    assert end["status"] == "succeeded" and end["total_tokens"] == 3461
    assert [f["type"] for f in end["files"]] == ["image", "document"]
    assert all(f["url"].startswith(f"/api/agent/files/{end['conversation_id']}/{end['message_id']}/") for f in end["files"])
    assert "dify.example" not in end["answer"] and "/api/agent/files/" in end["answer"]
    assert st.done and len(st.signed_urls) == 2


def test_ok_run_trace_contents():
    st, _ = run("chat_ok.sse")
    rec = st.trace_record()
    assert len(rec["nodes"]) == 17 and all(n["status"] == "succeeded" for n in rec["nodes"])
    by = {n["title"]: n for n in rec["nodes"]}
    assert by["识别地区、年度/月度与追问"]["tokens"] == 959 and by["识别地区、年度/月度与追问"]["node_type"] == "llm"
    assert by["准备受控查询参数"]["progress"] == "正在查询多个地区的声量并比较数据覆盖情况。"
    dumped = json.dumps(rec, ensure_ascii=False)
    assert "process_data" not in dumped and "dify.example" not in dumped


def test_stopped_run_marks_running_node_stopped():
    st, out = run("chat_stopped.sse")
    assert out[-1] == ("end", out[-1][1]) and out[-1][1]["status"] == "stopped" and out[-1][1]["files"] == []
    assert [n["status"] for n in st.nodes] == ["succeeded", "succeeded", "stopped"]
    assert st.nodes[-1]["title"] == "识别地区、年度/月度与追问"


def test_dify_error_event_and_unknown_events():
    st = RunState(ORIGIN, "q")
    first = load_events("chat_ok.sse")[:4]
    for e in first: st.feed(e)
    assert st.feed({"event": "ping"}) == [] and st.feed({"event": "agent_log", "data": {}}) == []
    out = st.feed({"event": "error", "message": "模型超时", "code": "x", "status": 500, **{k: first[0][k] for k in ("conversation_id", "message_id", "task_id")}})
    assert [n for n, _ in out][-2:] == ["error", "end"] and out[-1][1]["status"] == "failed" and out[-1][1]["error"] == "模型超时"
    assert st.nodes[-1]["status"] == "failed"


def test_message_replace_and_failed_workflow():
    st = RunState(ORIGIN, "q"); evs = load_events("chat_ok.sse")
    st.feed(evs[0])
    assert st.feed({**evs[0], "event": "message_replace", "answer": "新"}) == [("answer_replace", {"text": "新"})]
    out = st.feed({**evs[0], "event": "workflow_finished", "data": {"status": "failed", "error": "节点报错", "elapsed_time": 1.0, "total_tokens": 0}})
    assert out[-1][1]["status"] == "failed" and out[-1][1]["error"] == "节点报错"


def test_fail_before_meta_and_after_done():
    st = RunState(ORIGIN, "q")
    out = st.fail("连接失败")
    assert out[0] == ("error", {"message": "连接失败"})
    assert out[1][0] == "end" and out[1][1]["conversation_id"] is None and out[1][1]["message_id"] is None
    assert st.fail("again") == [] and st.status == "failed"


def _started(evs, run_id):
    data = {"id": run_id, "node_id": run_id, "title": run_id, "node_type": "http-request", "index": 2}
    return {**evs[0], "event": "node_started", "data": data}


def _finished(evs, run_id, **data):
    return {**evs[0], "event": "node_finished", "data": {"id": run_id, "outputs": {}, "elapsed_time": 0.5, **data}}


def _workflow_finished(evs, status, error=None):
    data = {"status": status, "error": error, "elapsed_time": 1.0, "total_tokens": 0}
    return {**evs[0], "event": "workflow_finished", "data": data}


def test_partial_succeeded_workflow_counts_as_succeeded():
    st = RunState(ORIGIN, "q"); evs = load_events("chat_ok.sse")
    st.feed(evs[0])
    out = st.feed(_workflow_finished(evs, "partial-succeeded"))
    assert out[-1][1]["status"] == "succeeded" and st.trace_record()["status"] == "succeeded"


def test_unknown_workflow_status_counts_as_failed():
    st = RunState(ORIGIN, "q"); evs = load_events("chat_ok.sse")
    st.feed(evs[0]); st.feed(_started(evs, "n1"))
    out = st.feed(_workflow_finished(evs, "weird"))
    assert out[-1][1]["status"] == "failed" and st.trace_record()["status"] == "failed"
    assert st.nodes[0]["status"] == "failed"


def test_node_exception_and_unknown_statuses_become_failed_keeping_error():
    st = RunState(ORIGIN, "q"); evs = load_events("chat_ok.sse")
    st.feed(evs[0])
    for i, status in enumerate(["exception", "weird", "stopped", "succeeded", "failed"]):
        st.feed(_started(evs, f"n{i}"))
        st.feed(_finished(evs, f"n{i}", status=status, error=f"错误{i}"))
    assert [n["status"] for n in st.nodes] == ["failed", "failed", "stopped", "succeeded", "failed"]
    assert st.nodes[0]["error"] == "错误0" and st.trace_record()["nodes"][0]["status"] == "failed"


def test_node_workflow_and_dify_errors_are_redacted():
    st = RunState(ORIGIN, "q"); evs = load_events("chat_ok.sse")
    st.feed(evs[0]); st.feed(_started(evs, "n1"))
    out = st.feed(_finished(evs, "n1", status="exception", error="HTTP 401\nX-API-Key: fake-key-for-test\nAuthorization: Bearer abc"))
    assert out[-1][1]["error"] == "HTTP 401\nX-API-Key: ***\nAuthorization: ***"
    assert st.trace_record()["nodes"][0]["error"] == "HTTP 401\nX-API-Key: ***\nAuthorization: ***"
    out = st.feed(_workflow_finished(evs, "failed", error="请求头\nX-API-Key: fake-key-for-test"))
    assert out[-1][1]["error"] == "请求头\nX-API-Key: ***"

    st = RunState(ORIGIN, "q")
    out = st.feed({**evs[0], "event": "error", "message": "上游拒绝 Bearer abc.def"})
    assert ("error", {"message": "上游拒绝 Bearer ***"}) in out and out[-1][1]["error"] == "上游拒绝 Bearer ***"
