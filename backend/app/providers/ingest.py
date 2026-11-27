import json
from datetime import datetime

from sqlalchemy import Engine, func, or_, select

from app.core.config import Settings
from app.dicts.repo import list_countries, list_pathogens, list_provinces
from app.store.results import query_result_versions
from app.store.schema import ingest_job, meta_kv, veracity_day_state
from app.sync.classification import ClassificationSource
from app.sync.monitor import DETAILS
from app.sync.source import MySQLSource
from app.sync.veracity import SYMPTOMS, veracity_fingerprint


def _age(stamp: str) -> float:
    parsed = datetime.fromisoformat(stamp)
    return (datetime.now().astimezone() - parsed.astimezone()).total_seconds()


def _state(jobs: list[dict], enabled: bool, offline: bool, interval: int) -> dict:
    job = next((row for row in jobs if row["status"] != "skipped"), None)
    if job and job["status"] == "running":
        if _age(job["heartbeat_at"]) > 300:
            return {"status": "late", "label": "状态待确认（心跳延迟）"}
        return {"status": "ok", "label": "同步中"}
    if job and job["status"] == "failed":
        return {"status": "late", "label": "最近同步失败"}
    if offline:
        return {"status": "todo", "label": "离线模式"}
    if not enabled:
        return {"status": "todo", "label": "自动同步关闭"}
    if not job:
        return {"status": "todo", "label": "等待同步记录"}
    if _age(job["finished_at"]) > interval * 180:
        return {"status": "late", "label": "同步延迟"}
    if job.get("days_pending", 0):
        return {"status": "late", "label": "历史数据分批补齐中"}
    return {"status": "ok", "label": "最近同步成功"}


def _snapshot(conn, identity: str) -> dict:
    raw = conn.execute(select(meta_kv.c.value).where(meta_kv.c.key == "ingest_snapshot")).scalar()
    snapshot = json.loads(raw) if raw else {}
    return snapshot if snapshot.get("identity") == identity else {}


def query_ingest(engine: Engine, settings: Settings, log_limit: int, source=None) -> dict:
    identity = MySQLSource(settings).ingest_identity()
    fingerprint = veracity_fingerprint(engine, ClassificationSource(settings))
    tasks, logs, latest_jobs = {}, [], []
    with engine.connect() as conn:
        snapshot = _snapshot(conn, identity)
        for task, key, enabled, interval in (
            ("mysql", identity, settings.sync_enabled, settings.sync_interval_minutes),
            ("veracity", fingerprint, settings.sync_enabled and settings.veracity_sync_enabled,
             settings.veracity_sync_interval_minutes),
        ):
            jobs = []
            for row in conn.execute(select(ingest_job).where(
                ingest_job.c.task == task, ingest_job.c.identity == key).order_by(ingest_job.c.id.desc()).limit(100)):
                item = {name: getattr(row, name) for name in (
                    "id", "task", "started_at", "heartbeat_at", "finished_at", "status")}
                item.update({name: value for name, value in json.loads(row.details).items() if name in DETAILS})
                item["message"] = item.get("message") or ("请查看后台日志" if row.status == "failed" else "")
                if row.status == "running" and _age(row.heartbeat_at) > 300:
                    item["message"] = "心跳延迟，运行状态待确认"
                jobs.append(item)
            tasks[task] = _state(jobs, enabled, settings.offline, interval)
            latest = next((job for job in jobs if job["status"] != "skipped"), None)
            if latest:
                latest_jobs.append(latest)
                tasks[task].update({"updated_at": latest["finished_at"] or latest["started_at"],
                                    "message": latest["message"], "status_code": latest["status"]})
            logs.extend(jobs[:log_limit])
        state = veracity_day_state
        summary = conn.execute(select(func.count().label("days"), func.sum(state.c.sample_count).label("rows"),
                                      func.max(state.c.stat_date).label("latest"),
                                      func.max(state.c.finished_at).label("updated_at")).where(or_(
            state.c.fingerprint == fingerprint, state.c.fingerprint.startswith(fingerprint + ":")))).mappings().one()
    current = source.table_status() if source is not None else snapshot.get("tables", {})
    tables = []
    for key, name, database, table in (
        ("domestic", "国内新闻样本", settings.mysql_database, settings.mysql_domestic_table),
        ("overseas", "国外新闻样本", settings.mysql_database, settings.mysql_overseas_table),
        ("daily_count", "天级声量", settings.mysql_database, settings.mysql_daily_count_table),
        ("warning", "预警预测", settings.mysql_warning_database, settings.mysql_warning_table),
    ):
        counts = current.get(key, {"rows": None, "latest": None, "days": None})
        state = tasks["mysql"]
        if counts.get("count_status") == "failed":
            state = {"status": "late", "label": "最近计数失败"}
        tables.append({"key": key, "name": name, "table": database + "." + table, **counts, **state})
    tables.append({"key": "veracity", "name": "真伪已更新数据", "table": "classification.parquet → veracity_day_state",
                   **tasks["veracity"], **dict(summary)})
    coverage = {}
    for key, dictionary, field in (("provinces", list_provinces(engine), "code"),
                                   ("countries", list_countries(engine), "iso3")):
        names = {row[field]: row["name_zh"] for row in dictionary}
        coverage[key] = [{**row, "name": names.get(row["code"], row["code"])} for row in snapshot.get(key, [])]
    pinned = {job["id"] for job in latest_jobs}
    remaining = sorted((job for job in logs if job["id"] not in pinned), key=lambda row: row["id"], reverse=True)
    visible_logs = sorted(latest_jobs, key=lambda row: row["id"], reverse=True) + remaining[:max(0, log_limit - len(latest_jobs))]
    return {"tables": tables, "tasks": tasks, "snapshot_at": snapshot.get("generated_at"),
            "partitions": query_result_versions(engine, identity)["datasets"],
            "direct": False,
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "daily": snapshot.get("daily", []), "sources": snapshot.get("sources", {"domestic": [], "overseas": []}),
            **coverage, "logs": visible_logs[:log_limit],
            "config": {"offline": settings.offline, "sync_enabled": settings.sync_enabled,
                       "veracity_sync_enabled": settings.veracity_sync_enabled,
                       "sync_interval_minutes": settings.sync_interval_minutes,
                       "veracity_sync_interval_minutes": settings.veracity_sync_interval_minutes,
                       "refresh_seconds": settings.ingest_refresh_seconds}}


def query_dictionaries(engine: Engine, settings: Settings, limit: int) -> dict:
    with engine.connect() as conn:
        snapshot = _snapshot(conn, MySQLSource(settings).ingest_identity())
    return {"pending": snapshot.get("pending", [])[:limit], "pending_total": snapshot.get("pending_total", 0),
            "pending_occurrences": snapshot.get("pending_occurrences", 0),
            "pending_coverage": snapshot.get("pending_coverage"),
            "pathogens": list_pathogens(engine, enabled_only=False), "countries": list_countries(engine),
            "symptoms": [{"name": name, "aliases": list(aliases)} for name, aliases in SYMPTOMS.items()],
            "readonly": True}
