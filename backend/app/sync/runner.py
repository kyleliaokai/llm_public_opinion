"""Full read-only sync of the RDS tables into the local SQLite cache.

Rows are streamed into staging tables first; only when everything has been
fetched successfully are the live tables replaced inside one short
transaction. A failure at any point leaves the previous cache untouched.
"""
import errno
import json
import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from heapq import nsmallest
from pathlib import Path
from typing import Iterator, Literal

if os.name == "nt":
    import msvcrt
else:
    import fcntl

from sqlalchemy import Engine, func, select, text
from sqlalchemy.dialects.sqlite import insert

from app.dicts.normalize import fold
from app.dicts.repo import load_normalizer
from app.store.schema import alias_pending, flu_warning, meta_kv, opinion, sync_log
from app.sync.monitor import SyncMonitor, build_ingest_snapshot
from app.sync.source import OpinionSource

log = logging.getLogger(__name__)

BATCH = 2000
CONTENT_MAX = 2000
EARLIEST_YEAR = 2000  # anything older is a parse/entry error, not a post
URL_SCHEMES = ("http://", "https://")
STAGING = {"opinion": "opinion_new", "opinion_pathogen": "opinion_pathogen_new",
           "flu_warning": "flu_warning_new", "daily_count": "daily_count_new"}


@dataclass
class SyncResult:
    status: Literal["success", "failed", "skipped"]
    rows_domestic: int = 0
    rows_overseas: int = 0
    rows_warning: int = 0
    rows_daily_count: int = 0
    unmatched: int = 0
    skipped: int = 0
    error: str | None = None


@contextmanager
def sync_lock(engine: Engine, name: str = "sync") -> Iterator[bool]:
    """Process-wide, non-blocking lock next to the SQLite file.

    Yields True when acquired. A second sync (CLI, another uvicorn worker,
    or an overlapping scheduler run) gets False and must not touch the cache.
    """
    database = Path(engine.url.database)
    directory = database.parent / "locks" / database.name
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            if os.name == "nt":
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if not isinstance(exc, BlockingIOError) and not (os.name == "nt" and exc.errno == errno.EACCES):
                raise
            yield False
            return
        try:
            yield True
        finally:
            if os.name == "nt":
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _safe_url(u) -> str | None:
    u = _clean(u)
    return u if u and u.lower().startswith(URL_SCHEMES) else None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _parse_time(raw) -> datetime | None:
    if isinstance(raw, datetime):
        return raw
    if not raw:
        return None
    s = str(raw).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:19] if "%H" in fmt else s[:10], fmt)
        except ValueError:
            continue
    return None


def _clean(s) -> str | None:
    if s is None:
        return None
    s = str(s).strip()
    return s or None


