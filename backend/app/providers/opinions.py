import base64
import hashlib
import json
from dataclasses import asdict

from sqlalchemy import Engine, and_, func, or_, select

from app.core.filters import Filters
from app.dicts.repo import load_normalizer
from app.store.schema import country, country_alias, opinion, opinion_pathogen, pathogen_alias, province, province_alias
from app.sync.runner import _safe_url
from app.sync.veracity import veracity_fingerprint


def query_opinions(engine: Engine, f: Filters, scope: str, q: str | None, page: int, size: int) -> dict:
    conds = [opinion.c.pub_date >= f.start.isoformat(), opinion.c.pub_date <= f.end.isoformat()]
    if scope in ("domestic", "overseas"):
        conds.append(opinion.c.scope == scope)
    if f.country:
        conds.append(opinion.c.country_iso3 == f.country)
    if f.province:
        conds.append(opinion.c.province_code == f.province)
    if f.pathogens:
        conds.append(opinion.c.doc_key.in_(
            select(opinion_pathogen.c.doc_key).where(opinion_pathogen.c.pathogen_code.in_(f.pathogens))))
    if q and q.strip():
        like = f"%{q.strip()}%"
        conds.append(or_(opinion.c.headline.like(like), opinion.c.content.like(like)))
    where = and_(*conds)

    with engine.connect() as c:
        total = c.execute(select(func.count()).select_from(opinion).where(where)).scalar()
        rows = c.execute(select(opinion).where(where)
                         .order_by(opinion.c.pub_time.desc(), opinion.c.doc_key)
                         .limit(size).offset((page - 1) * size)).all()
        keys = [r.doc_key for r in rows]
        tags: dict[str, list[str]] = {}
        if keys:
            for k, code in c.execute(select(opinion_pathogen.c.doc_key, opinion_pathogen.c.pathogen_code)
                                     .where(opinion_pathogen.c.doc_key.in_(keys))):
                tags.setdefault(k, []).append(code)
        cname = dict(c.execute(select(country.c.iso3, country.c.name_zh)).all())
        pname = dict(c.execute(select(province.c.code, province.c.name_zh)).all())

    items = [{
        "id": r.doc_key, "scope": r.scope, "headline": r.headline, "summary": r.summary, "source": r.source,
        "pub_type": r.pub_type, "pub_time": r.pub_time, "country": r.country_iso3,
        "country_name": cname.get(r.country_iso3), "province": r.province_code,
        "province_name": pname.get(r.province_code), "pathogens": tags.get(r.doc_key, []), "url": r.url,
    } for r in rows]
    return {"items": items, "total": total, "page": page, "size": size}


