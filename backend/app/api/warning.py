from app.api.deps import get_results
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.core.envelope import envelope
from app.core.filters import FilterContext, parse_filters
from app.dicts.volume_keywords import KEYWORD_CATEGORY
from app.providers.published_volume_warning import published_volume_warning

router = APIRouter(prefix="/api/warning", tags=["warning"])


@router.get("/volume/keyword-coverage")
def keyword_volume_coverage(request: Request, ctx: FilterContext = Depends(parse_filters)):
    data = get_results(request).volume_warning_keyword_coverage(ctx.filters.country, ctx.filters.province)
    return envelope(data, source="real", as_of=ctx.as_of)


@router.get("/volume")
def keyword_volume(request: Request, ctx: FilterContext = Depends(parse_filters),
                   days: int = Query(90, ge=30, le=180), keyword: str | None = Query(None),
                   history_mode: Literal['full', 'observed', 'none'] = Query('full')):
    if keyword and keyword.strip() and keyword.strip() not in KEYWORD_CATEGORY:
        raise HTTPException(status_code=422, detail="请选择中文病原或症状词典中的keyword")
    data = published_volume_warning(request.app.state.engine, request.app.state.settings,
                          get_results(request), ctx.filters, request.app.state.volume_warning_cache, days,
                          explicit_range="start" in request.query_params or "end" in request.query_params,
                          keyword=keyword, history_mode=history_mode)
    # Published payloads already contain JSON-native values; avoid walking large histories twice.
    return JSONResponse(envelope(data, source="real", as_of=date.fromisoformat(data["data_as_of"]) if data["data_as_of"] else ctx.as_of,
                    note=data.get("reason") or "读取后台已发布的声量预测；滚动7日声量按MEM阈值划分5级：1级正常，2级及以上预警。"))


@router.get("")
def warning():
    raise HTTPException(status_code=410, detail="周级流感预警已停用，请使用声量预测接口 /api/warning/volume")
