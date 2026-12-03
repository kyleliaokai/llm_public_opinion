from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.envelope import envelope
from app.core.filters import FilterContext, parse_filters
from app.dicts.volume_keywords import KEYWORD_CATEGORY
from app.providers.volume_warning import volume_warning
from app.providers.warning import warning_as_of, warning_records

router = APIRouter(prefix="/api/warning", tags=["warning"])


@router.get("/volume")
def keyword_volume(request: Request, ctx: FilterContext = Depends(parse_filters),
                   days: int = Query(90, ge=30, le=180), keyword: str | None = Query(None)):
    if keyword and keyword.strip() and keyword.strip() not in KEYWORD_CATEGORY:
        raise HTTPException(status_code=422, detail="请选择中文病原或症状词典中的keyword")
    data = volume_warning(request.app.state.engine, request.app.state.results, ctx.filters, days,
                          explicit_range="start" in request.query_params or "end" in request.query_params,
                          keyword=keyword, cache=request.app.state.volume_warning_cache)
    return envelope(data, source="real", as_of=date.fromisoformat(data["data_as_of"]) if data["data_as_of"] else ctx.as_of,
                    note="固定中文keyword；逐日预测，滚动7日声量与此前7日比较。超阈值且上升为预警，超阈值未上升为关注，其余正常。")


@router.get("")
def warning(request: Request, range: Literal["26", "52", "all"] = "all"):
    engine = request.app.state.engine
    source = request.app.state.results
    as_of = warning_as_of(engine, source) or date.today()
    start = None if range == "all" else as_of - timedelta(weeks=int(range) - 1, days=as_of.weekday())
    rows = warning_records(engine, start, as_of, source)
    return envelope(rows, source="real", as_of=as_of,
                    note="按预警表日期独立筛选，展示所选批次的后续预测。")
