from datetime import date
from typing import Any, Literal

Source = Literal["real", "mock", "mixed"]


def envelope(data: Any, *, source: Source, as_of: date, note: str | None = None) -> dict:
    meta = {"source": source, "as_of": as_of.isoformat(), "note": note}
    from app.embedded.store import CURRENT
    snapshot = CURRENT.get()
    if snapshot is not None:
        meta['snapshot'] = snapshot.meta()
    return {"data": data, "meta": meta}
