from dataclasses import dataclass
from datetime import date, timedelta

from fastapi import HTTPException, Query, Request

DEFAULT_DAYS = 30


@dataclass(frozen=True)
class Filters:
    pathogens: tuple[str, ...]  # empty = all enabled pathogens
    country: str | None  # ISO3
    province: str | None  # 6-digit province code, only meaningful when country == "CHN"
    start: date
    end: date


@dataclass(frozen=True)
class FilterContext:
    filters: Filters
    note: str | None
    as_of: date


def parse_filters(
    request: Request,
    pathogens: str = Query("", description="逗号分隔的病原编码，空=全部"),
    country: str | None = Query(None, description="ISO3"),
    province: str | None = Query(None, description="省级编码，仅 country=CHN 时生效"),
    start: date | None = None,
    end: date | None = None,
) -> FilterContext:
    # imported here to avoid a circular import (deps -> providers -> filters)
    from app.api.deps import get_as_of
    from app.dicts.repo import list_countries, list_pathogens, list_provinces

    engine = request.app.state.engine
    as_of = get_as_of(engine, request.app.state.settings)
    notes: list[str] = []

    if start and end and start > end:
        raise HTTPException(422, detail="开始日期晚于结束日期")
    end = end or as_of
    if end > as_of:
        if start is None or start <= as_of:
            end = as_of
            notes.append(f"结束日期已截至数据截至日 {as_of.isoformat()}")
        else:
            notes.append(f"所选时间范围晚于数据截至日 {as_of.isoformat()}")
    start = start or end - timedelta(days=DEFAULT_DAYS - 1)

    known = {p["code"] for p in list_pathogens(engine)}
    asked = [c.strip() for c in pathogens.split(",") if c.strip()]
    unknown = [c for c in asked if c not in known]
    if unknown:
        notes.append("已忽略未知病原：" + ",".join(unknown))
    chosen = tuple(dict.fromkeys(c for c in asked if c in known))
    if asked and not chosen:
        raise HTTPException(422, detail="所选病原均不存在或已停用")

    country = (country or "").strip().upper() or None
    if country and country not in {c["iso3"] for c in list_countries(engine)}:
        raise HTTPException(422, detail=f"未知国家编码：{country}")
    province = (province or "").strip() or None
    if country != "CHN":
        province = None
    elif province and province not in {p["code"] for p in list_provinces(engine)}:
        raise HTTPException(422, detail=f"未知省级编码：{province}")

    return FilterContext(Filters(chosen, country, province, start, end), "；".join(notes) or None, as_of)
