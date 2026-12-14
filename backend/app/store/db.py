import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import OperationalError

from app.store.schema import meta_kv, metadata, veracity_summary_index


def make_engine(path: str) -> Engine:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return eng


@contextmanager
def write_transaction(engine: Engine):
    with engine.connect() as conn:
        for attempt in range(3):
            try:
                conn.exec_driver_sql("BEGIN IMMEDIATE")
                break
            except OperationalError as exc:
                conn.rollback()
                code = getattr(exc.orig, "sqlite_errorcode", 0)
                if (code & 255) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or attempt == 2:
                    raise
                time.sleep(0.1 * (attempt + 1))
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def init_schema(engine: Engine) -> None:
    metadata.create_all(engine)
    veracity_summary_index.create(engine, checkfirst=True)


def meta_get(engine: Engine, key: str) -> str | None:
    with engine.connect() as c:
        return c.execute(select(meta_kv.c.value).where(meta_kv.c.key == key)).scalar()


def meta_set(engine: Engine, key: str, value: str) -> None:
    stmt = insert(meta_kv).values(key=key, value=value)
    with engine.begin() as c:
        c.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": value}))
