import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.envelope import envelope
from app.core.filters import FilterContext, parse_filters
from app.providers.symptoms import query_symptoms
from app.providers.veracity import query_veracity, query_veracity_samples
from app.sync.classification import ClassificationSource
from app.sync.source import MySQLSource

router = APIRouter(prefix="/api/veracity", tags=["veracity"])
log = logging.getLogger(__name__)


@router.get("/summary")
def summary(request: Request, ctx: FilterContext = Depends(parse_filters)):
    data = query_veracity(request.app.state.engine, ctx.filters, ClassificationSource(request.app.state.settings),
                          request.app.state.veracity_cache)
    notes = [ctx.note, "已更新数据"]
    if not data["complete"]:
        notes.append(f"所选范围已更新 {data['completed_days']}/{data['expected_days']} 天")
    return envelope(data, source="real", as_of=ctx.as_of, note="；".join(note for note in notes if note))


@router.get("/symptoms")
def symptoms(request: Request, ctx: FilterContext = Depends(parse_filters)):
    data = query_symptoms(request.app.state.engine, ctx.filters, MySQLSource(request.app.state.settings),
                          request.app.state.results, request.app.state.symptoms_cache)
    return envelope(data, source="real", as_of=ctx.as_of, note=ctx.note)


@router.get("/samples")
def samples(request: Request, ctx: FilterContext = Depends(parse_filters),
            label: Literal["all", "true", "false", "uncertain"] = "all",
            size: int = Query(20, ge=1, le=100), cursor: str | None = Query(None, max_length=2048)):
    settings = request.app.state.settings
    if settings.offline:
        raise HTTPException(503, detail="离线模式下无法读取远程判定样本")
    try:
        data = query_veracity_samples(request.app.state.engine, MySQLSource(settings), ctx.filters,
                                      label, size, cursor)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    except Exception:
        log.exception("veracity sample query failed")
        raise HTTPException(503, detail="远程判定样本暂不可用，请稍后重试") from None
    notes = [ctx.note, "样本来自 MySQL 新闻表。"]
    if data["scan_limited"]:
        notes.append("本次筛选达到候选读取上限，可继续下一页；本页为空不代表整个范围无数据。")
    return envelope(data, source="real", as_of=ctx.as_of, note="；".join(note for note in notes if note))
