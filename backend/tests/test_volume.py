from dataclasses import replace
from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy import insert

from app.core.config import Settings
from app.core.filters import Filters
from app.providers.results import ResultSource
from app.providers.volume import MockVolumeProvider
from app.store.schema import pathogen

F30 = Filters((), None, None, date(2026, 8, 13), date(2026, 9, 11))


def test_remote_volume_reads_complete_range_in_bounded_batches():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    source = ResultSource(Settings(), connect=MagicMock(return_value=connection))
    start = date(2026, 9, 29)
    end = start + timedelta(days=90)

    def batch():
        sql, (lower, upper) = cursor.execute.call_args.args
        assert "volume_type = 'true'" in sql
        assert "stat_date >= %s AND stat_date < %s" in sql
        first = date.fromisoformat(lower)
        days = (date.fromisoformat(upper) - first).days
        assert 0 < days <= 15
        return [{"stat_date": first + timedelta(days=i)} for i in range(days)]

    cursor.fetchall.side_effect = batch
    rows = source.remote_daily_counts(start, end)
    assert [row["stat_date"] for row in rows] == [start + timedelta(days=i) for i in range(91)]
    connection.close.assert_called_once()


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
    add_pathogen(engine, code="test_new_pathogen", category="vector_borne", name_zh="测试新增病原")
    assert "test_new_pathogen" in MockVolumeProvider(engine).by_pathogen(F30)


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
