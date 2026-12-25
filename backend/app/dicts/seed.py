import json
from pathlib import Path

import yaml
from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.sqlite import insert

from app.dicts.normalize import fold
from app.store.schema import country, country_alias, pathogen, pathogen_alias, province, province_alias

SEEDS_DIR = Path(__file__).resolve().parents[2] / "seeds"
# 这些省级单位在数据中常以“国家/地区”名出现，归到中国并带出省编码
PROVINCE_AS_COUNTRY = {"710000", "810000", "820000"}


def _empty(conn, table) -> bool:
    return conn.execute(select(func.count()).select_from(table)).scalar() == 0


def _upsert_ignore(conn, table, rows):
    if rows:
        conn.execute(insert(table).on_conflict_do_nothing(), rows)


def seed_dicts(engine: Engine, seeds_dir: Path) -> None:
    with engine.begin() as conn:
        items = yaml.safe_load((seeds_dir / "pathogens.yaml").read_text(encoding="utf-8"))
        existing = set(conn.execute(select(pathogen.c.code)).scalars())
        sort = conn.execute(select(func.max(pathogen.c.sort))).scalar() or 0
        for p in items:
            if p["code"] in existing:
                continue
            sort += 1
            conn.execute(pathogen.insert().values(
                code=p["code"], name_zh=p["name_zh"], name_en=p.get("name_en"), category=p["category"],
                color=p.get("color"), sort=sort, enabled=True))
            existing.add(p["code"])
            aliases = list(p.get("aliases", [])) + [p["code"], p["name_zh"]]
            _upsert_ignore(conn, pathogen_alias,
                           [{"alias_folded": fold(a), "alias_raw": a, "pathogen_code": p["code"]} for a in aliases])

        if _empty(conn, province):
            items = json.loads((seeds_dir / "provinces.json").read_text(encoding="utf-8"))
            for p in items:
                conn.execute(province.insert().values(code=p["code"], name_zh=p["name_zh"],
                                                      short_name=p["short_name"], lon=p["lon"], lat=p["lat"]))
                _upsert_ignore(conn, province_alias,
                               [{"alias_folded": fold(a), "province_code": p["code"]} for a in p["aliases"]])
                if p["code"] in PROVINCE_AS_COUNTRY:
                    _upsert_ignore(conn, country_alias,
                                   [{"alias_folded": fold(a), "iso3": "CHN", "province_code": p["code"]}
                                    for a in p["aliases"]])

        if _empty(conn, country):
            items = json.loads((seeds_dir / "countries.json").read_text(encoding="utf-8"))
            for c in items:
                conn.execute(country.insert().values(
                    iso3=c["iso3"], name_zh=c["name_zh"], name_en=c["name_en"], continent=c["continent"],
                    lon=c["lon"], lat=c["lat"], pop_est=c["pop_est"], income_grp=c["income_grp"]))
                _upsert_ignore(conn, country_alias,
                               [{"alias_folded": fold(a), "iso3": c["iso3"], "province_code": None}
                                for a in c["aliases"]])
