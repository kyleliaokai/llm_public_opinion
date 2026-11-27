import json
import logging
from datetime import date, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from app.dicts.repo import load_normalizer
from app.store.db import write_transaction
from app.store.pending import prepared_pending_days, publish_pending, stage_pending
from app.store.results import FORMAT_VERSION, publish_version
from app.store.schema import (meta_kv, result_daily, result_day_state, result_partition, result_partition_stage,
                              result_pending, result_pending_stage, result_pending_state, result_volume, result_volume_stage)
from app.sync.monitor import _now
from app.sync.runner import _Pending, sync_lock

log = logging.getLogger(__name__)
DATASETS = ("daily_count", "domestic", "overseas", "warning")


def save_table(engine, source, dataset: str, values: dict):
    key = "result_table:" + dataset
    with write_transaction(engine) as conn:
        raw = conn.execute(select(meta_kv.c.value).where(meta_kv.c.key == key)).scalar()
        saved = json.loads(raw) if raw else {}
        if saved.get("identity") != source.ingest_identity():
            saved = {"identity": source.ingest_identity(), "rows": None, "estimated": False,
                     "first": None, "latest": None, "days": None}
        saved.update(values)
        value = json.dumps(saved, ensure_ascii=False)
        stmt = insert(meta_kv).values(key=key, value=value)
        conn.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": value}))


def run_result_counts(engine, source, stop=None):
    with sync_lock(engine, "result-counts") as acquired:
        if not acquired:
            return
        for dataset in DATASETS:
            if stop is not None and stop.is_set():
                break
            try:
                amount = source.exact_count(dataset)
                save_table(engine, source, dataset, {"rows": amount, "estimated": False,
                                                    "updated_at": _now(), "count_status": "success"})
            except Exception:
                save_table(engine, source, dataset, {"count_status": "failed"})
                log.exception("result count failed: %s", dataset)


def refresh_day(engine, source, dataset: str, day: date, heartbeat, stop=None, reuse_cached=False):
    with sync_lock(engine, "result-" + dataset) as acquired:
        if not acquired:
            return False
        return _refresh_day(engine, source, dataset, day, heartbeat, stop, reuse_cached)


def _refresh_day(engine, source, dataset: str, day: date, heartbeat, stop=None, reuse_cached=False):
    stamp = day.isoformat()
    build_id = uuid4().hex
    stage = result_partition_stage
    condition = stage.c.build_id == build_id
    with write_transaction(engine) as conn:
        conn.execute(stage.delete().where(stage.c.dataset == dataset))
        if dataset == "daily_count":
            conn.execute(result_volume_stage.delete())
            conn.execute(result_pending_stage.delete())
    batch, volumes = [], []
    pending = _Pending()
    normalizer = load_normalizer(engine) if dataset == "daily_count" else None
    count = 0
    try:
        if reuse_cached:
            with engine.connect() as conn:
                identity = conn.execute(select(result_day_state.c.identity).where(
                    result_day_state.c.dataset == dataset, result_day_state.c.stat_date == stamp)).scalar()
            if identity != source.ingest_identity():
                return False
        rows = source.cached_rows(dataset, day, day) if reuse_cached else source.iter_day(dataset, day)
        for index, row in enumerate(rows):
            if stop is not None and stop.is_set():
                return False
            if normalizer is not None:
                country_raw, province_raw = (row.get("country") or "").strip(), (row.get("province_name") or "").strip()
                iso, code = normalizer.region(country_raw, province_raw)
                codes, missed = normalizer.pathogens(row.get("keyword"))
                scope = row.get("scope") or "china"
                if row.get("country") and not iso:
                    pending.add("country", row["country"], scope)
                if province_raw and not code:
                    pending.add("province", province_raw, scope)
                for word in missed:
                    pending.add("pathogen", word, scope)
                row = {**row, "country_iso3": iso, "province_code": code, "province_name": province_raw or None,
                       "pathogen_code": codes[0] if len(codes) == 1 and not missed else None}
                volume = {column.name: row.get(column.name) for column in result_volume.columns}
                volume.update(stat_date=stamp, group_key=str(index), build_id=build_id)
                if volume["opinion_count"] is not None:
                    volume["opinion_count"] = int(volume["opinion_count"])
                volumes.append(volume)
            batch.append({"dataset": dataset, "stat_date": stamp, "build_id": build_id, "group_key": str(index),
                          "payload": json.dumps(row, ensure_ascii=False, default=str)})
            count += 1
            if len(batch) >= source._settings.result_batch_size:
                _write_batch(engine, batch, volumes, pending, build_id)
                heartbeat()
        _write_batch(engine, batch, volumes, pending, build_id)
        if stop is not None and stop.is_set():
            return False
        with write_transaction(engine) as conn:
            conn.execute(result_daily.delete().where(result_daily.c.dataset == dataset, result_daily.c.stat_date == stamp))
            columns = list(result_daily.c.keys())
            conn.execute(result_daily.insert().from_select(columns, select(*(stage.c[name] for name in columns)).where(condition)))
            if dataset == "daily_count":
                conn.execute(result_volume.delete().where(result_volume.c.stat_date == stamp))
                columns = list(result_volume.c.keys())
                conn.execute(result_volume.insert().from_select(columns, select(
                    *(result_volume_stage.c[name] for name in columns)).where(result_volume_stage.c.build_id == build_id)))
            revision, finished = publish_version(conn, dataset, source.ingest_identity())
            if normalizer is not None:
                publish_pending(conn, stamp, build_id, source.ingest_identity(), normalizer.version(), finished)
            state = {"dataset": dataset, "stat_date": stamp, "identity": source.ingest_identity(), "finished_at": finished}
            stmt = insert(result_day_state).values(**state)
            conn.execute(stmt.on_conflict_do_update(index_elements=["dataset", "stat_date"], set_=state))
            state.update(format_version=FORMAT_VERSION, dictionary_version=normalizer.version() if normalizer else "",
                         revision=revision, row_count=count)
            stmt = insert(result_partition).values(**state)
            conn.execute(stmt.on_conflict_do_update(index_elements=["dataset", "stat_date"], set_=state))
    finally:
        with write_transaction(engine) as conn:
            conn.execute(stage.delete().where(condition))
            conn.execute(result_volume_stage.delete().where(result_volume_stage.c.build_id == build_id))
            conn.execute(result_pending_stage.delete().where(result_pending_stage.c.build_id == build_id))
    heartbeat()
    return True


