import asyncio
import hashlib
import json
import time

from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.store.results import query_publications
from app.store.schema import ingest_job, meta_kv
from app.sync.classification import ClassificationSource
from app.sync.source import MySQLSource


class PublicationEvents:
    def __init__(self, engine, settings):
        self._engine = engine
        self._identity = MySQLSource(settings).ingest_identity()
        identity = self._identity + ClassificationSource(settings).news_identity()
        self._identity_token = hashlib.sha256(identity.encode()).hexdigest()
        self._lock = asyncio.Lock()
        self._snapshot = None
        self._checked = 0.0

    def _read(self):
        snapshot = query_publications(self._engine, self._identity)
        snapshot["identity"] = self._identity_token
        with self._engine.connect() as conn:
            revision = conn.execute(select(meta_kv.c.value).where(meta_kv.c.key == "veracity_revision")).scalar()
            latest = select(func.max(ingest_job.c.id)).group_by(ingest_job.c.task)
            jobs = [tuple(row) for row in conn.execute(select(
                ingest_job.c.id, ingest_job.c.status, ingest_job.c.heartbeat_at).where(
                ingest_job.c.id.in_(latest)).order_by(ingest_job.c.id))]
        token = hashlib.sha256(json.dumps(jobs).encode()).hexdigest()[:12]
        snapshot["datasets"]["veracity"] = {"revision": int(revision or 0), "published_at": None}
        snapshot["datasets"]["ingest"] = {"revision": int(token, 16), "published_at": None}
        return snapshot

    async def snapshot(self):
        async with self._lock:
            if self._snapshot is None or time.monotonic() - self._checked >= 1:
                self._snapshot = await run_in_threadpool(self._read)
                self._checked = time.monotonic()
            return self._snapshot
