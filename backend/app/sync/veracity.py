import argparse
import hashlib
import json
import logging
import math
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable, Literal

from sqlalchemy import Engine, select, text
from sqlalchemy.dialects.sqlite import insert

from app.core.config import Settings
from app.dicts.repo import load_normalizer
from app.dicts.seed import SEEDS_DIR, seed_dicts
from app.store.db import init_schema, make_engine, write_transaction
from app.store.schema import (country_alias, ingest_job, meta_kv, pathogen, pathogen_alias, province_alias, veracity_daily,
                              veracity_day_state)
from app.sync.monitor import SyncMonitor
from app.sync.runner import sync_lock
from app.sync.source import VeracitySource

log = logging.getLogger(__name__)
RULE_VERSION = "news-sample-daily-v1"
STAGING = "veracity_daily_new"
SYMPTOMS = {
    "发热": ("发热", "发烧", "高烧"), "咳嗽": ("咳嗽",), "咽痛": ("咽痛", "嗓子疼", "喉咙痛"),
    "皮疹": ("皮疹", "红疹", "出疹"), "关节痛": ("关节痛", "关节疼"),
    "肌肉痛": ("肌肉痛", "肌肉酸痛", "浑身酸痛"), "腹泻": ("腹泻", "拉肚子"),
    "呕吐": ("呕吐",), "乏力": ("乏力", "疲劳"), "呼吸困难": ("呼吸困难", "气促"),
}


@dataclass
class VeracityResult:
    status: Literal["success", "failed", "skipped"] = "success"
    days_written: int = 0
    days_skipped: int = 0
    days_pending: int = 0
    rows: int = 0
    failed_day: str | None = None
    failed_days: list[str] = field(default_factory=list)
    error: str | None = None
    performance: list[dict] = field(default_factory=list)


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def veracity_fingerprint(engine: Engine, source: VeracitySource) -> str:
    dictionaries = {}
    with engine.connect() as conn:
        for table in (pathogen, pathogen_alias, country_alias, province_alias):
            dictionaries[table.name] = sorted(_json(dict(row._mapping)) for row in conn.execute(select(table)))
    value = (RULE_VERSION, source.news_identity(), dictionaries, SYMPTOMS)
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _group(row: dict, normalizer) -> dict:
    scope = row["scope"]
    if scope not in ("domestic", "overseas", "unknown"):
        raise ValueError("不支持的数据来源")
    iso, province = normalizer.region(row.get("country"), row.get("province") if scope != "overseas" else None)
    codes, _ = normalizer.pathogens(row.get("keyword"))
    label = row.get("classification_label")
    label = label if label in ("真", "假", "存疑") else "未分类"
    symptoms = []
    if label == "真" and scope == "domestic" and province:
        content = (row.get("headline") or "") + "\n" + (row.get("content") or "")
        symptoms = sorted(name for name, words in SYMPTOMS.items() if any(word in content for word in words))
    fields = {"scope": scope, "country_iso3": iso or "", "province_code": province or "",
              "source": (row.get("source") or "").strip(), "pathogens": _json(sorted(codes)),
              "label": label, "symptoms": _json(symptoms)}
    key = hashlib.sha256(_json(fields).encode()).hexdigest()
    score = row.get("classification_score")
    try:
        scored = score is not None and math.isfinite(float(score)) and 0 <= float(score) <= 1
    except (TypeError, ValueError, OverflowError):
        scored = False
    return {"group_key": key, **fields, "sample_count": 1, "scored_count": int(scored)}


def _flush(engine: Engine, groups: dict, staging: str = STAGING) -> None:
    if not groups:
        return
    columns = list(next(iter(groups.values())))
    sql = text(f"INSERT INTO {staging} ({', '.join(columns)}) "
               f"VALUES ({', '.join(':' + name for name in columns)}) "
               "ON CONFLICT(stat_date, group_key) DO UPDATE SET "
               "sample_count = sample_count + excluded.sample_count, "
               "scored_count = scored_count + excluded.scored_count")
    with write_transaction(engine) as conn:
        conn.execute(sql, list(groups.values()))


