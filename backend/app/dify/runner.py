"""在 asyncio 后台任务里完整跑完一次对话，并缓存文件签名链接。"""

import asyncio
import time
from collections.abc import Callable

from sqlalchemy import Engine

from app.dify.client import DifyClient, DifyError
from app.dify.normalize import RunState
from app.dify.store import save_trace


class FileUrlCache:
    def __init__(self, ttl_s: float = 240):
        self.ttl_s = ttl_s
        self._items: dict[str, tuple[float, str, str]] = {}

    def put(self, file_id: str, url: str, filename: str = "", now: float | None = None) -> None:
        self._items[file_id] = (time.monotonic() if now is None else now, url, filename)

    def get(self, file_id: str, now: float | None = None) -> tuple[str, str] | None:
        item = self._items.get(file_id)
        if item is None:
            return None
        at, url, filename = item
        if (time.monotonic() if now is None else now) - at > self.ttl_s:
            del self._items[file_id]
            return None
        return url, filename

    def drop(self, file_id: str) -> None:
        self._items.pop(file_id, None)


async def run_chat(
    dify: DifyClient,
    engine: Engine,
    cache: FileUrlCache,
    query: str,
    conversation_id: str | None,
    emit: Callable[[str, dict], None],
) -> RunState:
    state = RunState(dify.origin, query)
    pushed: dict[str, tuple[str, str]] = {}

    def sync_cache() -> None:
        for fid, entry in state.signed_urls.items():
            if pushed.get(fid) != entry:
                pushed[fid] = entry
                cache.put(fid, *entry)

    def push(events: list[tuple[str, dict]]) -> None:
        sync_cache()
        for name, data in events:
            emit(name, data)

    try:
        try:
            async for raw in dify.stream_chat(query, conversation_id):
                push(state.feed(raw))
            if not state.done:
                push(state.fail("Dify 连接意外结束"))
        except DifyError as e:
            push(state.fail(f"Dify：{e.message}"))
        except asyncio.CancelledError:
            state.fail("服务中断，运行未完成")  # 无人监听，不必 emit；已结束则 fail 为空操作
            raise
    finally:
        if state.meta.get("message_id"):
            save_trace(engine, state.trace_record())
    return state


def start_chat(
    dify: DifyClient,
    engine: Engine,
    cache: FileUrlCache,
    tasks: set[asyncio.Task],
    query: str,
    conversation_id: str | None,
) -> asyncio.Queue:
    queue: asyncio.Queue = asyncio.Queue()  # 无界：put_nowait 永不阻塞，消费者离开也不影响运行

    async def job() -> None:
        try:
            await run_chat(dify, engine, cache, query, conversation_id, lambda n, d: queue.put_nowait((n, d)))
        finally:
            queue.put_nowait(None)
            tasks.discard(asyncio.current_task())  # 不等 done 回调，保证消费者看到结束时集合已清理

    task = asyncio.create_task(job())
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return queue
