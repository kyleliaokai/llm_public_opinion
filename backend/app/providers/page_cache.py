"""Persistent read-through cache for database-backed dashboard responses."""
import asyncio
import base64
import hashlib
import json
import logging
import time
from datetime import datetime, timezone, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response, StreamingResponse

from app.dicts.repo import load_normalizer
from app.embedded.store import identity
from app.store.db import write_transaction
from app.store.schema import query_result_cache

log = logging.getLogger(__name__)
NAMESPACE = 'dashboard-read-through-v1'


class PageQueryCache:
    # Bound both individual payloads and total disk use. Large responses still
    # stream normally, without being truncated or turned into partial results.
    MAX_RESPONSE = 16 * 1024 * 1024
    MAX_BYTES = 128 * 1024 * 1024
    MAX_ENTRIES = 128

    def __init__(self, settings, engine):
        self.settings, self.engine = settings, engine
        self.source_identity = identity(settings)
        self._locks = [asyncio.Lock() for _ in range(64)]

    def _key(self, request, version):
        today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
        key = (self.source_identity, self.settings.mysql_user,
               load_normalizer(self.engine).version(), version,
               str(self.settings.as_of_override), self.settings.offline, today,
               request.url.path, [(name, request.query_params.getlist(name))
                                  for name in sorted(request.query_params)])
        if request.url.path == '/api/veracity/samples':
            key += ('balanced-samples-v1',)
        elif request.url.path == '/api/ingest/status':
            key += ('news-monitoring-v1',)
        return hashlib.sha256(repr(key).encode()).hexdigest()

    def _read(self, key):
        table = query_result_cache.c
        try:
            with self.engine.connect() as conn:
                raw = conn.execute(select(table.payload).where(
                    table.namespace == NAMESPACE, table.cache_key == key,
                    table.expires_at > time.time())).scalar()
            if raw is not None:
                saved = json.loads(raw)
                return base64.b64decode(saved['body']), saved['content_type']
        except (SQLAlchemyError, ValueError, KeyError, TypeError):
            log.warning('Dashboard cache read failed; querying provider', exc_info=True)
        return None

    def _write(self, key, body, content_type, ttl):
        table = query_result_cache.c
        payload = json.dumps({'body': base64.b64encode(body).decode('ascii'),
                              'content_type': content_type})
        try:
            statement = insert(query_result_cache).values(namespace=NAMESPACE, cache_key=key,
                expires_at=time.time() + ttl, payload=payload)
            with write_transaction(self.engine) as conn:
                conn.execute(statement.on_conflict_do_update(index_elements=['namespace', 'cache_key'],
                    set_={'expires_at': statement.excluded.expires_at, 'payload': statement.excluded.payload}))
                conn.execute(query_result_cache.delete().where(
                    table.namespace == NAMESPACE, table.expires_at <= time.time()))
                entries = conn.execute(select(table.cache_key, func.length(table.payload)).where(
                    table.namespace == NAMESPACE).order_by(table.expires_at.desc(), table.cache_key)).all()
                total, evict = 0, []
                for index, (cache_key, length) in enumerate(entries):
                    total += length
                    if index >= self.MAX_ENTRIES or total > self.MAX_BYTES:
                        evict.append(cache_key)
                if evict:
                    conn.execute(query_result_cache.delete().where(
                        table.namespace == NAMESPACE, table.cache_key.in_(evict)))
        except SQLAlchemyError:
            log.warning('Dashboard cache write failed; returning provider result', exc_info=True)

    async def respond(self, request, call_next, version):
        if request.method != 'GET' or self.settings.offline:
            return await call_next(request)
        key = await run_in_threadpool(self._key, request, version)
        # Striped locks bound memory and combine simultaneous identical misses.
        async with self._locks[int(key[:8], 16) % len(self._locks)]:
            saved = await run_in_threadpool(self._read, key)
            if saved is not None:
                body, content_type = saved
                return Response(body, headers={'content-type': content_type, 'x-query-cache': 'hit'})
            response = await call_next(request)
            content_type = response.headers.get('content-type', '')
            if response.status_code != 200 or not content_type.startswith('application/json'):
                return response
            chunks, size = [], 0
            async for chunk in response.body_iterator:
                chunks.append(chunk)
                size += len(chunk)
                if size > self.MAX_RESPONSE:
                    async def replay():
                        for part in chunks:
                            yield part
                        async for part in response.body_iterator:
                            yield part
                    return StreamingResponse(replay(), status_code=200, headers=dict(response.headers),
                                             background=response.background)
            body = b''.join(chunks)
            # Monitoring state stays fresh; data results survive restarts for an hour.
            ttl = 30 if request.url.path == '/api/ingest/status' else 3600
            await run_in_threadpool(self._write, key, body, content_type, ttl)
            headers = dict(response.headers)
            headers['x-query-cache'] = 'miss'
            return Response(body, status_code=200, headers=headers, background=response.background)