def _rebuild_day(engine: Engine, source: VeracitySource, day: date, fingerprint: str,
                 normalizer, batch_size: int, verify: Callable[[], None] | None = None) -> int:
    if verify:
        verify()
    with engine.begin() as conn:
        conn.execute(text(f"DELETE FROM {STAGING}"))
    groups = {}
    count = 0
    with closing(source.fetch_veracity_day(day)) as rows:
        for row in rows:
            item = _group(row, normalizer)
            item["stat_date"] = day.isoformat()
            existing = groups.get(item["group_key"])
            if existing:
                existing["sample_count"] += 1
                existing["scored_count"] += item["scored_count"]
            else:
                groups[item["group_key"]] = item
            count += 1
            if count % batch_size == 0:
                _flush(engine, groups)
                groups.clear()
    _flush(engine, groups)
    if verify:
        verify()
    columns = list(veracity_daily.c.keys())
    state = {"stat_date": day.isoformat(), "fingerprint": fingerprint, "sample_count": count,
             "finished_at": datetime.now().isoformat(timespec="seconds")}
    with engine.begin() as conn:
        conn.execute(veracity_daily.delete().where(veracity_daily.c.stat_date == day.isoformat()))
        conn.execute(veracity_daily.insert().from_select(columns, select(*(text(name) for name in columns))
                                                        .select_from(text(STAGING))))
        stmt = insert(veracity_day_state).values(**state)
        conn.execute(stmt.on_conflict_do_update(index_elements=["stat_date"], set_=state))
        stmt = insert(meta_kv).values(key="veracity_revision", value="1")
        conn.execute(stmt.on_conflict_do_update(index_elements=["key"],
                                                set_={"value": text("CAST(value AS INTEGER) + 1")}))
    return count


def run_veracity_sync(engine: Engine, source: VeracitySource, start: date | None = None,
                      end: date | None = None, force: bool = False, batch_size: int = 1000,
                      publications=None, max_days: int | None = None) -> VeracityResult:
    if (start is None) != (end is None) or (start and end and start > end):
        raise ValueError("开始和结束日期必须同时提供，且开始日期不能晚于结束日期")
    if not 1 <= batch_size <= 100000:
        raise ValueError("批次大小必须为 1 到 100000")
    if max_days is not None and max_days < 1:
        raise ValueError("每轮处理天数必须大于零")
    result = VeracityResult()
    with sync_lock(engine) as acquired:
        if not acquired:
            return VeracityResult(status="skipped", error="another sync is running")
        try:
            normalizer = load_normalizer(engine)
            fingerprint = veracity_fingerprint(engine, source)
            with engine.connect() as conn:
                states = {row.stat_date: row.fingerprint for row in conn.execute(select(veracity_day_state))}
            published = publications.list_published(start, end) if publications is not None else None
            if published is not None and hasattr(source, "fetch_veracity_groups"):
                from app.sync.classification_parallel import run_classification_days

                return run_classification_days(engine, source, published, states, fingerprint,
                                               normalizer, force, max_days)
            if published is None and start is None:
                bounds = source.news_date_bounds()
                dates = [date.fromisoformat(value) for value in states]
                if bounds:
                    dates.extend(bounds)
                if not dates:
                    return result
                start, end = min(dates), max(dates)
            with engine.begin() as conn:
                conn.execute(text(f"DROP TABLE IF EXISTS {STAGING}"))
                conn.execute(text(f"CREATE TABLE {STAGING} AS SELECT * FROM veracity_daily WHERE 0"))
                conn.execute(text(f"CREATE UNIQUE INDEX ix_veracity_stage_key ON {STAGING}(stat_date, group_key)"))
            days = sorted(published) if published is not None else (
                start + timedelta(days=offset) for offset in range((end - start).days + 1))
            cursor_key = "veracity_cursor:" + fingerprint
            if max_days is not None and published is not None:
                with engine.connect() as conn:
                    cursor = conn.execute(select(meta_kv.c.value).where(meta_kv.c.key == cursor_key)).scalar()
                if cursor:
                    days = [day for day in days if day.isoformat() > cursor] + [
                        day for day in days if day.isoformat() <= cursor]
                result.days_pending = sum(force or states.get(day.isoformat()) != fingerprint + ":" + published[day].revision
                                          for day in days)
            attempted = 0
            for day in days:
                publication = published[day] if published is not None else None
                expected = fingerprint + ":" + publication.revision if publication else fingerprint
                previous = states.get(day.isoformat(), "")
                unchanged = previous == expected if publication else previous.split(":", 1)[0] == fingerprint
                if not force and unchanged:
                    result.days_skipped += 1
                else:
                    if max_days is not None and attempted >= max_days:
                        break
                    attempted += 1
                    result.failed_day = result.failed_day or day.isoformat()
                    verify = (lambda: publications.verify(publication)) if publication else None
                    try:
                        count = _rebuild_day(engine, source, day, expected, normalizer, batch_size, verify)
                    except Exception as exc:
                        if published is None:
                            raise
                        log.exception("veracity day=%s failed", day)
                        result.status = "failed"
                        result.error = result.error or f"{type(exc).__name__}: {exc}"
                        continue
                    finally:
                        if max_days is not None and published is not None:
                            with engine.begin() as conn:
                                stmt = insert(meta_kv).values(key=cursor_key, value=day.isoformat())
                                conn.execute(stmt.on_conflict_do_update(index_elements=["key"],
                                                                        set_={"value": day.isoformat()}))
                    result.rows += count
                    result.days_written += 1
                    if result.days_pending:
                        result.days_pending -= 1
                    if result.status != "failed":
                        result.failed_day = None
                    log.info("veracity day=%s rows=%s", day, count)
        except Exception as exc:
            log.exception("veracity sync failed")
            result.status = "failed"
            result.error = f"{type(exc).__name__}: {exc}"
        finally:
            try:
                with engine.begin() as conn:
                    conn.execute(text(f"DROP TABLE IF EXISTS {STAGING}"))
            except Exception:
                log.exception("failed to drop veracity staging table")
    return result


