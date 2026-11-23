from datetime import date

import pytest

from app.core.envelope import envelope
from app.core.readonly import ReadOnlyViolation, assert_readonly


def test_readonly_allows_select_show_describe():
    for sql in ["SELECT 1", "  select * from t", "SHOW TABLES", "DESCRIBE t", "desc t", "/* c */ SELECT 1", "SELECT 1;"]:
        assert_readonly(sql)


def test_readonly_rejects_writes_and_stacked():
    for sql in ["UPDATE t SET a=1", "insert into t values(1)", "DELETE FROM t", "DROP TABLE t",
                "SELECT 1; DROP TABLE t", "REPLACE INTO t VALUES (1)", "SELECT * FROM t INTO OUTFILE '/tmp/x'",
                "-- c\nUPDATE t SET a=1", "",
                "SELECT 1 /*! INTO OUTFILE '/tmp/x' */", "SELECT '#'; DROP TABLE t",
                "SELECT * FROM t FOR UPDATE", "SELECT * FROM t LOCK IN SHARE MODE", "SELECT * FROM t FOR SHARE"]:
        with pytest.raises(ReadOnlyViolation):
            assert_readonly(sql)


def test_envelope_shape():
    e = envelope([1], source="mock", as_of=date(2026, 9, 11))
    assert e == {"data": [1], "meta": {"source": "mock", "as_of": "2026-09-11", "note": None}}


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}
