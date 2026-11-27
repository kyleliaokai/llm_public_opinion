import threading
import time
from collections import OrderedDict
from concurrent.futures import Future


class QueryCache:
    def __init__(self, ttl=300, limit=16, max_items=50000):
        self._ttl = ttl
        self._limit = limit
        self._max_items = max_items
        self._items = 0
        self._cache = OrderedDict()
        self._pending = {}
        self._lock = threading.RLock()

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
            value = load()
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
