import logging
import multiprocessing
import time
from pathlib import Path

from app.providers.results import ResultSource
from app.store.db import make_engine
from app.sync.monitor import run_result_monitor
from app.sync.result_cache import run_result_counts
from app.sync.runner import sync_lock
from app.sync.veracity import run_published_sync

log = logging.getLogger(__name__)


def run_embedded_worker(settings, engine, stop):
    """Recheck wall-clock snapshot age after standby instead of sleeping an hour."""
    from app.embedded.build import build_snapshot, refresh_delay

    log.info('embedded scheduler started; checking freshness every 30 seconds')
    while not stop.is_set():
        try:
            remaining = refresh_delay(settings, engine)
            if remaining > 0:
                stop.wait(min(30, remaining))
                continue
            log.info('embedded snapshot due; starting complete refresh')
            result = build_snapshot(settings, engine, stop)
            if result is None:
                log.info('embedded build already owned by another process; recheck in 30 seconds')
            else:
                log.info('embedded refresh complete; next freshness check in 30 seconds')
            # Also bound the wait when another process owns the build lock.
            stop.wait(30)
        except InterruptedError:
            if stop.is_set():
                return
            log.exception('embedded refresh interrupted; retrying in 60 seconds')
            stop.wait(60)
        except Exception:
            log.exception('embedded refresh failed; keeping previous snapshot and retrying in 60 seconds')
            stop.wait(60)


def run_worker(settings, stop, task="monitor"):
    database = Path(settings.local_db_path)
    directory = database.parent / "logs" / database.name
    directory.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=str(directory / "worker.log"),
                        encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s", force=True)
    engine = make_engine(settings.local_db_path)
    source = ResultSource(settings, engine=engine,
                          read_timeout=(settings.result_count_timeout_seconds if task == "counts"
                                        else settings.mysql_read_timeout))
    try:
        with sync_lock(engine, "worker-" + task) as acquired:
            if not acquired:
                return
            if task == 'embedded':
                run_embedded_worker(settings, engine, stop)
                return
            while not stop.is_set():
                iteration_started = time.monotonic()
                delay = settings.sync_interval_minutes * 60
                try:
                    if task == "counts":
                        delay = settings.result_count_interval_minutes * 60
                        run_result_counts(engine, source, stop)
                    elif task == "veracity":
                        delay = settings.veracity_sync_interval_minutes * 60
                        result = run_published_sync(engine, settings)
                        continuing = result.status == "success" and result.days_written and result.days_pending
                        delay = 1 if continuing else delay
                        if result.status == "failed" and result.failed_days:
                            delay = min(delay, 30)
                    else:
                        result = run_result_monitor(engine, source, stop)
                        continuing = result.status == "success" and result.days_written and result.days_pending
                        delay = 1 if continuing else delay
                except Exception:
                    log.exception("%s worker failed", task)
                stop.wait(delay)
    finally:
        engine.dispose()


class BackgroundWorker:
    def __init__(self, settings):
        context = multiprocessing.get_context("spawn")
        self._stop = context.Event()
        tasks = ["monitor", "counts"] + (["veracity"] if settings.veracity_sync_enabled else [])
        if settings.query_engine == 'embedded':
            tasks = ['embedded']
        self._processes = [context.Process(target=run_worker, args=(settings, self._stop, task), daemon=True,
                                           name="opinion-" + task) for task in tasks]

    def start(self):
        for process in self._processes:
            process.start()

    def shutdown(self, wait=False):
        self._stop.set()
        deadline = time.monotonic() + 5
        for process in self._processes:
            process.join(timeout=max(0, deadline - time.monotonic()))
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
