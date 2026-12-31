from app.core.config import Settings
from app.core.readonly import assert_readonly
from app.store.db import meta_get
from app.sync.runner import run_sync
from app.sync.source import MySQLSource
from tests.conftest import count, last_sync_log, one, pending
from tests.fixtures import DOMESTIC, OVERSEAS, WARNING, FakeSource


def test_sync_writes_cache_and_meta(engine):
    r = run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING, daily_count_rows=1))
    assert r.status == "success" and r.rows_warning == 3
    assert count(engine, "daily_count", pathogen_code="influenza_a") == 1
    assert meta_get(engine, "as_of") == "2026-09-11"
    assert meta_get(engine, "last_sync_status") == "success"
    assert count(engine, "opinion_pathogen", pathogen_code="chikungunya") == 1
    row = one(engine, "opinion", doc_key=f"domestic:{DOMESTIC[0]['doc_id']}")
    assert (row.country_iso3, row.province_code) == ("CHN", "440000")


def test_dirty_rows_are_counted_not_fatal(engine):
    r = run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    assert r.skipped == 1  # 坏时间
    assert pending(engine, "pathogen", "unknown") == 1
    assert pending(engine, "country", "火星") == 1
    assert count(engine, "opinion") == len(DOMESTIC) + len(OVERSEAS) - 1


def test_failed_sync_keeps_previous_cache(engine):
    run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    before = count(engine, "opinion")
    r = run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING, fail_on="overseas"))
    assert r.status == "failed" and r.error
    assert count(engine, "opinion") == before
    assert last_sync_log(engine).status == "failed"
    assert meta_get(engine, "last_sync_status") == "failed"


def test_resync_replaces_rather_than_duplicates(engine):
    run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    assert count(engine, "opinion") == len(DOMESTIC) + len(OVERSEAS) - 1
    assert count(engine, "flu_warning") == 3
    assert pending(engine, "pathogen", "unknown") == 1


def test_mysql_source_only_issues_readonly_sql():
    executed = []

    class Cur:
        def execute(self, sql, *a):
            assert_readonly(sql)
            executed.append(sql)

        def fetchall(self): return []
        def fetchone(self): return (0,)
        def fetchall_unbuffered(self): return iter([])
        def __iter__(self): return iter([])
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def close(self): pass

    class Conn:
        def cursor(self, *a, **k): return Cur()
        def close(self): pass

    src = MySQLSource(Settings(sync_enabled=False), connect=lambda **kw: Conn())
    list(src.fetch_opinions("domestic"))
    list(src.fetch_opinions("overseas"))
    src.fetch_flu_warning()
    list(src.fetch_daily_count())
    src.count_daily_count()
    assert len(executed) >= 4
    assert all("volume_type = 'true'" in sql for sql in executed[-2:])


def test_future_dated_row_cannot_hijack_as_of(engine):
    from tests.fixtures import _row
    rows = DOMESTIC + [_row(9, "新冠", "中国大陆", "广东省", "2099-01-01 00:00:00"),
                       _row(10, "新冠", "中国大陆", "广东省", "1970-01-01 00:00:00")]
    r = run_sync(engine, FakeSource(rows, OVERSEAS, WARNING))
    assert r.skipped == 3  # 坏时间 + 未来 + 远古
    assert meta_get(engine, "as_of") == "2026-09-11"


def test_non_http_urls_are_dropped(engine):
    run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    assert one(engine, "opinion", doc_key=f"domestic:{DOMESTIC[1]['doc_id']}").url is None
    assert one(engine, "opinion", doc_key=f"domestic:{DOMESTIC[0]['doc_id']}").url.startswith("https://")


def test_concurrent_sync_is_skipped_and_cache_intact(engine):
    from app.sync.runner import sync_lock
    run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    before = count(engine, "opinion")
    with sync_lock(engine) as got:
        assert got
        r = run_sync(engine, FakeSource(DOMESTIC[:1], [], WARNING))
    assert r.status == "skipped"
    assert count(engine, "opinion") == before
    assert meta_get(engine, "last_sync_status") == "success"
