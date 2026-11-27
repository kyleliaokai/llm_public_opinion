import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import Engine, select, text
from sqlalchemy.dialects.sqlite import insert

from app.store.db import write_transaction
from app.store.schema import ingest_job, meta_kv

log = logging.getLogger(__name__)
DETAILS = ("rows_domestic", "rows_overseas", "rows_warning", "rows_daily_count", "unmatched", "skipped",
           "days_written", "days_skipped", "days_pending", "rows", "failed_day", "failed_days", "estimated", "message", "performance")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class ResultMonitor:
    status: str = "running"
    rows_domestic: int | None = None
    rows_overseas: int | None = None
    rows_daily_count: int | None = None
    rows_warning: int | None = None
    estimated: bool = False
    days_written: int = 0
    days_pending: int = 0


def run_result_monitor(engine: Engine, source, stop=None) -> ResultMonitor:
    from app.dicts.repo import load_normalizer
    from app.sync.runner import _Pending, sync_lock

    result = ResultMonitor()
    with sync_lock(engine, "result-monitor") as acquired:
        if not acquired:
            result.status = "skipped"
            return result
        monitor = SyncMonitor(engine, "mysql", source.ingest_identity())
        try:
            if source._engine is not None:
                from app.sync.result_cache import refresh_result_days

                refresh_result_days(engine, source, monitor, result, stop)
            tables = source.table_status()
            for key in tables:
                setattr(result, "rows_" + key, tables[key]["rows"])
            snapshot = {"identity": source.ingest_identity(), "storage": "remote", "tables": tables,
                        "daily": [], "sources": {"domestic": [], "overseas": []}, "provinces": [], "countries": [],
                        "pending": [], "pending_total": 0, "pending_occurrences": 0, "generated_at": _now()}
            latest = max((tables[key]["latest"] for key in ("domestic", "overseas", "daily_count")
                          if tables[key]["latest"]), default=None)
            normalizer = load_normalizer(engine)
            count_table = tables["daily_count"]
            if source._engine is not None:
                from app.store.pending import query_pending

                start = date.fromisoformat(count_table["first"]) if count_table["first"] else None
                end = date.fromisoformat(count_table["latest"]) if count_table["latest"] else None
                snapshot.update(query_pending(engine, source.ingest_identity(), normalizer.version(), start, end))
            else:
                pending = _Pending()
                if count_table["first"] and count_table["latest"]:
                    start, end = date.fromisoformat(count_table["first"]), date.fromisoformat(count_table["latest"])
                    rows = source.daily_counts(start, end)
                    for row in rows:
                        country_raw, province_raw = row.get("country"), row.get("province_name")
                        iso, code = normalizer.region(country_raw, province_raw)
                        if country_raw and not iso:
                            pending.add("country", country_raw, row.get("scope") or "china")
                        if province_raw and not code:
                            pending.add("province", province_raw, row.get("scope") or "china")
                        _, missed = normalizer.pathogens(row.get("keyword"))
                        for word in missed:
                            pending.add("pathogen", word, row.get("scope") or "china")
                snapshot["pending"] = sorted(pending.items.values(), key=lambda item: (-item["count"], item["kind"], item["alias_folded"]))[:500]
                snapshot["pending_total"] = len(pending.items)
                snapshot["pending_occurrences"] = sum(item["count"] for item in pending.items.values())
            daily, provinces, countries = {}, {}, {}
            news_end = max((tables[key]["latest"] for key in ("domestic", "overseas") if tables[key]["latest"]), default=None)
            if news_end:
                for scope in ("domestic", "overseas"):
                    sources = {}
                    for row in source.news_distribution(scope, date.fromisoformat(news_end)):
                        amount = int(row["n"])
                        day = daily.setdefault(row["d"], {"d": row["d"], "dom": 0, "ovs": 0})
                        day["dom" if scope == "domestic" else "ovs"] += amount
                        name = row["source"] or "未知来源"
                        sources[name] = sources.get(name, 0) + amount
                        iso, code = normalizer.region(row["country"], row["province"] if scope == "domestic" else None)
                        if scope == "domestic" and code:
                            provinces[code] = provinces.get(code, 0) + amount
                        elif scope == "overseas" and iso:
                            countries[iso] = countries.get(iso, 0) + amount
                    snapshot["sources"][scope] = [{"name": name, "n": amount} for name, amount in
                                                   sorted(sources.items(), key=lambda item: (-item[1], item[0]))[:8]]
                    monitor.heartbeat()
            snapshot["daily"] = [daily[day] for day in sorted(daily)]
            for key, groups in (("provinces", provinces), ("countries", countries)):
                snapshot[key] = [{"code": code, "n": amount} for code, amount in
                                 sorted(groups.items(), key=lambda item: (-item[1], item[0]))]
            values = {"ingest_snapshot": json.dumps(snapshot, ensure_ascii=False), "last_sync_at": _now(),
                      "last_sync_status": "failed" if result.status == "failed" else "success"}
            if tables["daily_count"]["rows"] is not None:
                values["daily_count_rows"] = str(tables["daily_count"]["rows"])
            if latest:
                values["as_of"] = latest
            with write_transaction(engine) as conn:
                for key, value in values.items():
                    stmt = insert(meta_kv).values(key=key, value=value)
                    conn.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": value}))
            if result.status != "failed":
                result.status = "success"
        except Exception:
            result.status = "failed"
            log.exception("result table monitoring failed")
        monitor.finish(result)
    return result


