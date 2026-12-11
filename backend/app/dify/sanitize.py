"""Dify 文件链接改写与节点输出清洗。"""
import json
import re
from typing import Any

REDACTED = "***"
MAX_FIELD_CHARS = 4000
TRUNCATED_SUFFIX = "…（已截断）"

_SENSITIVE_WORDS = {"key", "apikey", "secret", "password", "passwd", "authorization", "auth", "token"}
_HEADER_LINE = re.compile(r"(?i)((?:x-api-key|api-key|authorization)\s*:[ \t]*)[^\r\n\"]+")
_BEARER = re.compile(r"Bearer\s+\S+")
_APP_KEY = re.compile(r"app-[A-Za-z0-9]{16,}")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def dify_origin(base_url: str) -> str:
    m = re.match(r"^(https?://[^/]+)", base_url.strip())
    return m.group(1) if m else base_url.rstrip("/")


def file_proxy_url(cid: str, mid: str, file_id: str) -> str:
    return f"/api/agent/files/{cid}/{mid}/{file_id}"


def _link_pattern(origin: str) -> re.Pattern[str]:
    return re.compile(
        re.escape(origin) + r"/files/tools/([0-9a-f-]{36})\.[A-Za-z0-9]+(?:\?[A-Za-z0-9=&%._~+/-]*)?"
    )


def extract_file_links(text: str, origin: str) -> dict[str, str]:
    return {m.group(1): m.group(0) for m in _link_pattern(origin).finditer(text)}


def rewrite_file_links(text: str, origin: str, cid: str, mid: str) -> str:
    return _link_pattern(origin).sub(lambda m: file_proxy_url(cid, mid, m.group(1)), text)


def _is_sensitive_key(key: str) -> bool:
    words = [w.lower() for w in re.split(r"[^A-Za-z0-9]+", _CAMEL.sub("_", key)) if w]
    for w in words:
        if w == "tokens":
            continue
        if "apikey" in w or w in _SENSITIVE_WORDS or (w.endswith("s") and w[:-1] in _SENSITIVE_WORDS):
            return True
    return False


def _redact_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: (REDACTED if isinstance(k, str) and _is_sensitive_key(k) else _redact_keys(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact_keys(v) for v in value]
    if isinstance(value, str):
        return _redact_text(value)
    return value


def _redact_text(text: str) -> str:
    text = _HEADER_LINE.sub(lambda m: m.group(1) + REDACTED, text)
    text = _BEARER.sub("Bearer " + REDACTED, text)
    return _APP_KEY.sub("app-" + REDACTED, text)


def clean_outputs(outputs: dict | None, origin: str, cid: str, mid: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in (outputs or {}).items():
        if key == "usage" or value is None or value in ("", [], {}):
            continue
        if _is_sensitive_key(str(key)):
            result[key] = REDACTED
            continue
        value = _redact_keys(value)
        text = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
        text = rewrite_file_links(text, origin, cid, mid)
        if len(text) > MAX_FIELD_CHARS:
            text = text[:MAX_FIELD_CHARS] + TRUNCATED_SUFFIX
        result[key] = text
    return result


def map_files(files: list[dict] | None, cid: str, mid: str) -> list[dict]:
    mapped = []
    for f in files or []:
        fid = f.get("related_id") or f.get("upload_file_id") or f.get("id")
        if not fid:
            continue
        mapped.append({
            "id": fid,
            "filename": f.get("filename"),
            "type": f.get("type"),
            "mime_type": f.get("mime_type"),
            "size": f.get("size"),
            "url": file_proxy_url(cid, mid, fid),
        })
    return mapped
