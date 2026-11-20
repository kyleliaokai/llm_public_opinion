from app.core.config import Settings
from app.core.readonly import assert_readonly
from app.store.db import meta_get
from app.sync.runner import run_sync
from app.sync.source import MySQLSource
from tests.conftest import count, last_sync_log, one, pending
from tests.fixtures import DOMESTIC, OVERSEAS, WARNING, FakeSource


def test_sync_writes_cache_and_meta(engine):
    r = run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    assert r.status == "success" and r.rows_warning == 3
    assert meta_get(engine, "as_of") == "2026-09-11"
    assert meta_get(engine, "last_sync_status") == "success"
    assert count(engine, "opinion_pathogen", pathogen_code="chikungunya") == 1
    row = one(engine, "opinion", doc_key=f"domestic:{DOMESTIC[0]['doc_id']}")
    assert (row.country_iso3, row.province_code) == ("CHN", "440000")


def test_dirty_rows_are_counted_not_fatal(engine):
    r = run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    assert r.skipped == 1  # 坏时间
    assert pending(engine, "pathogen", "sars") == 1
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
    assert pending(engine, "pathogen", "sars") == 1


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
    src.count_daily_count()
    assert len(executed) >= 4
