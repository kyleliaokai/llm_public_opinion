import json
from pathlib import Path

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
