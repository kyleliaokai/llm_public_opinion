from datetime import date
from unittest.mock import Mock

from app.analytics.surge import surge_stat
from app.core.config import Settings
from app.core.filters import Filters
from app.providers.cache import QueryCache
from app.providers.published_volume_warning import published_forecast_warning
from app.providers.results import ResultSource


def test_global_kpi_reads_only_the_published_forecast_batch(engine):
    settings = Settings(offline=False)
    source = ResultSource(settings, engine=engine)
    cutoff = date(2026, 9, 11)
    filters = Filters(("influenza",), None, None, date(2026, 6, 14), cutoff)
    payload = {"keyword": "流感", "forecast": [{"level": "alert", "warning_grade": 2}]}
    source.query = Mock(return_value=[{"payload": payload}])
    source.volume_warning_rows = Mock(side_effect=AssertionError("Unexpected history query"))

    result = published_forecast_warning(engine, settings, source, filters, QueryCache())

    assert result == {"items": [payload], "reason": None}
    source.query.assert_called_once()
    sql, params = source.query.call_args.args
    assert "country_code=%s" in sql and "origin_date=%s" in sql
    assert params == ("", "", cutoff, "流感")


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


def test_surges_skip_windows_reaching_before_coverage(client):
    params = {"start": "2025-01-01", "end": "2025-01-10"}
    assert client.get("/api/overview/surges", params=params).json()["data"] == []
    world = client.get("/api/overview/world", params=params).json()["data"]["items"]
    assert not any(i["surge"] for i in world)


def test_real_outbreak_is_flagged_as_surge(tmp_path):
    """The simulated volume must tell the real story: Guangdong chikungunya, July 2025."""
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.dicts.seed import SEEDS_DIR, seed_dicts
    from app.main import create_app
    from app.store.db import init_schema, make_engine
    from app.sync.runner import run_sync
    from tests.fixtures import DOMESTIC, OUTBREAK, OVERSEAS, WARNING, FakeSource
    path = str(tmp_path / "o.db")
    e = make_engine(path)
    init_schema(e)
    seed_dicts(e, SEEDS_DIR)
    run_sync(e, FakeSource(DOMESTIC + OUTBREAK, OVERSEAS, WARNING))
    with TestClient(create_app(Settings(
        sync_enabled=False, local_db_path=path, agent_db_path=str(tmp_path / "agent.db"),
        dify_base_url="", dify_api_key="", dify_user="test", agent_access_code="", agent_session_secret="test-secret",
    ))) as c:
        before = c.get("/api/overview/surges", params={"pathogens": "chikungunya", "country": "CHN", "end": "2025-07-12"}).json()["data"]
        after = c.get("/api/overview/surges", params={"pathogens": "chikungunya", "country": "CHN", "end": "2025-07-21"}).json()["data"]
    assert not any(s["province"] == "440000" for s in before)
    assert any(s["province"] == "440000" for s in after)
