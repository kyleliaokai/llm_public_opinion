from app.api.deps import get_results, get_volume
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import json

import pymysql
from fastapi import APIRouter, Depends, HTTPException, Request

from app.analytics.surge import BASELINE, WINDOW, surge_stat
from app.core.envelope import envelope
from app.core.filters import FilterContext, Filters, parse_filters
from app.dicts.repo import list_countries, list_pathogens, list_provinces
from app.providers.volume import COVERAGE_START, VolumeProvider
from app.providers.published_volume_warning import published_forecast_warning

router = APIRouter(prefix="/api/overview", tags=["overview"])

SPARK_POINTS = 30
WEEKLY_AFTER_DAYS = 120
SURGE_TOP = 20


def _buckets(f: Filters) -> list[tuple[date, date]]:
    """Day buckets for ranges <= 90 days, otherwise Monday-based weeks; last SPARK_POINTS only."""
    days = (f.end - f.start).days + 1
    out: list[tuple[date, date]] = []
    if days <= 90:
        out = [(f.start + timedelta(days=i),) * 2 for i in range(days)]
    else:
        d = f.start
        while d <= f.end:
            wk_end = min(d + timedelta(days=6 - d.weekday()), f.end)
            out.append((d, wk_end))
            d = wk_end + timedelta(days=1)
    return out[-SPARK_POINTS:]


def _prev(f: Filters) -> Filters:
    span = (f.end - f.start).days + 1
    return replace(f, start=f.start - timedelta(days=span), end=f.start - timedelta(days=1))


def _pct(cur: float, prev: float) -> float | None:
    return None if prev <= 0 else (cur - prev) / prev


def _names(request: Request) -> tuple[dict, dict, dict]:
    engine = request.app.state.engine
    return ({c["iso3"]: c["name_zh"] for c in list_countries(engine)},
            {p["code"]: p["name_zh"] for p in list_provinces(engine)},
            {p["code"]: p for p in list_pathogens(engine)})


@router.get('/warnings')
def warning_carousel(request: Request, ctx: FilterContext = Depends(parse_filters)):
    f = ctx.filters
    cnames, pnames, pathogens = _names(request)
    keywords = tuple(sorted({p['name_zh'] for code, p in pathogens.items()
                             if not f.pathogens or code in f.pathogens}))
    origin = min(f.end, datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=1))
    rows = get_results(request).volume_warning_country_forecasts(f.country, f.province, keywords, origin)
    items = []
    for row in rows:
        payload = json.loads(row['payload']) if isinstance(row['payload'], str) else row['payload']
        if payload.get('category') != 'pathogen':
            continue
        forecast = [point for point in payload.get('forecast', []) if point['date'] > f.end.isoformat()]
        if not forecast:
            continue
        place = cnames.get(row['country_code'], row['country_code'])
        province = pnames.get(row['province_code'], row['province_code'])
        items.append({**payload, 'forecast': forecast, 'country': row['country_code'],
                      'province': row['province_code'], 'country_name': f'{place} · {province}' if province else place})
    return envelope({'items': items, 'query_end': f.end.isoformat()}, source='real', as_of=ctx.as_of)


@router.get("/kpis")
def kpis(request: Request, ctx: FilterContext = Depends(parse_filters)):
    v: VolumeProvider = get_volume(request)
    f = ctx.filters
    cnames, pnames, _ = _names(request)
    buckets = _buckets(f)
    previous = _prev(f)
    current, prior, *sparks = v.summaries(f, [(f.start, f.end), (previous.start, previous.end), *buckets])
    vol, vol_prev = current["volume"], prior["volume"]
    place = pnames.get(f.province) or cnames.get(f.country) if f.country else None
    try:
        warnings = published_forecast_warning(request.app.state.engine, request.app.state.settings,
                                              get_results(request), f, request.app.state.overview_warning_cache)
        warning_note = warnings.get("reason")
    except (HTTPException, pymysql.MySQLError):
        warnings = {"items": []}
        warning_note = "声量预测结果暂不可用"
    forecast_end = (f.end + timedelta(days=7)).isoformat()
    alarms = []
    for item in warnings["items"]:
        alert_dates = [point["date"] for point in item["forecast"]
                       if point["level"] == "alert" and f.end.isoformat() < point["date"] <= forecast_end]
        if alert_dates:
            grade = next(point["warning_grade"] for point in item["forecast"] if point["date"] == min(alert_dates))
            alarms.append({"keyword": item["keyword"], "date": min(alert_dates), "warning_grade": grade,
                           "country": f.country, "country_name": cnames.get(f.country) if f.country else "全球",
                           "province": f.province, "province_name": pnames.get(f.province) if f.province else None})
    alarms.sort(key=lambda item: (item["date"], item["keyword"]))
    countries_now = current["countries"]
    pathogens_now = current["pathogens"]

    data = [
        {"key": "volume", "label": f"{place}舆情声量" if place else "全球舆情声量", "value": vol, "unit": "条",
         "change": _pct(vol, vol_prev), "change_kind": "pct",
         "spark": [item["volume"] for item in sparks], "source": v.source, "note": None},
        {"key": "countries", "label": "覆盖国家/地区", "value": countries_now, "unit": "个",
         "change": countries_now - prior["countries"], "change_kind": "abs",
         "spark": [item["countries"] for item in sparks],
         "source": v.source, "note": None},
        {"key": "pathogens", "label": "活跃病原", "value": pathogens_now, "unit": "种",
         "change": pathogens_now - prior["pathogens"], "change_kind": "abs",
         "spark": [item["pathogens"] for item in sparks],
         "source": v.source, "note": None},
        {"key": "alarms", "label": "预警", "value": len(alarms) if warning_note is None else None, "unit": "项",
         "change": None, "change_kind": "abs",
         "spark": [], "source": "real", "note": warning_note, "warnings": alarms},
    ]
    return envelope(data, source="real" if v.source == "real" else "mixed", as_of=ctx.as_of, note=ctx.note)