def query_result_opinions(engine: Engine, source, f: Filters, scope: str, q: str | None,
                          size: int, cursor: str | None) -> dict:
    scopes = [scope] if scope in ("domestic", "overseas") else ["domestic", "overseas"]
    lanes = [(kind, separator) for kind in scopes for separator in ("-", "/")]
    fingerprint = hashlib.sha256(json.dumps(["true-news-v1", asdict(f), scope, q, size, veracity_fingerprint(engine, source)],
                                           sort_keys=True, default=str).encode()).hexdigest()
    year, positions = f.end.year, [None] * len(lanes)
    if cursor:
        try:
            state = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            year, positions = state["year"], state["positions"]
            if (state["fingerprint"] != fingerprint or type(year) is not int or not f.start.year <= year <= f.end.year
                    or not isinstance(positions, list) or len(positions) != len(lanes)):
                raise ValueError()
            for after in positions:
                if after is None or after is False:
                    continue
                if (not isinstance(after, list) or len(after) != 3 or not isinstance(after[0], str)
                        or len(after[0]) > 100 or after[1] is not None and
                        (not isinstance(after[1], str) or len(after[1]) > 512)
                        or type(after[2]) is not int or not 1 <= after[2] <= 10000):
                    raise ValueError()
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise ValueError("翻页位置无效或筛选已变化，请返回第一页") from None
    conditions, params, regions = ["classification_label = %s"], ["真"], {}
    with engine.connect() as conn:
        countries = dict(conn.execute(select(country.c.iso3, country.c.name_zh)).all())
        provinces = dict(conn.execute(select(province.c.code, province.c.name_zh)).all())
        if f.country or f.province:
            country_rows = conn.execute(select(country_alias)).mappings().all()
            province_rows = conn.execute(select(province_alias)).mappings().all()
            for kind in scopes:
                clauses, values = [], []
                def match(column, aliases):
                    values.extend(aliases)
                    return f"COALESCE(LOWER(TRIM({column})), '') IN ({', '.join(['%s'] * len(aliases))})" if aliases else "1=0"
                if f.country:
                    matched = match("country", [row["alias_folded"] for row in country_rows if row["iso3"] == f.country])
                    if f.country == "CHN" and kind == "domestic":
                        local = match("province", [row["alias_folded"] for row in province_rows])
                        foreign = match("country", [row["alias_folded"] for row in country_rows if row["iso3"] != "CHN"])
                        matched = f"({matched} OR ({local} AND NOT ({foreign})))"
                    clauses.append(matched)
                if f.province:
                    if kind == "domestic":
                        explicit = match("province", [row["alias_folded"] for row in province_rows
                                                      if row["province_code"] == f.province])
                        known = match("province", [row["alias_folded"] for row in province_rows])
                        inferred = match("country", [row["alias_folded"] for row in country_rows
                                                      if row["province_code"] == f.province])
                        foreign = match("country", [row["alias_folded"] for row in country_rows if row["iso3"] != "CHN"])
                        inferred = f"(({explicit} OR (NOT ({known}) AND {inferred})) AND NOT ({foreign}))"
                    else:
                        inferred = match("country", [row["alias_folded"] for row in country_rows
                                                      if row["province_code"] == f.province])
                    clauses.append(inferred)
                regions[kind] = (clauses, values)
        if f.pathogens:
            aliases = list(conn.execute(select(pathogen_alias.c.alias_folded).where(pathogen_alias.c.pathogen_code.in_(f.pathogens))).scalars())
            terms = ["FIND_IN_SET(%s, REPLACE(REPLACE(LOWER(keyword), ' ', ''), ';', ',')) > 0" for _ in aliases]
            conditions.append("(" + " OR ".join(terms) + ")" if terms else "1=0")
            params.extend(alias.replace(" ", "") for alias in aliases)
    if q and q.strip():
        conditions.append("(headline LIKE %s OR content LIKE %s)")
        params.extend(["%" + q.strip() + "%"] * 2)
    normalizer = load_normalizer(engine)
    items, queries = [], 0
    while year >= f.start.year and len(items) < size and queries + len(lanes) <= 8:
        candidates, batches = [], {}
        for index, (kind, separator) in enumerate(lanes):
            if positions[index] is False:
                continue
            region_conditions, region_values = regions.get(kind, ([], []))
            rows = source.news_rows(kind, year, separator, f.start, f.end, conditions + region_conditions,
                                    params + region_values, size + 1, positions[index])
            queries += 1
            batches[index] = rows
            if not rows:
                positions[index] = False
            candidates.extend((index, row) for row in rows)
        candidates.sort(key=lambda item: (str(item[1]["pub_time"]).replace("/", "-"),
                                           str(item[1].get("_id") or ""), item[0]), reverse=True)
        consumed = {}
        for index, row in candidates[:size - len(items)]:
            kind = lanes[index][0]
            stamp, identifier = str(row["pub_time"]), row.get("_id")
            identifier = str(identifier) if identifier is not None else None
            after = positions[index]
            repeat = after[2] + 1 if after and after[:2] == [stamp, identifier] else 1
            if repeat > 10000:
                raise ValueError("同一时间与标识的重复记录超过分页上限")
            positions[index] = [stamp, identifier, repeat]
            consumed[index] = consumed.get(index, 0) + 1
            iso, province_code = normalizer.region(row.get("country"), row.get("province") if kind == "domestic" else None)
            codes, _ = normalizer.pathogens(row.get("keyword"))
            key = hashlib.sha256(json.dumps([kind, positions[index]], ensure_ascii=False).encode()).hexdigest()
            items.append({"id": key, "scope": kind, "headline": row.get("headline"), "summary": row.get("summary"),
                          "source": row.get("source"), "pub_type": row.get("pub_type"), "pub_time": stamp.replace("/", "-"),
                          "country": iso, "country_name": countries.get(iso), "province": province_code,
                          "province_name": provinces.get(province_code), "pathogens": codes, "url": _safe_url(row.get("doc_url"))})
        for index, rows in batches.items():
            if len(rows) < size + 1 and consumed.get(index, 0) == len(rows):
                positions[index] = False
        if all(after is False for after in positions):
            year -= 1
            positions = [None] * len(lanes)
    next_cursor = None
    if year >= f.start.year:
        next_cursor = base64.urlsafe_b64encode(json.dumps(
            {"fingerprint": fingerprint, "year": year, "positions": positions}).encode()).decode()
    return {"items": items, "total": None, "page": None, "size": size, "next_cursor": next_cursor}
