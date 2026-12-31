from app.dicts.normalize import fold
from sqlalchemy import delete, update

from app.dicts.repo import list_pathogens, load_normalizer
from app.dicts.seed import SEEDS_DIR, seed_dicts
from app.dicts.volume_keywords import KEYWORD_CATEGORY, PATHOGENS, SYMPTOMS, canonical_keyword
from app.store.schema import pathogen, pathogen_alias


def test_fold_strips_accents_case_space():
    assert fold("  Rinovírus ") == "rinovirus"
    assert fold("Vírus  Sincicial Respiratório") == "virus sincicial respiratorio"


def test_pathogens_multilabel_and_unmatched(normalizer):
    codes, miss = normalizer.pathogens("influenza;gripe;vsr;covid-19;rinovírus;vírus sincicial respiratório;sars-cov-2")
    assert codes == ["influenza", "rsv_short", "covid19", "rhinovirus", "rsv", "sars_cov_2"]
    assert miss == []
    codes, miss = normalizer.pathogens("covid-19;sars;未知词")
    assert codes == ["covid19", "sars"] and miss == ["未知词"]
    assert normalizer.pathogens(None) == ([], [])
    assert normalizer.pathogens("基孔肯雅") == (["chikungunya"], [])
    assert normalizer.pathogens("novo coronavírus") == (["novel_coronavirus"], [])


def test_region_resolution(normalizer):
    assert normalizer.region("中国大陆", "广东省") == ("CHN", "440000")
    assert normalizer.region("中国大陆", "西藏自治区") == ("CHN", "540000")
    assert normalizer.region("中国大陆", "台湾省") == ("CHN", "710000")
    assert normalizer.region("台湾", None) == ("CHN", "710000")
    assert normalizer.region("美国", None) == ("USA", None)
    assert normalizer.region("火星", None) == (None, None)


def test_all_overseas_country_names_resolve(normalizer):
    for name in ["美国", "巴西", "葡萄牙", "莫桑比克", "越南", "安哥拉", "英国", "塞浦路斯", "比利时", "芬兰",
                 "波士尼亚与赫塞哥维纳", "加拿大", "日本", "西班牙", "纳米比亚"]:
        assert normalizer.region(name, None)[0] is not None, name


def test_seed_is_idempotent(engine):
    seed_dicts(engine, SEEDS_DIR)
    items = list_pathogens(engine)
    assert len(items) == 98 and len(SYMPTOMS) == 52 and len(KEYWORD_CATEGORY) == 150
    assert [p["name_zh"] for p in items] == list(PATHOGENS)
    mapper = load_normalizer(engine)
    for item in items:
        assert mapper.pathogens(item["name_zh"]) == ([item["code"]], [])
    assert mapper.pathogens(";".join(SYMPTOMS))[0] == []


def test_old_aliases_are_split_and_shared_translations_count_once(engine):
    with engine.begin() as conn:
        conn.execute(update(pathogen_alias).where(pathogen_alias.c.alias_folded.in_(["甲流", "乙流", "h1n1"]))
                     .values(pathogen_code="influenza"))
        conn.execute(update(pathogen).where(pathogen.c.code == "mers").values(name_zh="MERS（中东呼吸综合征）"))
    seed_dicts(engine, SEEDS_DIR)
    assert load_normalizer(engine).pathogens("甲流;乙流;流感;h1n1") == (
        ["influenza_a", "influenza_b", "influenza", "h1n1"], [])
    assert next(p for p in list_pathogens(engine) if p["code"] == "mers")["name_zh"] == "MERS"
    assert canonical_keyword(" FEVER ") == "发热"
    assert canonical_keyword("发烧") == "发烧"


def test_seed_adds_mers_to_existing_dictionary_without_overwriting_settings(engine):
    with engine.begin() as conn:
        conn.execute(delete(pathogen_alias).where(pathogen_alias.c.pathogen_code == "mers"))
        conn.execute(delete(pathogen).where(pathogen.c.code == "mers"))
        conn.execute(update(pathogen).where(pathogen.c.code == "influenza").values(
            name_zh="自定义流感", color="#123456", sort=42, enabled=False))
    before = list_pathogens(engine, enabled_only=False)

    seed_dicts(engine, SEEDS_DIR)
    seed_dicts(engine, SEEDS_DIR)

    after = list_pathogens(engine, enabled_only=False)
    assert [p for p in after if p["code"] != "mers"] == before
    mers = next(p for p in after if p["code"] == "mers")
    assert mers["enabled"] and mers["category"] == "respiratory" and mers["color"]
    assert mers["sort"] == max(item["sort"] for item in before) + 1
    assert load_normalizer(engine).pathogens(
        "MERS;mers-cov;中东呼吸综合征;中东呼吸综合征冠状病毒;Middle East respiratory syndrome"
    ) == (["mers", "mers_cov", "mers_syndrome", "mers_coronavirus"], [])
