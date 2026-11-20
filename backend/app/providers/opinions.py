from sqlalchemy import Engine, and_, func, or_, select

from app.core.filters import Filters
from app.store.schema import country, opinion, opinion_pathogen, province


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