def run_published_sync(engine: Engine, settings: Settings, start: date | None = None,
                       end: date | None = None, force: bool = False) -> VeracityResult:
    if settings.offline:
        return VeracityResult(status="skipped", error="offline mode")
    from app.sync.classification import ClassificationSource

    fingerprint = veracity_fingerprint(engine, ClassificationSource(settings))
    monitor = SyncMonitor(engine, "veracity", fingerprint)
    scan_key = "classification_scan:" + fingerprint
    try:
        from app.sync.ssh import publication_connection

        with publication_connection(settings) as client:
            with client.open_sftp() as sftp:
                sftp.get_channel().settimeout(settings.publication_ssh_timeout)
                with engine.connect() as conn:
                    completed = set(conn.execute(select(veracity_day_state.c.stat_date).where(
                        veracity_day_state.c.fingerprint.like(fingerprint + ":%"))).scalars())
                    scan_after = conn.execute(select(meta_kv.c.value).where(meta_kv.c.key == scan_key)).scalar()
                    retry_days = set()
                    jobs = conn.execute(select(ingest_job.c.details).where(
                        ingest_job.c.task == "veracity", ingest_job.c.identity == fingerprint).order_by(ingest_job.c.id))
                    for details in jobs.scalars():
                        details = json.loads(details)
                        retry_days.update(details.get("failed_days", []))
                        if details.get("failed_day"):
                            retry_days.add(details["failed_day"])
                        retry_days.difference_update(item["day"] for item in details.get("performance", []))
                source = ClassificationSource(settings, sftp, heartbeat=monitor.heartbeat,
                                              completed=None if force else completed, scan_after=scan_after,
                                              retry_days=retry_days)
                result = run_veracity_sync(engine, source, start, end, force,
                                          settings.veracity_batch_size, source, settings.veracity_sync_max_days)
                result.days_pending += source.unchecked_days
                if source.scan_after and result.status != "skipped":
                    with write_transaction(engine) as conn:
                        stmt = insert(meta_kv).values(key=scan_key, value=source.scan_after)
                        conn.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": source.scan_after}))
    except Exception as exc:
        log.exception("publication check failed")
        result = VeracityResult(status="failed", error=f"{type(exc).__name__}: {exc}")
    monitor.finish(result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="在本系统分批汇总远程分类 Parquet，只保存每日统计")
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--force", action="store_true", help="重算指定范围中已完成的日期")
    parser.add_argument("--published", action="store_true", help="兼容旧命令；现在始终按分类文件版本增量处理")
    args = parser.parse_args()
    if (args.start is None) != (args.end is None) or (args.start and args.start > args.end):
        parser.error("--start 和 --end 必须同时提供，且开始日期不能晚于结束日期")
    if args.force and args.start is None:
        parser.error("--force 必须提供日期范围，避免意外重算全部历史")
    settings = Settings()
    if settings.offline:
        parser.error("OFFLINE=true，不能读取远程分类文件；请先在 .env 或运行配置中关闭离线模式")
    logging.basicConfig(level=logging.INFO)
    engine = make_engine(settings.local_db_path)
    try:
        init_schema(engine)
        seed_dicts(engine, SEEDS_DIR)
        result = run_published_sync(engine, settings, args.start, args.end, args.force)
        print(result)
        return 0 if result.status == "success" else 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
