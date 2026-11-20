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


def test_stationary_noise_is_not_a_surge():
    import numpy as np
    rng = np.random.default_rng(7)
    flagged = sum(bool(surge_stat(list(100 * rng.lognormal(0, 0.15, 35)))["is_surge"]) for _ in range(500))
    assert flagged / 500 < 0.02


def test_seasonal_ramp_is_not_a_surge():
    import numpy as np
    rng = np.random.default_rng(3)
    flagged = 0
    for _ in range(200):  # +100% over 35 days with weekend dips, no jump (observed mock US respiratory ramp)
        ramp = [100 * (1 + 0.03 * i) * (0.85 if i % 7 in (5, 6) else 1.0) * rng.lognormal(0, 0.15) for i in range(35)]
        flagged += bool(surge_stat(ramp)["is_surge"])
    assert flagged / 200 < 0.05


def test_jump_on_top_of_ramp_is_a_surge():
    ramp = [100 * (1 + 0.01 * i) for i in range(28)] + [300.0] * 7
    s = surge_stat(ramp)
    assert s["is_surge"] is True and s["ratio"] > 2


def test_small_counts_are_not_surges():
    import numpy as np
    rng = np.random.default_rng(11)
    flagged = sum(bool((surge_stat(list(rng.poisson(1.2, 35).astype(float))) or {}).get("is_surge")) for _ in range(300))
    assert flagged / 300 < 0.02
    assert surge_stat([1.0] * 28 + [4.0] * 7)["is_surge"] is False  # +300% but only 28 posts in a week


def test_china_surges_are_rare_on_mock_noise(client):
    items = client.get("/api/overview/china").json()["data"]["items"]
    assert sum(i["surge"] for i in items) <= max(3, len(items) // 10)


def test_world_surges_are_rare_on_mock_noise(client):
    items = client.get("/api/overview/world").json()["data"]["items"]
    assert sum(i["surge"] for i in items) <= max(3, len(items) // 10)
