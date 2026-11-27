from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Request

from app.core.envelope import envelope
from app.providers.warning import warning_as_of, warning_records

router = APIRouter(prefix="/api/warning", tags=["warning"])


@router.get("")
def warning(request: Request, range: Literal["26", "52", "all"] = "all"):
    engine = request.app.state.engine
    source = request.app.state.results
    as_of = warning_as_of(engine, source) or date.today()
    start = None if range == "all" else as_of - timedelta(weeks=int(range) - 1, days=as_of.weekday())
    rows = warning_records(engine, start, as_of, source)
    return envelope(rows, source="real", as_of=as_of,
                    note="按预警表日期独立筛选，展示所选批次的后续预测。")
