import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future

from sqlalchemy import Engine, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import SQLAlchemyError

from app.store.db import write_transaction
from app.store.schema import query_result_cache

log = logging.getLogger(__name__)


class QueryCache:
    def __init__(self, ttl=300, limit=16, max_items=50000, engine: Engine | None = None, namespace: str = ""):
        self._engine = engine
        self._namespace = namespace
        self._ttl = ttl
        self._limit = limit
        self._max_items = max_items
        self._items = 0
        self._cache = OrderedDict()
        self._pending = {}
        self._lock = threading.RLock()

    def peek(self, key):
        with self._lock:
            entry = self._cache.get(key)
            if entry:
                return entry[1]
        if self._engine is not None:
            digest = hashlib.sha256(repr(key).encode()).hexdigest()
            table = query_result_cache.c
            try:
                with self._engine.connect() as conn:
                    payload = conn.execute(select(table.payload).where(
                        table.namespace == self._namespace, table.cache_key == digest)).scalar()
                if payload is not None:
                    return json.loads(payload)
            except (SQLAlchemyError, ValueError):
                log.warning("shared query cache read failed", exc_info=True)
        return None

    def get(self, key, load):
        with self._lock:
            entry = self._cache.get(key)
            if entry and time.monotonic() - entry[0] < self._ttl:
                self._cache.move_to_end(key)
                return entry[1]
            if entry:
                self._items -= entry[2]
                del self._cache[key]
            pending = self._pending.get(key)
            owner = pending is None
            if owner:
                pending = self._pending[key] = Future()
        if not owner:
            return pending.result()
        try:
            value = self._load(key, load)
            size = len(value) if isinstance(value, (list, tuple)) else 1
            with self._lock:
                if size <= self._max_items:
                    self._cache[key] = (time.monotonic(), value, size)
                    self._items += size
                    self._cache.move_to_end(key)
                    while len(self._cache) > self._limit or self._items > self._max_items:
                        self._items -= self._cache.popitem(last=False)[1][2]
            pending.set_result(value)
            return value
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            with self._lock:
                del self._pending[key]

    def _load(self, key, load):
        if self._engine is None:
            return load()
        digest = hashlib.sha256(repr(key).encode()).hexdigest()
        table = query_result_cache.c
        scope = (table.namespace == self._namespace, table.cache_key == digest)
        try:
            with self._engine.connect() as conn:
                payload = conn.execute(select(table.payload).where(
                    *scope, table.expires_at > time.time())).scalar()
            if payload is not None:
                return json.loads(payload)
        except (SQLAlchemyError, ValueError):
            log.warning("shared query cache read failed", exc_info=True)
        value = load()
        try:
            statement = insert(query_result_cache).values(
                namespace=self._namespace, cache_key=digest, expires_at=time.time() + self._ttl,
                payload=json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
            with write_transaction(self._engine) as conn:
                conn.execute(statement.on_conflict_do_update(
                    index_elements=["namespace", "cache_key"],
                    set_={"expires_at": statement.excluded.expires_at, "payload": statement.excluded.payload}))
                conn.execute(query_result_cache.delete().where(table.expires_at <= time.time()))
                overflow = select(table.cache_key).where(table.namespace == self._namespace).order_by(
                    table.expires_at.desc(), table.cache_key).offset(self._limit)
                conn.execute(query_result_cache.delete().where(
                    table.namespace == self._namespace, table.cache_key.in_(overflow)))
        except (SQLAlchemyError, TypeError, ValueError):
            log.warning("shared query cache write failed", exc_info=True)
        return value
