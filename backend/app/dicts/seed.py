import json
from pathlib import Path

from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.sqlite import insert

from app.dicts.normalize import fold
from app.dicts.volume_keywords import KEYWORD_ALIASES, PATHOGENS
from app.store.schema import country, country_alias, pathogen, pathogen_alias, province, province_alias

SEEDS_DIR = Path(__file__).resolve().parents[2] / "seeds"
# 这些省级单位在数据中常以“国家/地区”名出现，归到中国并带出省编码
PROVINCE_AS_COUNTRY = {"710000", "810000", "820000"}


def _empty(conn, table) -> bool:
    return conn.execute(select(func.count()).select_from(table)).scalar() == 0


def _upsert_ignore(conn, table, rows):
    if rows:
        conn.execute(insert(table).on_conflict_do_nothing(), rows)


def _seed_pathogens(conn):
    existing = {row.code: row for row in conn.execute(select(pathogen))}
    sort = max((row.sort for row in existing.values()), default=0)
    for word, item in PATHOGENS.items():
        code = item["code"]
        current = existing.get(code)
        if current is None:
            sort += 1
            conn.execute(pathogen.insert().values(
                code=code, name_zh=word, name_en=item.get("en"), category=item["group"],
                color=item.get("color"), sort=sort, enabled=True))
        elif current.name_zh in (word, item.get("previous_name")):
            if current.name_zh != word or current.name_en != item.get("en"):
                conn.execute(pathogen.update().where(pathogen.c.code == code).values(
                    name_zh=word, name_en=item.get("en")))

    # Reassign old broad matches such as 甲流 → 流感 to their own workbook rows.
    aliases = {row.alias_folded: row.pathogen_code for row in conn.execute(select(pathogen_alias))}
    changes = []
    for alias, word in KEYWORD_ALIASES.items():
        if word in PATHOGENS and aliases.get(alias) != PATHOGENS[word]["code"]:
            changes.append(dict(alias_folded=alias, alias_raw=alias, pathogen_code=PATHOGENS[word]["code"]))
    if changes:
        stmt = insert(pathogen_alias)
        conn.execute(stmt.on_conflict_do_update(index_elements=["alias_folded"],
                     set_={"pathogen_code": stmt.excluded.pathogen_code}), changes)


def seed_dicts(engine: Engine, seeds_dir: Path) -> None:
    with engine.begin() as conn:
        _seed_pathogens(conn)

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
