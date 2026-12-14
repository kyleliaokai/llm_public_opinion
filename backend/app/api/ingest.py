from app.api.deps import get_results
import asyncio
import json
from datetime import date

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse

from app.core.envelope import envelope
from app.providers.ingest import query_dictionaries, query_ingest
from app.providers.ingest_coverage import query_coverage
from app.providers.ingest_countries import country_volume
from app.store.results import query_result_versions
from app.sync.source import MySQLSource

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.get("/country-volume")
def countries(request: Request):
    data = country_volume(request.app.state.engine, get_results(request), None, None)
    return envelope(data, source="real", as_of=data["end"])


@router.get("/coverage")
def coverage(request: Request, start: date | None = None, end: date | None = None):
    data = query_coverage(get_results(request), start, end)
    return envelope(data, source="real", as_of=date.today())


@router.get("/publications")
async def publications(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    data = await request.app.state.publications.snapshot()
    return envelope(data, source="real", as_of=date.today())


@router.get("/events")
async def events(request: Request):
    async def stream():
        previous = None
        idle = 0
        yield "retry: 3000\n\n"
        while not await request.is_disconnected():
            data = json.dumps(await request.app.state.publications.snapshot(), ensure_ascii=False, sort_keys=True)
            if data != previous:
                yield f"event: publications\ndata: {data}\n\n"
                previous = data
                idle = 0
            elif idle >= 15:
                yield ": heartbeat\n\n"
                idle = 0
            await asyncio.sleep(1)
            idle += 1

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@router.get("/versions")
def versions(request: Request):
    identity = MySQLSource(request.app.state.settings).ingest_identity()
    data = query_result_versions(request.app.state.engine, identity)
    return envelope(data, source="real", as_of=date.today())


@router.get("/status")
def status(request: Request, log_limit: int = Query(20, ge=1, le=50)):
    data = query_ingest(request.app.state.engine, request.app.state.settings, log_limit, get_results(request))
    return envelope(data, source="real", as_of=date.today())


@router.get("/dictionaries")
def dictionaries(request: Request, limit: int = Query(100, ge=1, le=500)):
    data = query_dictionaries(request.app.state.engine, request.app.state.settings, limit)
    return envelope(data, source="real", as_of=date.today())
