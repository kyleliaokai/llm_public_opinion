import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.deps import get_results
from app.core.envelope import envelope
from app.core.filters import FilterContext, parse_filters
from app.embedded.store import CURRENT
from app.providers.symptoms import query_symptoms
from app.providers.veracity import query_veracity, query_veracity_samples
from app.sync.mysql_veracity import InvalidVolumeCounts, MySQLVeracitySource
from app.sync.source import MySQLSource

router = APIRouter(prefix="/api/veracity", tags=["veracity"])
log = logging.getLogger(__name__)


@router.get("/summary")
def summary(request: Request, ctx: FilterContext = Depends(parse_filters)):
    try:
        if CURRENT.get() is not None:
            from app.embedded.providers import veracity_summary
            data = veracity_summary(request.app.state.engine, ctx.filters)
        else:
            data = query_veracity(request.app.state.engine, ctx.filters, MySQLVeracitySource(request.app.state.settings),
                                  request.app.state.veracity_cache, offline=request.app.state.settings.offline)
    except InvalidVolumeCounts as exc:
        raise HTTPException(503, detail=str(exc)) from None
    notes = [ctx.note, data.get("reason")]
    if not data.get("reason"):
        notes.append("统计来自最近一次完整同步的数据副本" if CURRENT.get() is not None else
                     "离线模式，展示本地缓存" if request.app.state.settings.offline
                     else "统计来自 MySQL 已发布日声量")
    if not data["complete"]:
        notes.append(f"所选范围已发布 {data['completed_days']}/{data['expected_days']} 天")
    return envelope(data, source="real", as_of=ctx.as_of, note="；".join(note for note in notes if note))


@router.get("/symptoms")
def symptoms(request: Request, ctx: FilterContext = Depends(parse_filters)):
    data = query_symptoms(request.app.state.engine, ctx.filters, MySQLSource(request.app.state.settings),
                          get_results(request), request.app.state.symptoms_cache)
    return envelope(data, source="real", as_of=ctx.as_of, note=ctx.note)


@router.get("/samples")
def samples(request: Request, ctx: FilterContext = Depends(parse_filters),
            label: Literal["all", "true", "false", "uncertain"] = "all",
            size: int = Query(20, ge=1, le=100), cursor: str | None = Query(None, max_length=16384)):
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
    notes = [ctx.note]
    if data.get('mix_pending'):
        notes.append('部分判定类型仍在继续查找，可翻页查看。')
    elif data["scan_limited"]:
        notes.append("本次筛选达到候选读取上限，可继续下一页；本页为空不代表整个范围无数据。")
    result = envelope(data, source="real", as_of=ctx.as_of, note="；".join(note for note in notes if note))
    result['meta'].pop('snapshot', None)
    return result
