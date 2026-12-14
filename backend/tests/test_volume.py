from dataclasses import replace
from datetime import date, timedelta

import pytest
from sqlalchemy import insert

from app.core.filters import Filters
from app.providers.volume import MockVolumeProvider
from app.store.schema import pathogen

F30 = Filters((), None, None, date(2026, 8, 13), date(2026, 9, 11))


@pytest.fixture
def engine(synced_engine):
    return synced_engine


def add_pathogen(engine, code, category, name_zh):
    with engine.begin() as c:
        c.execute(insert(pathogen).values(code=code, name_zh=name_zh, name_en=code, category=category,
                                          color=None, sort=99, enabled=True))


def test_deterministic(engine):
    assert MockVolumeProvider(engine).by_country(F30) == MockVolumeProvider(engine).by_country(F30)


def test_dictionary_driven_new_pathogen_appears(engine):
    add_pathogen(engine, code="zika", category="vector_borne", name_zh="寨卡")
    assert "zika" in MockVolumeProvider(engine).by_pathogen(F30)


def test_china_equals_sum_of_provinces(engine):
    v = MockVolumeProvider(engine)
    assert v.by_country(F30)["CHN"] == sum(v.by_province(F30).values())


def test_coverage_is_realistic(engine):
    n = len([c for c, x in MockVolumeProvider(engine).by_country(F30).items() if x > 0])
    assert 40 <= n <= 90


def test_daily_series_length_and_filter(engine):
    dates, series = MockVolumeProvider(engine).daily(replace(F30, pathogens=("influenza",), country="USA"))
    assert len(dates) == 30 and list(series) == ["influenza"]


def test_anchor_lifts_real_event(engine):
    v = MockVolumeProvider(engine)
    peak = v.total(Filters(("chikungunya",), "CHN", "440000", date(2025, 7, 20), date(2025, 7, 30)))
    calm = v.total(Filters(("chikungunya",), "CHN", "440000", date(2025, 3, 20), date(2025, 3, 30)))
    assert peak > calm  # 夹具中 2025-07-26 广东有基孔肯雅样本


def test_range_outside_coverage_returns_zero(engine):
    v = MockVolumeProvider(engine)
    assert v.total(Filters((), None, None, date(2024, 1, 1), date(2024, 1, 31))) == 0
    dates, _ = v.daily(Filters((), None, None, date(2026, 9, 1), date(2026, 9, 30)))
    assert len(dates) == 30  # 超出 as_of 的日期补 0，不越界


def test_province_filter_limits_totals(engine):
    v = MockVolumeProvider(engine)
    chn = v.total(replace(F30, country="CHN"))
    gd = v.total(replace(F30, country="CHN", province="440000"))
    world = v.total(F30)
    assert 0 < gd < chn < world


def test_cube_cache_keeps_one_entry_per_engine(engine):
    from app.providers import volume as vol
    from app.store.db import meta_set
    v = MockVolumeProvider(engine)
    v.total(F30)
    meta_set(engine, "last_sync_at", "2099-01-01T00:00:00")
    v.total(F30)
    url = str(engine.url)
    assert sum(1 for k in vol._CACHE if k[0] == url) == 1


@pytest.fixture
def mem_counts():
    counts = {}
    for year, peak in ((2020, 100), (2021, 200)):
        cursor = date.fromisocalendar(year, 40, 1)
        end = date.fromisocalendar(year + 1, 40, 1)
        week = 0
        while cursor < end:
            value = peak if 15 <= week < 25 else 10
            for offset in range(7):
                counts[(cursor + timedelta(days=offset)).isoformat()] = value
            cursor += timedelta(days=7)
            week += 1
    return counts


@pytest.mark.parametrize("current,grade", [(100, 1), (101, 2), (200, 2), (201, 3),
                                         (300, 3), (301, 4), (400, 4), (401, 5)])
def test_mem_five_grades_do_not_require_weekly_growth(current, grade):
    from app.analytics.volume_warning import classify_week

    state = classify_week(current, 1000, [100, 200, 300, 400])
    assert state["warning_grade"] == grade
    assert state["level"] == ("normal" if grade == 1 else "alert")
    assert state["weekly_change"] < 0


def test_mem_reference_point_intervals(mem_counts):
    from math import exp, log
    from statistics import NormalDist, mean, stdev

    from app.analytics.volume_warning import epidemic_period, mem_threshold

    assert epidemic_period(tuple([70] * 15 + [700] * 10 + [70] * 27)) == (15, 25)
    result = mem_threshold(mem_counts, date(2023, 1, 1))
    assert result["training_seasons"] == [2020, 2021]
    assert result["alert_threshold"] == result["baseline"] == 70
    logarithms = [log(700)] * 10 + [log(1400)] * 10
    expected = [exp(mean(logarithms) + NormalDist().inv_cdf(level) * stdev(logarithms))
                for level in (0.40, 0.90, 0.975)]
    assert result["intensity_thresholds"] == pytest.approx(expected)
    assert result["thresholds"] == pytest.approx([70, *expected])
    assert all(left < right for left, right in zip(result["thresholds"], result["thresholds"][1:]))


