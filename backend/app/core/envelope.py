from datetime import date
from typing import Any, Literal

Source = Literal["real", "mock", "mixed"]


def envelope(data: Any, *, source: Source, as_of: date, note: str | None = None) -> dict:
    return {"data": data, "meta": {"source": source, "as_of": as_of.isoformat(), "note": note}}
