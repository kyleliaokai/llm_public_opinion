import json
import hashlib
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from app.dicts.repo import load_normalizer
from app.dicts.volume_keywords import DICTIONARY_VERSION
from app.sync.source import MySQLSource

CURRENT = ContextVar('analytical_snapshot', default=None)
FORMAT = 2


def identity(settings):
    value = (FORMAT, MySQLSource(settings).ingest_identity(), settings.mysql_doubtful_daily_count_table,
             settings.mysql_publication_table, settings.mysql_volume_warning_table, DICTIONARY_VERSION)
    return hashlib.sha256(repr(value).encode()).hexdigest()


def options():
    return {'memory_limit': '512MB', 'threads': 2, 'preserve_insertion_order': False,
            'max_temp_directory_size': '2GB'}


class Snapshot:
    def __init__(self, db, manifest):
        self.db, self.manifest = db, manifest
        self._slots = threading.BoundedSemaphore(2)

    def query(self, sql, params=()):
        # A cursor has its own query state, including when ingestion fans out into threads.
        with self._slots, self.db.cursor() as cursor:
            result = cursor.execute(sql, params)
            names = [item[0] for item in result.description]
            return [dict(zip(names, row)) for row in result.fetchall()]

    def meta(self):
        stamp = self.manifest['source_snapshot_at']
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).total_seconds()
        return {'snapshot_id': self.manifest['id'], 'snapshot_at': stamp,
                'published_at': self.manifest['published_at'], 'refresh_minutes': 60,
                'delayed': age > 4500}


class SnapshotStore:
    def __init__(self, settings, engine):
        self.settings, self.engine = settings, engine
        self.root = Path(settings.embedded_directory)
        self._slots = threading.BoundedSemaphore(2)

    @contextmanager
    def pin(self):
        import duckdb
        # Bound total active analytical requests; each reader can use two DuckDB threads.
        if not self._slots.acquire(timeout=30):
            raise HTTPException(503, '统计查询繁忙，请稍后重试')
        db = None
        try:
            for attempt in range(2):
                try:
                    info = json.loads((self.root / 'current.json').read_text(encoding='utf-8'))
                    filename = info['file']
                    if (Path(filename).name != filename or not filename.endswith('.duckdb')
                            or info['format'] != FORMAT or info['identity'] != identity(self.settings)):
                        raise ValueError('Snapshot identity or format mismatch')
                    if info['dictionary_version'] != load_normalizer(self.engine).version():
                        raise HTTPException(503, '统计字典已更新，等待完整数据副本重新构建')
                    age = (datetime.now(timezone.utc) - datetime.fromisoformat(info['source_snapshot_at'])).total_seconds()
                    # A complete older snapshot stays usable while the next one builds.
                    # Retain its original timestamp and delayed metadata; never pretend it is fresh.
                    if age < -60:
                        raise ValueError('Snapshot timestamp is in the future')
                    path = self.root / filename
                    if not path.is_file():
                        raise FileNotFoundError(path)
                    db = duckdb.connect(str(path), read_only=True, config=options())
                    break
                except FileNotFoundError:
                    if attempt:
                        raise HTTPException(503, '完整统计副本尚未就绪，后台正在构建') from None
                except (KeyError, ValueError, json.JSONDecodeError):
                    raise HTTPException(503, '统计副本校验失败，请检查后台同步') from None
            snapshot = Snapshot(db, info)
            token = CURRENT.set(snapshot)
            try:
                yield snapshot
            finally:
                CURRENT.reset(token)
        finally:
            if db is not None:
                db.close()
            self._slots.release()


def current():
    snapshot = CURRENT.get()
    if snapshot is None:
        raise RuntimeError('Analytical query requires a pinned snapshot')
    return snapshot
