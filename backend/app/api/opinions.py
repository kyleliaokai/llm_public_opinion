from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from app.core.envelope import envelope
from app.core.filters import FilterContext, parse_filters
from app.providers.opinions import query_opinions

router = APIRouter(prefix="/api", tags=["opinions"])


@router.get("/opinions")
def opinions(request: Request, ctx: FilterContext = Depends(parse_filters),
             scope: Literal["all", "domestic", "overseas"] = "all", q: str | None = None,
             page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    data = query_opinions(request.app.state.engine, ctx.filters, scope, q, page, size)
    return envelope(data, source="real", as_of=ctx.as_of, note=ctx.note)