def _as_text(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.isoformat(sep=" ") if isinstance(v, datetime) else v.isoformat()
    return str(v)


def _create_staging(engine: Engine) -> None:
    with engine.begin() as c:
        for live, stage in STAGING.items():
            c.execute(text(f"DROP TABLE IF EXISTS {stage}"))
            c.execute(text(f"CREATE TABLE {stage} AS SELECT * FROM {live} WHERE 0"))


def _drop_staging(engine: Engine) -> None:
    with engine.begin() as c:
        for stage in STAGING.values():
            c.execute(text(f"DROP TABLE IF EXISTS {stage}"))


def _insert_many(engine: Engine, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    cols = list(rows[0].keys())
    sql = text(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})")
    with engine.begin() as c:
        c.execute(sql, rows)


class _Pending:
    def __init__(self):
        self.items: dict[tuple[str, str], dict] = {}

    def add(self, kind: str, raw: str, scope: str):
        key = (kind, fold(raw))
        item = self.items.get(key)
        if item is None:
            self.items[key] = {"kind": kind, "alias_folded": key[1], "alias_raw": raw, "scope": scope, "count": 1}
        else:
            item["count"] += 1
            if item["scope"] != scope:
                item["scope"] = "both"


def run_sync(engine: Engine, source: OpinionSource) -> SyncResult:
    identity = getattr(source, "ingest_identity", lambda: "")()
    with sync_lock(engine) as acquired:
        if not acquired:
            log.warning("another sync is running; skipped")
            with engine.begin() as c:
                c.execute(sync_log.insert().values(started_at=_now(), finished_at=_now(), status="skipped",
                                                   error="another sync is running"))
            result = SyncResult(status="skipped", error="another sync is running")
            SyncMonitor(engine, "mysql", identity).finish(result)
            return result
        monitor = SyncMonitor(engine, "mysql", identity)
        result = _run_sync(engine, source, monitor, identity)
        monitor.finish(result)
        return result


def _run_sync(engine: Engine, source: OpinionSource, monitor: SyncMonitor, identity: str) -> SyncResult:
    started = _now()
    latest_ok = date.today() + timedelta(days=1)
    result = SyncResult(status="success")
    pending = _Pending()
    try:
        normalizer = load_normalizer(engine)
        _create_staging(engine)
        seen: set[str] = set()
        max_date: str | None = None

        for scope in ("domestic", "overseas"):
            op_rows: list[dict] = []
            link_rows: list[dict] = []
            n = 0
            for r in source.fetch_opinions(scope):
                ts = _parse_time(r.get("pub_time"))
                if ts is None or ts.year < EARLIEST_YEAR or ts.date() > latest_ok:
                    result.skipped += 1
                    continue
                doc_key = f"{scope}:{r.get('doc_id') or r.get('_id') or r.get('id')}"
                if doc_key in seen:
                    continue
                seen.add(doc_key)

                country_raw = _clean(r.get("country"))
                province_raw = _clean(r.get("province")) if scope == "domestic" else None
                iso, pcode = normalizer.region(country_raw, province_raw)
                if country_raw and iso is None:
                    pending.add("country", country_raw, scope)
                if province_raw and pcode is None:
                    pending.add("province", province_raw, scope)
                codes, missed = normalizer.pathogens(r.get("keyword"))
                for w in missed:
                    pending.add("pathogen", w, scope)

                content = (_clean(r.get("content")) or "")[:CONTENT_MAX]
                pub_date = ts.date().isoformat()
                max_date = pub_date if max_date is None or pub_date > max_date else max_date
                op_rows.append({
                    "doc_key": doc_key, "scope": scope, "doc_id": _clean(r.get("doc_id")),
                    "headline": _clean(r.get("headline")), "content": content,
                    "summary": _clean(r.get("summry")) or content[:120],
                    "source": _clean(r.get("source")), "pub_type": _clean(r.get("pub_type")),
                    "pub_time": ts.isoformat(sep=" "), "pub_date": pub_date,
                    "country_iso3": iso, "province_code": pcode, "city": _clean(r.get("city")),
                    "url": _safe_url(r.get("doc_url")), "like_cnt": r.get("like_cnt"),
                    "forward_cnt": r.get("forward_cnt"), "reply_cnt": r.get("reply_cnt"),
                    "view_cnt": r.get("view_cnt"),
                })
                link_rows.extend({"doc_key": doc_key, "pathogen_code": c} for c in codes)
                n += 1
                if len(op_rows) >= BATCH:
                    monitor.heartbeat()
                    _insert_many(engine, STAGING["opinion"], op_rows)
                    _insert_many(engine, STAGING["opinion_pathogen"], link_rows)
                    op_rows, link_rows = [], []
            _insert_many(engine, STAGING["opinion"], op_rows)
            _insert_many(engine, STAGING["opinion_pathogen"], link_rows)
            setattr(result, f"rows_{scope}", n)

        warn_rows = []
        for w in source.fetch_flu_warning():
            monitor.heartbeat()
            row = {k: w.get(k) for k in flu_warning.c.keys()}
            for k in ("start_date", "end_date", "forecast_origin_date"):
                row[k] = _as_text(row[k])
            sm = row.get("source_metadata")
            row["source_metadata"] = sm if isinstance(sm, str) or sm is None else json.dumps(sm, ensure_ascii=False)
            warn_rows.append(row)
        _insert_many(engine, STAGING["flu_warning"], warn_rows)
        result.rows_warning = len(warn_rows)
        daily_rows = 0
        count_rows = []
        for r in source.fetch_daily_count():
            daily_rows += 1
            ts = _parse_time(r.get("stat_date"))
            amount = r.get("opinion_count")
            if (ts is None or ts.year < EARLIEST_YEAR or ts.date() > latest_ok
                    or not isinstance(amount, int) or amount < 0):
                result.skipped += 1
                continue
            scope = _clean(r.get("scope"))
            country_raw, province_raw = _clean(r.get("country")), _clean(r.get("province_name"))
            iso, pcode = normalizer.region(country_raw, province_raw)
            if country_raw and iso is None:
                pending.add("country", country_raw, scope)
            if province_raw and pcode is None:
                pending.add("province", province_raw, scope)
            codes, missed = normalizer.pathogens(r.get("keyword"))
            for word in missed:
                pending.add("pathogen", word, scope)
            stat_date = ts.date().isoformat()
            max_date = stat_date if max_date is None or stat_date > max_date else max_date
            count_rows.append({
                "id": r["id"], "stat_date": stat_date, "scope": scope, "keyword": _clean(r.get("keyword")),
                "province_name": province_raw, "country": country_raw,
                "pathogen_code": codes[0] if len(codes) == 1 and not missed else None,
                "country_iso3": iso, "province_code": pcode, "opinion_count": amount,
            })
            result.rows_daily_count += 1
            if len(count_rows) >= BATCH:
                monitor.heartbeat()
                _insert_many(engine, STAGING["daily_count"], count_rows)
                count_rows = []
        _insert_many(engine, STAGING["daily_count"], count_rows)
        result.unmatched = len(pending.items)

        snapshot = build_ingest_snapshot(engine, identity)
        snapshot["pending"] = nsmallest(500, pending.items.values(),
                                       key=lambda item: (-item["count"], item["kind"], item["alias_folded"]))
        snapshot["pending_total"] = len(pending.items)
        snapshot["pending_occurrences"] = sum(item["count"] for item in pending.items.values())
        finished = _now()
        snapshot["generated_at"] = finished
        with engine.begin() as c:
            for live, stage in STAGING.items():
                c.execute(text(f"DELETE FROM {live}"))
                c.execute(text(f"INSERT INTO {live} SELECT * FROM {stage}"))
            for item in pending.items.values():
                stmt = insert(alias_pending).values(**item, first_seen=finished, last_seen=finished)
                c.execute(stmt.on_conflict_do_update(
                    index_elements=["kind", "alias_folded"],
                    set_={"count": item["count"], "last_seen": finished, "scope": item["scope"]}))
            meta = {"last_sync_at": finished, "last_sync_status": "success", "daily_count_rows": str(daily_rows)}
            meta["ingest_snapshot"] = json.dumps(snapshot, ensure_ascii=False)
            if max_date:
                meta["as_of"] = max_date
            else:
                c.execute(meta_kv.delete().where(meta_kv.c.key == "as_of"))
            for k, v in meta.items():
                c.execute(insert(meta_kv).values(key=k, value=v)
                          .on_conflict_do_update(index_elements=["key"], set_={"value": v}))
            c.execute(sync_log.insert().values(
                started_at=started, finished_at=finished, status="success",
                rows_domestic=result.rows_domestic, rows_overseas=result.rows_overseas,
                rows_warning=result.rows_warning, unmatched=result.unmatched, skipped=result.skipped))
    except Exception as exc:  # noqa: BLE001 - a failed sync must never take the service down
        log.exception("sync failed")
        result.status = "failed"
        result.error = f"{type(exc).__name__}: {exc}"
        with engine.begin() as c:
            c.execute(insert(meta_kv).values(key="last_sync_status", value="failed")
                      .on_conflict_do_update(index_elements=["key"], set_={"value": "failed"}))
            c.execute(sync_log.insert().values(
                started_at=started, finished_at=_now(), status="failed",
                rows_domestic=result.rows_domestic, rows_overseas=result.rows_overseas,
                rows_warning=result.rows_warning, unmatched=len(pending.items), skipped=result.skipped,
                error=result.error))
    finally:
        try:
            _drop_staging(engine)
        except Exception:  # noqa: BLE001
            log.exception("failed to drop staging tables")
    return result


def cache_is_empty(engine: Engine) -> bool:
    with engine.connect() as c:
        return c.execute(select(func.count()).select_from(opinion)).scalar() == 0

