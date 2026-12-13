"""脱敏 Dify 录制数据：python scripts/sanitize_dify_sse.py IN OUT

`data:` 行（或整份 .json 文件）解析成 JSON 后递归清洗，其他行原样输出。
"""
import json
import re
import sys
from pathlib import Path

DROP_KEYS = {"inputs", "process_data", "execution_metadata", "inputs_truncated", "process_data_truncated"}

_FILE_HOST = re.compile(r"https?://[^/\s\"'\\)]+(?=/files/tools/)")
_ANY_HOST = re.compile(r"https?://[^/\s\"'\\)]+")
_SUBS = [
    (re.compile(r"timestamp=\d+"), "timestamp=1"),
    (re.compile(r"nonce=[0-9a-f]+"), "nonce=0"),
    (re.compile(r"sign=[^&)\"\s\\]+"), "sign=x"),
    (re.compile(r"X-API-Key: \S+"), "X-API-Key: ***"),
    (re.compile(r"app-[A-Za-z0-9]{16,}"), "app-***"),
]


def _clean_str(s: str) -> str:
    s = _FILE_HOST.sub("http://dify.example", s)
    s = _ANY_HOST.sub(lambda m: m.group(0) if m.group(0) == "http://dify.example" else "http://svc.example", s)
    for pat, rep in _SUBS:
        s = pat.sub(rep, s)
    return s


def clean(obj):
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items() if k not in DROP_KEYS}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    if isinstance(obj, str):
        return _clean_str(obj)
    return obj


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def main(src: str, dst: str) -> None:
    text = Path(src).read_text(encoding="utf-8")
    if src.endswith(".json"):
        out = _dump(clean(json.loads(text))) + "\n"
    else:
        lines = []
        for line in text.splitlines():
            if line.startswith("data:"):
                lines.append("data: " + _dump(clean(json.loads(line[5:].strip()))))
            else:
                lines.append(line)
        out = "\n".join(lines) + "\n"
    Path(dst).write_text(out, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
