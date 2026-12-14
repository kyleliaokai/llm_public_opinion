from app.api.deps import get_results
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.envelope import envelope
from app.core.filters import FilterContext, parse_filters
from app.providers.opinions import query_opinions, query_result_opinions

router = APIRouter(prefix="/api", tags=["opinions"])


@router.get("/opinions")
def opinions(request: Request, ctx: FilterContext = Depends(parse_filters),
             scope: Literal["all", "domestic", "overseas"] = "all", q: str | None = None,
             page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
             cursor: str | None = Query(None, max_length=8192)):
    if get_results(request) is not None:
        if page != 1:
            raise HTTPException(422, detail="请使用 next_cursor 翻页")
        try:
            data = query_result_opinions(request.app.state.engine, get_results(request), ctx.filters,
                                         scope, q, size, cursor)
        except ValueError as exc:
            raise HTTPException(422, detail=str(exc)) from None
    else:
        data = query_opinions(request.app.state.engine, ctx.filters, scope, q, page, size)
    result = envelope(data, source="real", as_of=ctx.as_of, note=ctx.note)
    if request.app.state.settings.query_engine != 'embedded':
        result['meta'].pop('snapshot', None)
    return result
