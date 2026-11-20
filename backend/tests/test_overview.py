from app.analytics.surge import surge_stat


def test_surge_stat_rules():
    flat = [10.0] * 35
    assert surge_stat(flat)["is_surge"] is False
    spike = [10.0 + (i % 3) for i in range(28)] + [30.0] * 7
    s = surge_stat(spike)
    assert s["is_surge"] is True and s["ratio"] > 2.5
    assert surge_stat([1.0] * 20) is None
    assert surge_stat([0.0] * 35) is None


def test_kpis_shape(client):
    r = client.get("/api/overview/kpis").json()
    assert r["meta"]["source"] == "mixed"
    assert [k["key"] for k in r["data"]] == ["volume", "countries", "pathogens", "alarms"]
    alarms = r["data"][3]
    assert alarms["source"] == "real" and alarms["value"] == 1 and alarms["note"] == "南方·ILI"
    assert len(r["data"][0]["spark"]) == 30
    assert r["data"][0]["source"] == "mock"


def test_world_and_china_consistent(client):
    w = client.get("/api/overview/world").json()["data"]
    c = client.get("/api/overview/china").json()["data"]
    chn = next(i for i in w["items"] if i["iso3"] == "CHN")
    assert chn["value"] == sum(i["value"] for i in c["items"])
    assert all(i["value"] > 0 for i in w["items"]) and w["max"] == max(i["value"] for i in w["items"])
    assert {"iso3", "name", "value", "surge"} <= set(w["items"][0])


def test_trend_daily_and_weekly(client):
    d = client.get("/api/overview/trend").json()["data"]
    assert d["granularity"] == "day" and len(d["dates"]) == 30
    d = client.get("/api/overview/trend", params={"start": "2025-01-01"}).json()["data"]
    assert d["granularity"] == "week" and len(d["dates"]) == len(d["series"][0]["values"])
    assert {"pathogen", "name", "color", "values"} <= set(d["series"][0])


def test_trend_respects_pathogen_filter(client):
    d = client.get("/api/overview/trend", params={"pathogens": "influenza,rsv"}).json()["data"]
    assert [s["pathogen"] for s in d["series"]] == ["influenza", "rsv"]


def test_surges_sorted(client):
    d = client.get("/api/overview/surges").json()["data"]
    assert d == sorted(d, key=lambda x: -x["ratio"])
    assert len(d) <= 20
