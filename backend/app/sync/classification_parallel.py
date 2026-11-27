import logging
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from datetime import datetime
from threading import Lock
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.dialects.sqlite import insert

from app.store.db import write_transaction
from app.store.schema import meta_kv, veracity_daily, veracity_day_state
from app.sync.classification import ClassificationSource
from app.sync.ssh import publication_connection

log = logging.getLogger(__name__)


def rebuild_publication(engine, settings, publication, fingerprint, normalizer, write_lock):
    from app.sync.veracity import _flush

    started = time.perf_counter()
    staging = "veracity_stage_" + uuid4().hex
    write_seconds = 0.0
    count = 0
    try:
        with write_lock, write_transaction(engine) as conn:
            conn.execute(text(f"CREATE TABLE {staging} AS SELECT * FROM veracity_daily WHERE 0"))
            conn.execute(text(f"CREATE UNIQUE INDEX ix_{staging} ON {staging}(stat_date, group_key)"))
        with publication_connection(settings) as client, client.open_sftp() as sftp:
            sftp.get_channel().settimeout(settings.publication_ssh_timeout)
            source = ClassificationSource(settings, sftp)
            source._days = {publication.day: publication}
            with closing(source.fetch_veracity_groups(publication.day, normalizer)) as batches:
                for groups in batches:
                    for group in groups:
                        group["stat_date"] = publication.day.isoformat()
                        count += group["sample_count"]
                    writing = time.perf_counter()
                    with write_lock:
                        _flush(engine, {group["group_key"]: group for group in groups}, staging)
                    write_seconds += time.perf_counter() - writing
            source.verify(publication)
        writing = time.perf_counter()
        state = {"stat_date": publication.day.isoformat(), "fingerprint": fingerprint,
                 "sample_count": count, "finished_at": datetime.now().isoformat(timespec="microseconds")}
        columns = list(veracity_daily.c.keys())
        with write_lock, write_transaction(engine) as conn:
            conn.execute(veracity_daily.delete().where(veracity_daily.c.stat_date == state["stat_date"]))
            conn.execute(veracity_daily.insert().from_select(columns, select(*(text(name) for name in columns))
                                                            .select_from(text(staging))))
            stmt = insert(veracity_day_state).values(**state)
            conn.execute(stmt.on_conflict_do_update(index_elements=["stat_date"], set_=state))
            stmt = insert(meta_kv).values(key="veracity_revision", value="1")
            conn.execute(stmt.on_conflict_do_update(index_elements=["key"],
                                                    set_={"value": text("CAST(value AS INTEGER) + 1")}))
        write_seconds += time.perf_counter() - writing
        total = time.perf_counter() - started
        metrics = {"day": state["stat_date"], "rows": count, **source.timings,
                   "write_seconds": write_seconds, "total_seconds": total, "rows_per_second": count / total}
        log.info("veracity performance %s", metrics)
        return metrics
    finally:
        try:
            with write_lock, write_transaction(engine) as conn:
                conn.execute(text(f"DROP TABLE IF EXISTS {staging}"))
        except Exception:
            log.exception("failed to drop veracity staging table %s", staging)


def run_classification_days(engine, source, published, states, fingerprint, normalizer, force, max_days):
    from app.sync.veracity import VeracityResult

    result = VeracityResult()
    pending = []
    for day in sorted(published, key=lambda day: (day.isoformat() not in source.retry_days, day)):
        if not force and day.isoformat() not in source.retry_days and states.get(day.isoformat()) == fingerprint + ":" + published[day].revision:
            result.days_skipped += 1
        else:
            pending.append(published[day])
    result.days_pending = len(pending)
    pending = iter(pending[:max_days] if max_days else pending)
    write_lock = Lock()
    with write_transaction(engine) as conn:
        names = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'veracity_stage_%'"))
        for name in list(names.scalars()):
            suffix = name.removeprefix("veracity_stage_")
            if len(suffix) == 32 and all(char in "0123456789abcdef" for char in suffix):
                conn.execute(text(f"DROP TABLE {name}"))
    with ThreadPoolExecutor(max_workers=source._settings.veracity_parallel_days,
                            thread_name_prefix="veracity-day") as executor:
        active = {}

        def submit():
            publication = next(pending, None)
            if publication is not None:
                future = executor.submit(rebuild_publication, engine, source._settings, publication,
                                         fingerprint + ":" + publication.revision, normalizer, write_lock)
                active[future] = publication

        for _ in range(source._settings.veracity_parallel_days):
            submit()
        while active:
            completed, _ = wait(active, timeout=1, return_when=FIRST_COMPLETED)
            if source._heartbeat:
                source._heartbeat()
            for future in completed:
                publication = active.pop(future)
                try:
                    metrics = future.result()
                    result.performance.append(metrics)
                    result.rows += metrics["rows"]
                    result.days_written += 1
                    result.days_pending -= 1
                except Exception as exc:
                    log.exception("veracity day=%s failed", publication.day)
                    result.status = "failed"
                    result.failed_day = result.failed_day or publication.day.isoformat()
                    result.failed_days.append(publication.day.isoformat())
                    result.error = result.error or f"{type(exc).__name__}: {exc}"
                submit()
    return result
