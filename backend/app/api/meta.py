from app.api.deps import get_results, get_volume
from datetime import date

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select

from app.api.deps import get_as_of
from app.core.envelope import envelope
from app.core.filters import FilterContext, Filters, parse_filters
from app.dicts.repo import list_countries, list_pathogens, list_provinces
from app.dicts.volume_keywords import KEYWORD_DICTIONARY
from app.store.db import meta_get
from app.store.schema import daily_count, opinion, veracity_daily

router = APIRouter(prefix="/api/meta", tags=["meta"])


def _range_only(ctx: FilterContext) -> Filters:
    return Filters((), None, None, ctx.filters.start, ctx.filters.end)


@router.get("/as-of")
def as_of(request: Request):
    engine = request.app.state.engine
    source = get_results(request)
    if source is not None:
        tables = source.table_status()
        rows = tables["daily_count"]["rows"]
        starts = [tables[key]["first"] for key in ("domestic", "overseas", "daily_count") if tables[key]["first"]]
    else:
        rows = meta_get(engine, "daily_count_rows")
        with engine.connect() as conn:
            starts = [conn.execute(select(func.min(column))).scalar()
                      for column in (daily_count.c.stat_date, opinion.c.pub_date, veracity_daily.c.stat_date)]
        starts = [value for value in starts if value]
    cutoff = get_as_of(engine, request.app.state.settings, source)
    data = {
        "coverage_start": min(starts) if starts else None,
        "as_of": cutoff.isoformat(),
        "last_sync_at": meta_get(engine, "last_sync_at"),
        "last_sync_status": meta_get(engine, "last_sync_status"),
        "daily_count_rows": int(rows) if rows else 0,
    }
    return envelope(data, source="real", as_of=cutoff)


@router.get("/dictionaries")
def dictionaries(request: Request):
    engine = request.app.state.engine
    fields = {
        "pathogens": (list_pathogens(engine), ("code", "name_zh", "name_en", "category", "color", "sort")),
        "countries": (list_countries(engine), ("iso3", "name_zh", "name_en", "continent", "lon", "lat")),
        "provinces": (list_provinces(engine), ("code", "name_zh", "short_name")),
    }
    data = {key: [{**{field: row[field] for field in columns}, "volume": 0} for row in rows]
            for key, (rows, columns) in fields.items()}
    data["keyword_dictionary"] = list(KEYWORD_DICTIONARY)
    return envelope(data, source="real", as_of=date.today())


@router.get("/pathogens")
def pathogens(request: Request, ctx: FilterContext = Depends(parse_filters)):
    volume = get_volume(request)
    vol = volume.by_pathogen(_range_only(ctx))
    data = [{k: p[k] for k in ("code", "name_zh", "name_en", "category", "color", "sort")} | {"volume": vol.get(p["code"], 0)}
            for p in list_pathogens(request.app.state.engine)]
    return envelope(data, source=volume.source, as_of=ctx.as_of, note=ctx.note)


@router.get("/countries")
def countries(request: Request, ctx: FilterContext = Depends(parse_filters)):
    volume = get_volume(request)
    vol = volume.by_country(_range_only(ctx))
    data = [{k: c[k] for k in ("iso3", "name_zh", "name_en", "continent", "lon", "lat")} | {"volume": vol.get(c["iso3"], 0)}
            for c in list_countries(request.app.state.engine)]
    return envelope(data, source=volume.source, as_of=ctx.as_of, note=ctx.note)


@router.get("/provinces")
def provinces(request: Request, ctx: FilterContext = Depends(parse_filters)):
    volume = get_volume(request)
    vol = volume.by_province(_range_only(ctx))
    data = [{k: p[k] for k in ("code", "name_zh", "short_name")} | {"volume": vol.get(p["code"], 0)}
            for p in list_provinces(request.app.state.engine)]
    return envelope(data, source=volume.source, as_of=ctx.as_of, note=ctx.note)