def _write_batch(engine, batch, volumes, pending, build_id):
    if not batch:
        return
    with write_transaction(engine) as conn:
        conn.execute(result_partition_stage.insert(), batch)
        if volumes:
            conn.execute(result_volume_stage.insert(), volumes)
        stage_pending(conn, build_id, pending.items.values())
    pending.items.clear()
    batch.clear()
    volumes.clear()


def select_days(start: date, end: date, completed: dict, limit: int):
    days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    missing = [day for day in days if day.isoformat() not in completed]
    selected = days[-2:]
    older = sorted((day for day in days[:-2] if day.isoformat() in completed),
                   key=lambda day: (completed[day.isoformat()], day))
    if older and (limit > 3 or not missing):
        selected += older[:1]
    for day in missing + older:
        if len(selected) >= limit:
            break
        if day not in selected:
            selected.append(day)
    pending = len(set(missing) - set(selected))
    return selected, pending


def refresh_result_days(engine, source, monitor, result, stop=None):
    for dataset in DATASETS:
        if stop is not None and stop.is_set():
            return
        try:
            refresh_dataset(engine, source, dataset, monitor, result, stop)
        except Exception:
            result.status = "failed"
            log.exception("result dataset refresh failed: %s", dataset)


def refresh_dataset(engine, source, dataset, monitor, result, stop=None):
    bounds = source.date_bounds(dataset)
    save_table(engine, source, dataset, {**bounds, "bounds_at": _now()})
    if dataset == "warning":
        return
    start = date.fromisoformat(bounds["first"]) if bounds["first"] else None
    end = date.fromisoformat(bounds["latest"]) if bounds["latest"] else None
    if dataset != "daily_count" and start and end:
        start = max(start, end - timedelta(days=119))
    with sync_lock(engine, "result-" + dataset) as acquired:
        if not acquired:
            result.days_pending += 1
            return
        with write_transaction(engine) as conn:
            removed = 0
            for table in (result_daily, result_day_state, result_partition):
                outside = ((table.c.stat_date < start.isoformat()) | (table.c.stat_date > end.isoformat())
                           if start and end else True)
                removed += conn.execute(table.delete().where(table.c.dataset == dataset, outside)).rowcount
            if dataset == "daily_count":
                outside = ((result_volume.c.stat_date < start.isoformat()) | (result_volume.c.stat_date > end.isoformat())
                           if start and end else True)
                removed += conn.execute(result_volume.delete().where(outside)).rowcount
                for table in (result_pending, result_pending_state):
                    outside = ((table.c.stat_date < start.isoformat()) | (table.c.stat_date > end.isoformat())
                               if start and end else True)
                    removed += conn.execute(table.delete().where(outside)).rowcount
            if removed:
                publish_version(conn, dataset, source.ingest_identity())
            completed = dict(conn.execute(select(result_day_state.c.stat_date, result_day_state.c.finished_at).where(
                result_day_state.c.dataset == dataset, result_day_state.c.identity == source.ingest_identity())).all())
            partitions = {row.stat_date: row for row in conn.execute(select(result_partition).where(
                result_partition.c.dataset == dataset, result_partition.c.identity == source.ingest_identity()))}
    cached_days = set(completed)
    dictionary = load_normalizer(engine).version() if dataset == "daily_count" else ""
    completed = {day: finished for day, finished in completed.items() if day in partitions
                 and partitions[day].format_version == FORMAT_VERSION
                 and partitions[day].dictionary_version == dictionary
                 and partitions[day].finished_at == finished}
    if dataset == "daily_count":
        with engine.connect() as conn:
            prepared = set(conn.execute(prepared_pending_days(source.ingest_identity(), dictionary)).scalars())
        completed = {day: finished for day, finished in completed.items() if day in prepared}
    if not start or not end:
        return
    days, pending = select_days(start, end, completed, source._settings.result_sync_max_days)
    result.days_pending += pending
    for day in days:
        try:
            migrate = day.isoformat() in cached_days and day.isoformat() not in completed and day < end - timedelta(days=1)
            if not refresh_day(engine, source, dataset, day, monitor.heartbeat, stop, reuse_cached=migrate):
                result.days_pending += 1
                return
            result.days_written += 1
        except Exception:
            result.days_pending += 1
            result.status = "failed"
            log.exception("result day refresh failed: %s %s", dataset, day)
