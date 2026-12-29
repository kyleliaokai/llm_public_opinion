def test_meta_as_of(client):
    r = client.get("/api/meta/as-of").json()
    assert r["data"]["as_of"] == "2026-09-11" and r["data"]["last_sync_status"] == "success"
    assert r["meta"]["source"] == "real"


def test_meta_pathogens_ordered_with_volume(client):
    r = client.get("/api/meta/pathogens").json()
    assert r["meta"]["source"] == "mock"
    assert [p["code"] for p in r["data"]][:2] == ["influenza", "h1n1"]
    assert all("volume" in p for p in r["data"])


def test_meta_countries_and_provinces(client):
    countries = client.get("/api/meta/countries").json()["data"]
    chn = next(c for c in countries if c["iso3"] == "CHN")
    assert chn["name_zh"] == "中国" and chn["continent"] == "亚洲" and chn["volume"] > 0
    provinces = client.get("/api/meta/provinces").json()["data"]
    assert len(provinces) == 34 and {"code", "name_zh", "short_name", "volume"} <= set(provinces[0])


def test_unknown_pathogen_codes_ignored_with_note(client):
    r = client.get("/api/opinions", params={"pathogens": "influenza,not_exist"})
    assert r.status_code == 200
    assert "not_exist" in r.json()["meta"]["note"]


def test_filters_end_after_as_of_is_clamped(client):
    r = client.get("/api/opinions", params={"end": "2026-12-31"}).json()
    assert r["meta"]["as_of"] == "2026-09-11" and r["meta"]["note"]


def test_start_after_end_is_422(client):
    assert client.get("/api/opinions", params={"start": "2026-09-10", "end": "2026-09-01"}).status_code == 422


def test_unknown_country_is_422(client):
    assert client.get("/api/opinions", params={"country": "XXX"}).status_code == 422


def test_opinions_filter_country_and_pathogen(client):
    r = client.get("/api/opinions", params={"country": "BRA", "pathogens": "rsv_short", "start": "2026-09-01"}).json()
    assert r["meta"]["source"] == "real" and r["data"]["total"] == 1
    item = r["data"]["items"][0]
    assert item["country_name"] == "巴西" and set(item["pathogens"]) >= {"influenza", "rsv_short", "covid19"}


def test_opinions_china_province(client):
    r = client.get("/api/opinions", params={"country": "CHN", "province": "440000", "start": "2025-01-01"}).json()
    assert r["data"]["total"] == 1 and r["data"]["items"][0]["province_name"] == "广东省"


def test_opinions_sorted_desc_and_paged(client):
    r = client.get("/api/opinions", params={"start": "2025-01-01", "size": 2}).json()["data"]
    times = [i["pub_time"] for i in r["items"]]
    assert times == sorted(times, reverse=True) and len(times) == 2 and r["total"] == 7


def test_opinions_keyword_search(client):
    r = client.get("/api/opinions", params={"start": "2025-01-01", "q": "佛山"}).json()["data"]
    assert r["total"] == 1


def test_range_entirely_after_as_of_is_empty_not_error(client):
    r = client.get("/api/opinions", params={"start": "2026-10-01", "end": "2026-12-31"})
    assert r.status_code == 200
    assert r.json()["data"]["total"] == 0 and "晚于数据截至日" in r.json()["meta"]["note"]


def test_api_never_returns_script_urls(client):
    items = client.get("/api/opinions", params={"start": "2025-01-01", "size": 100}).json()["data"]["items"]
    assert all(i["url"] is None or i["url"].startswith(("http://", "https://")) for i in items)
