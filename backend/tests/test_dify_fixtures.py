import re

from tests.dify_fixtures import FIXTURES, load_events

NAMES = ["chat_ok.sse", "chat_stopped.sse", "messages.json"]


def test_fixtures_contain_no_secrets_or_real_hosts():
    for name in NAMES:
        text = (FIXTURES / name).read_text(encoding="utf-8")
        assert "process_data" not in text
        assert not re.search(r"app-[A-Za-z0-9]{16,}", text)
        assert not re.search(r"(?i)x-api-key:\s*[0-9a-f]{8,}", text)
        assert not re.search(r"\b(\d{1,3}\.){3}\d{1,3}\b", text)
        hosts = set(re.findall(r"https?://([^/\s\"'\\)]+)", text))
        assert hosts <= {"dify.example", "svc.example"}


def test_fixture_shapes():
    ok = load_events("chat_ok.sse")
    assert ok[0]["event"] == "workflow_started"
    assert sum(e["event"] == "node_finished" for e in ok) == 17
    assert any(e["event"] == "message_end" for e in ok)
    stopped = load_events("chat_stopped.sse")
    assert stopped[-1]["event"] == "workflow_finished"
    assert stopped[-1]["data"]["status"] == "stopped"
