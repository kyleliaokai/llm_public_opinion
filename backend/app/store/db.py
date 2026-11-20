from pathlib import Path

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.dialects.sqlite import insert

from app.store.schema import meta_kv, metadata


def make_engine(path: str) -> Engine:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return eng


def init_schema(engine: Engine) -> None:
    metadata.create_all(engine)


def meta_get(engine: Engine, key: str) -> str | None:
    with engine.connect() as c:
        return c.execute(select(meta_kv.c.value).where(meta_kv.c.key == key)).scalar()


def meta_set(engine: Engine, key: str, value: str) -> None:
    stmt = insert(meta_kv).values(key=key, value=value)
    with engine.begin() as c:
        c.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": value}))
