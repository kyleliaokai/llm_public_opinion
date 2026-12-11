import json
from pathlib import Path

import httpx

FIXTURES = Path(__file__).parent / "fixtures" / "dify"
ORIGIN = "http://dify.example"
BASE_URL = f"{ORIGIN}/v1"


def sse_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def load_events(name: str) -> list[dict]:
    events = []
    for line in sse_bytes(name).decode("utf-8").splitlines():
        if line.startswith("data:"):
            events.append(json.loads(line[5:].strip()))
    return events


_CONTENT_TYPES = {
    "png": "image/png",
    "svg": "image/svg+xml",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class FakeDify:
    """Dify 服务 API 的假实现（httpx.MockTransport），供客户端与接口测试使用。"""

    def __init__(self, chat_fixture: str = "chat_ok.sse"):
        self.chat_fixture = chat_fixture
        self.calls: list[httpx.Request] = []
        # 按签名链接的 sign 参数指定文件状态码，默认 200
        self.file_status: dict[str, int] = {}
        # 删除对话接口返回的状态码；204 为空响应，其余带 Dify 错误体
        self.delete_status = 204
        messages = json.loads((FIXTURES / "messages.json").read_text(encoding="utf-8"))
        self.conversations_page: dict = {
            "limit": 20,
            "has_more": False,
            "data": [
                {
                    "id": messages["data"][0]["conversation_id"],
                    "name": "广东湖北26年声量对比",
                    "inputs": {},
                    "status": "normal",
                    "created_at": 1700000000,
                    "updated_at": 1700000100,
                }
            ],
        }
        self.messages_pages: list[dict] = [messages]
        self._messages_served = 0
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path, method = request.url.path, request.method
        if method == "GET" and path == "/v1/parameters":
            return httpx.Response(
                200,
                json={
                    "opening_statement": "你好，我是舆情分析助手。",
                    "suggested_questions": ["对比广东和湖北的声量", "本周流感舆情概况", "生成一份分析报告"],
                },
            )
        if method == "GET" and path == "/v1/conversations":
            return httpx.Response(200, json=self.conversations_page)
        if method == "DELETE" and path.startswith("/v1/conversations/"):
            if self.delete_status == 204:
                return httpx.Response(204)
            return httpx.Response(self.delete_status, json={"message": "Conversation Not Exists."})
        if method == "GET" and path == "/v1/messages":
            page = self.messages_pages[min(self._messages_served, len(self.messages_pages) - 1)]
            self._messages_served += 1
            return httpx.Response(200, json=page)
        if method == "POST" and path == "/v1/chat-messages":
            return httpx.Response(
                200, content=sse_bytes(self.chat_fixture), headers={"content-type": "text/event-stream"}
            )
        if method == "POST" and path.startswith("/v1/chat-messages/") and path.endswith("/stop"):
            return httpx.Response(200, json={"result": "success"})
        if method == "POST" and path.startswith("/v1/messages/") and path.endswith("/feedbacks"):
            return httpx.Response(200, json={"result": "success"})
        if method == "GET" and path.startswith("/files/tools/"):
            status = self.file_status.get(request.url.params.get("sign", ""), 200)
            if status != 200:
                return httpx.Response(status, json={"message": "file error"})
            ext = path.rsplit(".", 1)[-1]
            headers = {"content-type": _CONTENT_TYPES.get(ext, "application/octet-stream")}
            if ext == "docx":
                headers["content-disposition"] = "attachment; filename=report.docx"
            return httpx.Response(200, content=b"PNGDATA", headers=headers)
        return httpx.Response(404, json={"message": "not found"})


def broken_transport(after_events: int) -> httpx.MockTransport:
    """先输出 chat_ok.sse 的前 N 个 data 事件（不含 ping），再抛 httpx.ReadError 的传输层。"""
    blocks = [b for b in sse_bytes("chat_ok.sse").decode("utf-8").split("\n\n") if b.startswith("data:")]
    head = "".join(b + "\n\n" for b in blocks[:after_events]).encode("utf-8")

    class _Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield head
            raise httpx.ReadError("boom")

    return httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=_Stream())
    )
