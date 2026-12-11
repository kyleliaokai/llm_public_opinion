"""把 Dify 原始流式事件整理成前端事件，并生成待持久化的执行轨迹。"""
from datetime import datetime, timezone

from app.dify.sanitize import clean_outputs, extract_file_links, map_files, redact_text, rewrite_file_links

_META_KEYS = ("conversation_id", "message_id", "task_id", "workflow_run_id")
_NODE_STATUSES = ("running", "succeeded", "failed", "stopped")


def _node_status(raw: str) -> str:
    # Dify 还会给出 exception 等状态；规格之外的一律按失败处理
    return raw if raw in _NODE_STATUSES else "failed"


def _workflow_status(raw: str) -> str:
    if raw in ("succeeded", "partial-succeeded"):
        return "succeeded"
    return "stopped" if raw == "stopped" else "failed"


def _clean_error(error) -> str | None:
    return redact_text(str(error)) if error else None


class RunState:
    def __init__(self, origin: str, query: str):
        self.origin = origin
        self.query = query
        self.meta: dict = {}
        self.nodes: list[dict] = []
        self.answer = ""
        self.files: list[dict] = []
        self.status = "running"
        self.error: str | None = None
        self.total_tokens = 0
        self.elapsed_s: float | None = None
        self.signed_urls: dict[str, tuple[str, str]] = {}
        self.done = False
        self._created_at = datetime.now(timezone.utc).isoformat()

    def _ids(self) -> tuple[str, str]:
        return self.meta.get("conversation_id") or "", self.meta.get("message_id") or ""

    def _node_event(self, node: dict) -> tuple[str, dict]:
        return "node", dict(node)

    def _remember_links(self, text: str) -> None:
        for fid, url in extract_file_links(text, self.origin).items():
            self.signed_urls.setdefault(fid, (url, ""))

    def _end(self, answer_files: list[dict]) -> tuple[str, dict]:
        cid, mid = self._ids()
        return "end", {
            "status": self.status,
            "conversation_id": self.meta.get("conversation_id"),
            "message_id": self.meta.get("message_id"),
            "answer": rewrite_file_links(self.answer, self.origin, cid, mid),
            "files": answer_files,
            "total_tokens": self.total_tokens,
            "elapsed_s": self.elapsed_s,
            "error": self.error,
        }

    def _close_running(self, status: str) -> list[tuple[str, dict]]:
        out = []
        for node in self.nodes:
            if node["status"] == "running":
                node["status"] = status
                out.append(self._node_event(node))
        return out

    def feed(self, raw: dict) -> list[tuple[str, dict]]:
        if self.done:
            return []
        out: list[tuple[str, dict]] = []
        if not self.meta and raw.get("message_id"):
            self.meta = {k: raw.get(k) for k in _META_KEYS}
            out.append(("meta", dict(self.meta)))
        kind = raw.get("event")
        data = raw.get("data") or {}
        cid, mid = self._ids()

        if kind == "node_started":
            node = {
                "id": data.get("id"), "node_id": data.get("node_id"), "title": data.get("title"),
                "node_type": data.get("node_type"), "index": data.get("index"), "status": "running",
                "elapsed_s": None, "progress": None, "tokens": None, "outputs": {}, "error": None,
            }
            self.nodes.append(node)
            out.append(self._node_event(node))
        elif kind == "node_finished":
            node = next((n for n in self.nodes if n["id"] == data.get("id")), None)
            if node is not None:
                raw_out = data.get("outputs") or {}
                usage = raw_out.get("usage")
                progress = raw_out.get("progress")
                node.update(
                    status=_node_status(data.get("status") or "succeeded"),
                    elapsed_s=data.get("elapsed_time"),
                    progress=progress if isinstance(progress, str) else None,
                    tokens=usage.get("total_tokens") if isinstance(usage, dict) else None,
                    outputs=clean_outputs(raw_out, self.origin, cid, mid),
                    error=_clean_error(data.get("error")),
                )
                out.append(self._node_event(node))
        elif kind in ("message", "message_replace"):
            text = raw.get("answer") or ""
            self._remember_links(text)
            rewritten = rewrite_file_links(text, self.origin, cid, mid)
            if kind == "message":
                self.answer += text
                out.append(("answer", {"text": rewritten}))
            else:
                self.answer = text
                out.append(("answer_replace", {"text": rewritten}))
        elif kind == "message_end":
            self.files = raw.get("files") or []
            usage = (raw.get("metadata") or {}).get("usage") or {}
            self.total_tokens = usage.get("total_tokens") or self.total_tokens
            for f in self.files:
                fid = f.get("related_id") or f.get("upload_file_id") or f.get("id")
                if fid and f.get("url"):
                    self.signed_urls[fid] = (f["url"], f.get("filename") or "")
        elif kind == "workflow_finished":
            self.status = _workflow_status(data.get("status") or "succeeded")
            self.error = _clean_error(data.get("error"))
            self.elapsed_s = data.get("elapsed_time")
            self.total_tokens = data.get("total_tokens") or self.total_tokens
            if self.status != "succeeded":
                out += self._close_running(self.status)
            out.append(self._end(map_files(self.files, cid, mid)))
            self.done = True
        elif kind == "error":
            out += self.fail(_clean_error(raw.get("message")) or "Dify 返回错误")
        return out

    def fail(self, message: str) -> list[tuple[str, dict]]:
        if self.done:
            return []
        self.status = "failed"
        self.error = message
        out = self._close_running("failed")
        out.append(("error", {"message": message}))
        cid, mid = self._ids()
        out.append(self._end(map_files(self.files, cid, mid)))
        self.done = True
        return out

    def trace_record(self) -> dict:
        return {
            "message_id": self.meta.get("message_id"),
            "conversation_id": self.meta.get("conversation_id"),
            "workflow_run_id": self.meta.get("workflow_run_id"),
            "query": self.query,
            "status": self.status,
            "elapsed_s": self.elapsed_s,
            "total_tokens": self.total_tokens,
            "nodes": [dict(n) for n in self.nodes],
            "created_at": self._created_at,
        }
