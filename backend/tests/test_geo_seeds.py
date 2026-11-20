import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def test_countries_china_pov():
    c = {x["iso3"]: x for x in load("backend/seeds/countries.json")}
    assert "TWN" not in c and "HKG" not in c and "MAC" not in c
    assert c["CHN"]["name_zh"] == "中国"
    assert c["CHN"]["continent"] == "亚洲" and c["BRA"]["continent"] == "南美洲"
    assert "中国大陆" in c["CHN"]["aliases"]
    assert "波士尼亚与赫塞哥维纳" in c["BIH"]["aliases"]


def test_provinces_34_with_tw_hk_mo():
    p = {x["code"]: x for x in load("backend/seeds/provinces.json")}
    assert len(p) == 34
    assert p["710000"]["name_zh"] == "台湾省" and p["810000"]["short_name"] == "香港" and p["820000"]["short_name"] == "澳门"
    assert p["540000"]["short_name"] == "西藏"


def test_world_dots_disputed_areas_are_china():
    w = load("frontend/public/geo/world-dots.json")

    def iso_near(lon, lat):
        d = min(w["dots"], key=lambda t: (t[0] - lon) ** 2 + (t[1] - lat) ** 2)
        return w["isos"][d[2]]

    assert iso_near(121.5, 24.0) == "CHN"  # 台湾
    assert iso_near(93.6, 27.6) == "CHN"  # 藏南
    assert iso_near(79.5, 35.2) == "CHN"  # 阿克赛钦
    assert iso_near(114.2, 22.4) == "CHN"  # 香港并入
    assert "ATA" not in w["isos"]
