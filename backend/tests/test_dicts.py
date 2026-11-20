from app.dicts.normalize import fold
from app.dicts.repo import list_pathogens
from app.dicts.seed import SEEDS_DIR, seed_dicts


def test_fold_strips_accents_case_space():
    assert fold("  Rinovírus ") == "rinovirus"
    assert fold("Vírus  Sincicial Respiratório") == "virus sincicial respiratorio"


def test_pathogens_multilabel_and_unmatched(normalizer):
    codes, miss = normalizer.pathogens("influenza;gripe;vsr;covid-19;rinovírus;vírus sincicial respiratório;sars-cov-2")
    assert codes == ["influenza", "rsv", "covid19", "rhinovirus"]
    assert miss == []
    codes, miss = normalizer.pathogens("covid-19;sars")
    assert codes == ["covid19"] and miss == ["sars"]
    assert normalizer.pathogens(None) == ([], [])
    assert normalizer.pathogens("基孔肯雅") == (["chikungunya"], [])
    assert normalizer.pathogens("novo coronavírus") == (["covid19"], [])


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
    assert len(list_pathogens(engine)) == 20
    assert [p["code"] for p in list_pathogens(engine)][:3] == ["influenza", "covid19", "chikungunya"]
    assert list_pathogens(engine)[7]["color"] is None