def test_level_two_starts_above_baseline_for_every_series(mem_counts):
    from app.analytics.volume_warning import classify_week, mem_threshold
    reference = mem_threshold(mem_counts, date(2023, 1, 1))
    baseline = reference['baseline']
    assert classify_week(baseline, None, reference['thresholds'])['warning_grade'] == 1
    assert classify_week(baseline + 1, None, reference['thresholds'])['warning_grade'] == 2
    assert all(left < right for left, right in zip(reference['thresholds'], reference['thresholds'][1:]))


def test_variable_baseline_keeps_a_meaningful_level_two_range():
    from statistics import NormalDist, mean, stdev
    from app.analytics.volume_warning import _mem_boundaries, classify_week
    pre = [10, 20, 1000]
    reference = _mem_boundaries(pre, [50, 70, 100])
    original_entry = mean(pre) + NormalDist().inv_cdf(.95) * stdev(pre)
    assert reference['thresholds'][0] == pytest.approx(mean(pre))
    assert reference['thresholds'][1] >= original_entry - 1e-6
    assert classify_week(500, None, reference['thresholds'])['warning_grade'] == 2
    assert all(left < right for left, right in zip(reference['thresholds'], reference['thresholds'][1:]))


def test_level_two_starts_immediately_above_series_baseline(mem_counts):
    from app.analytics.volume_warning import classify_week, mem_threshold
    reference = mem_threshold(mem_counts, date(2023, 1, 1))
    boundary = reference['baseline']
    assert classify_week(boundary, None, reference['thresholds'])['warning_grade'] == 1
    assert classify_week(boundary + 1, None, reference['thresholds'])['warning_grade'] == 2


def test_mem_marks_incomplete_history_as_provisional(mem_counts):
    from app.analytics.volume_warning import mem_threshold

    missing = dict(mem_counts)
    missing.pop("2021-01-01")
    assert len(mem_threshold(missing, date(2023, 1, 1))["thresholds"]) == 4
    assert mem_threshold(missing, date(2023, 1, 1))["threshold_provisional"]
    assert mem_threshold(mem_counts, date(2022, 1, 1))["threshold_provisional"]
    missing["2021-01-01"] = 0
    assert len(mem_threshold(missing, date(2023, 1, 1))["thresholds"]) == 4
    assert not mem_threshold(missing, date(2023, 1, 1))["threshold_provisional"]


def test_mem_history_never_uses_current_or_future_seasons(mem_counts):
    from app.analytics.volume_warning import mem_threshold

    expected = mem_threshold(mem_counts, date(2023, 1, 1))
    changed = {**mem_counts, "2023-01-01": 10000000, "2025-01-01": 10000000}
    assert mem_threshold(changed, date(2023, 1, 1)) == expected
    assert mem_threshold(mem_counts, date(2022, 10, 3)) == expected


def test_mem_forecast_keeps_origin_thresholds(mem_counts):
    from app.analytics.volume_warning import analyse, classify_week, mem_threshold

    thresholds = mem_threshold(mem_counts, date(2023, 1, 1))
    result = analyse([1000] * 14 + [100] * 14, thresholds)
    assert len(result["forecast"]) == 14
    assert result["forecast_threshold"] == thresholds["alert_threshold"]
    for point in result["forecast"]:
        expected = classify_week(point["weekly_value"], point["previous_week_value"], thresholds["thresholds"])
        assert point["warning_grade"] == expected["warning_grade"]
        assert point["level"] == "alert"
    insufficient = analyse([100] * 28, mem_threshold({}, date(2023, 1, 1)))
    assert len(insufficient["forecast"]) == 14
    assert all(point["warning_grade"] is None and point["level"] == "insufficient"
               for point in insufficient["forecast"])


def test_mem_series_scale_independently(mem_counts):
    from app.analytics.volume_warning import mem_threshold

    first = mem_threshold(mem_counts, date(2023, 1, 1))
    second = mem_threshold({day: value * 3 for day, value in mem_counts.items()}, date(2023, 1, 1))
    assert second["thresholds"] == pytest.approx([value * 3 for value in first["thresholds"]])


def test_mem_provider_history_forecast_and_cache(mem_counts):
    from sqlalchemy import create_engine, select

    from app.providers.volume_warning import volume_warning
    from app.store.db import init_schema
    from app.store.schema import daily_count, volume_warning_run

    database = create_engine("sqlite:///:memory:")
    init_schema(database)
    counts = dict(mem_counts)
    cursor = date(2022, 10, 3)
    while cursor <= date(2023, 1, 1):
        counts[cursor.isoformat()] = 100
        cursor += timedelta(days=1)
    with database.begin() as connection:
        connection.execute(daily_count.insert(), [{"stat_date": day, "keyword": "流感", "country_iso3": "CHN",
                                                  "opinion_count": value} for day, value in counts.items()])
    filters = Filters((), "CHN", None, date(2022, 12, 20), date(2023, 1, 1))
    result = volume_warning(database, None, filters, today=date(2023, 1, 2), explicit_range=True, keyword="流感")
    item = result["items"][0]
    assert item["training_seasons"] == [2020, 2021]
    assert len(item["history"]) == 13
    assert len(item["forecast"]) == 14
    assert all(point["warning_grade"] >= 2 for point in item["history"] + item["forecast"])
    assert result["watch_count"] == 0
    assert result == volume_warning(database, None, filters, today=date(2023, 1, 2), explicit_range=True, keyword="流感")
    with database.connect() as connection:
        assert len(connection.execute(select(volume_warning_run)).all()) == 1
    database.dispose()