class SyncMonitor:
    def __init__(self, engine: Engine, task: str, identity: str):
        self._engine, self._id, self._last_beat = engine, None, 0
        try:
            with write_transaction(engine) as conn:
                stamp = _now()
                result = conn.execute(ingest_job.insert().values(
                    task=task, identity=identity, started_at=stamp, heartbeat_at=stamp,
                    status="running", details="{}"))
                self._id = result.inserted_primary_key[0]
                keep = select(ingest_job.c.id).where(ingest_job.c.task == task).order_by(
                    ingest_job.c.id.desc()).limit(100)
                conn.execute(ingest_job.delete().where(ingest_job.c.task == task, ingest_job.c.id.not_in(keep)))
            self._last_beat = time.monotonic()
        except Exception:
            log.exception("failed to record sync start")

    def heartbeat(self) -> None:
        if self._id is None or time.monotonic() - self._last_beat < 30:
            return
        try:
            with write_transaction(self._engine) as conn:
                conn.execute(ingest_job.update().where(ingest_job.c.id == self._id).values(heartbeat_at=_now()))
            self._last_beat = time.monotonic()
        except Exception:
            log.exception("failed to record sync heartbeat")

    def finish(self, result) -> None:
        if self._id is None:
            return
        try:
            details = {key: value for key, value in asdict(result).items() if key in DETAILS}
            error = getattr(result, "error", None)
            if error:
                if error.startswith(("ValueError: Parquet", "ValueError: 分类", "ValueError: 没有匹配的分类规则", "TimeoutError: 单日分类统计")):
                    details["message"] = error.split(": ", 1)[-1]
                elif "database is locked" in error or "database table is locked" in error:
                    details["message"] = "本地统计写入繁忙，失败日期将优先重试"
                else:
                    details["message"] = "同步失败，请查看后台日志"
            with write_transaction(self._engine) as conn:
                stamp = _now()
                conn.execute(ingest_job.update().where(ingest_job.c.id == self._id).values(
                    finished_at=stamp, heartbeat_at=stamp, status=result.status,
                    details=json.dumps(details, ensure_ascii=False)))
        except Exception:
            log.exception("failed to record sync result")


def build_ingest_snapshot(engine: Engine, identity: str) -> dict:
    tables, sources = {}, {}
    with engine.connect() as conn:
        for scope in ("domestic", "overseas"):
            row = conn.execute(text("SELECT count(*) AS rows, max(pub_date) AS latest, "
                                    "count(DISTINCT pub_date) AS days FROM opinion_new WHERE scope=:scope"),
                               {"scope": scope}).mappings().one()
            tables[scope] = dict(row)
            sources[scope] = [dict(row) for row in conn.execute(text(
                "SELECT coalesce(source, '未知来源') AS name, count(*) AS n FROM opinion_new "
                "WHERE scope=:scope GROUP BY coalesce(source, '未知来源') ORDER BY n DESC, name LIMIT 8"),
                {"scope": scope}).mappings()]
        tables["daily_count"] = dict(conn.execute(text(
            "SELECT count(*) AS rows, max(stat_date) AS latest, count(DISTINCT stat_date) AS days "
            "FROM daily_count_new")).mappings().one())
        tables["warning"] = dict(conn.execute(text(
            "SELECT count(*) AS rows, max(coalesce(end_date, start_date)) AS latest, "
            "count(DISTINCT coalesce(start_date, cast(year AS TEXT) || '-W' || printf('%02d',week))) AS days "
            "FROM flu_warning_new")).mappings().one())
        latest = max((tables[scope]["latest"] for scope in sources if tables[scope]["latest"]), default=None)
        daily = []
        if latest:
            start = (date.fromisoformat(latest) - timedelta(days=119)).isoformat()
            daily = [dict(row) for row in conn.execute(text(
                "SELECT pub_date AS d, sum(scope='domestic') AS dom, sum(scope='overseas') AS ovs "
                "FROM opinion_new WHERE pub_date BETWEEN :start AND :end GROUP BY pub_date ORDER BY pub_date"),
                {"start": start, "end": latest}).mappings()]
        provinces = [dict(row) for row in conn.execute(text(
            "SELECT province_code AS code, count(*) AS n FROM opinion_new "
            "WHERE scope='domestic' AND province_code IS NOT NULL GROUP BY province_code ORDER BY n DESC, code"
        )).mappings()]
        countries = [dict(row) for row in conn.execute(text(
            "SELECT country_iso3 AS code, count(*) AS n FROM opinion_new "
            "WHERE scope='overseas' AND country_iso3 IS NOT NULL GROUP BY country_iso3 ORDER BY n DESC, code"
        )).mappings()]
    return {"identity": identity, "tables": tables, "daily": daily, "sources": sources,
            "provinces": provinces, "countries": countries}