def _surge_window(f: Filters) -> Filters:
    return replace(f, start=f.end - timedelta(days=WINDOW + BASELINE - 1))


def _region_surges(v: VolumeProvider, f: Filters, regions: list[tuple[str, str | None]]) -> list[dict]:
    """regions: (country, province) pairs. Returns one row per (region, pathogen) with a surge stat."""
    out = []
    w = _surge_window(f)
    if v.source == "mock" and w.start < COVERAGE_START:
        return out  # days before coverage are unknown, not zero; a baseline built on them would flag everything
    for (iso, pcode), series in v.daily_regions(w, regions).items():
        for code, values in series.items():
            s = surge_stat(values)
            if s:
                out.append({"country": iso, "province": pcode, "pathogen": code, **s})
    return out


def _surge_flags(rows: list[dict], key: str) -> set[str]:
    return {r[key] for r in rows if r["is_surge"]}


@router.get("/world")
def world(request: Request, ctx: FilterContext = Depends(parse_filters)):
    v: VolumeProvider = get_volume(request)
    f = replace(ctx.filters, country=None, province=None)
    cnames, _, _ = _names(request)
    values = {iso: x for iso, x in v.by_country(f).items() if x > 0}
    flags = _surge_flags(_region_surges(v, f, [(iso, None) for iso in values]), "country")
    items = sorted(({"iso3": iso, "name": cnames.get(iso, iso), "value": x, "surge": iso in flags}
                    for iso, x in values.items()), key=lambda i: -i["value"])
    return envelope({"items": items, "max": max(values.values(), default=0)}, source=v.source, as_of=ctx.as_of,
                    note=ctx.note)


@router.get("/china")
def china(request: Request, ctx: FilterContext = Depends(parse_filters)):
    v: VolumeProvider = get_volume(request)
    f = replace(ctx.filters, country="CHN", province=None)
    _, pnames, _ = _names(request)
    values = {code: x for code, x in v.by_province(f).items() if x > 0}
    flags = _surge_flags(_region_surges(v, f, [("CHN", code) for code in values]), "province")
    items = sorted(({"code": code, "name": pnames.get(code, code), "value": x, "surge": code in flags}
                    for code, x in values.items()), key=lambda i: -i["value"])
    return envelope({"items": items, "max": max(values.values(), default=0)}, source=v.source, as_of=ctx.as_of,
                    note=ctx.note)


@router.get("/trend")
def trend(request: Request, ctx: FilterContext = Depends(parse_filters)):
    v: VolumeProvider = get_volume(request)
    f = ctx.filters
    _, _, pmeta = _names(request)
    dates, series = v.daily(f)
    weekly = len(dates) > WEEKLY_AFTER_DAYS
    if weekly:
        keys: list[date] = []
        index: dict[date, int] = {}
        for d in dates:
            wk = d - timedelta(days=d.weekday())
            if wk not in index:
                index[wk] = len(keys)
                keys.append(wk)
        buckets = {code: [0] * len(keys) for code in series}
        for code, vals in series.items():
            for d, x in zip(dates, vals):
                buckets[code][index[d - timedelta(days=d.weekday())]] += x
        series, labels = buckets, [k.isoformat() for k in keys]
    else:
        labels = [d.isoformat() for d in dates]
    ordered = sorted(series, key=lambda c: pmeta[c]["sort"])
    data = {"granularity": "week" if weekly else "day", "dates": labels,
            "series": [{"pathogen": c, "name": pmeta[c]["name_zh"], "color": pmeta[c]["color"], "values": series[c]}
                       for c in ordered]}
    return envelope(data, source=v.source, as_of=ctx.as_of, note=ctx.note)


@router.get("/surges")
def surges(request: Request, ctx: FilterContext = Depends(parse_filters)):
    v: VolumeProvider = get_volume(request)
    f = ctx.filters
    cnames, pnames, pmeta = _names(request)
    if f.country == "CHN":
        codes = [f.province] if f.province else [c for c, x in v.by_province(f).items() if x > 0]
        regions = [("CHN", c) for c in codes]
    elif f.country:
        regions = [(f.country, None)]
    else:
        regions = [(iso, None) for iso, x in v.by_country(f).items() if x > 0]
    rows = [r for r in _region_surges(v, f, regions) if r["is_surge"]]
    rows.sort(key=lambda r: -r["ratio"])
    data = [{"country": r["country"], "country_name": cnames.get(r["country"]), "province": r["province"],
             "province_name": pnames.get(r["province"]) if r["province"] else None, "pathogen": r["pathogen"],
             "pathogen_name": pmeta[r["pathogen"]]["name_zh"], "ratio": r["ratio"], "z": r["z"],
             "recent": r["recent"], "baseline": r["baseline"]} for r in rows[:SURGE_TOP]]
    return envelope(data, source=v.source, as_of=ctx.as_of, note=ctx.note)
