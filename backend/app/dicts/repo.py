from sqlalchemy import Engine, select

from app.dicts.normalize import Normalizer
from app.store.schema import country, country_alias, pathogen, pathogen_alias, province, province_alias


def load_normalizer(engine: Engine) -> Normalizer:
    with engine.connect() as c:
        enabled = {r.code for r in c.execute(select(pathogen.c.code).where(pathogen.c.enabled.is_(True)))}
        p_alias = {r.alias_folded: r.pathogen_code for r in c.execute(select(pathogen_alias))
                   if r.pathogen_code in enabled}
        c_alias = {r.alias_folded: (r.iso3, r.province_code) for r in c.execute(select(country_alias))}
        pr_alias = {r.alias_folded: r.province_code for r in c.execute(select(province_alias))}
    return Normalizer(p_alias, c_alias, pr_alias)


def list_pathogens(engine: Engine, enabled_only: bool = True) -> list[dict]:
    q = select(pathogen).order_by(pathogen.c.sort)
    if enabled_only:
        q = q.where(pathogen.c.enabled.is_(True))
    with engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(q)]


def list_countries(engine: Engine) -> list[dict]:
    with engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(select(country).order_by(country.c.iso3))]


def list_provinces(engine: Engine) -> list[dict]:
    with engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(select(province).order_by(province.c.code))]
