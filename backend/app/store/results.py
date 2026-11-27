import json
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from app.store.schema import meta_kv, result_day_state, result_partition, result_version

FORMAT_VERSION = 1
DATASETS = ("daily_count", "domestic", "overseas")


def publish_version(conn, dataset: str, identity: str) -> tuple[int, str]:
    stamp = datetime.now().astimezone().isoformat(timespec="microseconds")
    stmt = insert(result_version).values(dataset=dataset, identity=identity, revision=1, published_at=stamp)
    revision = conn.execute(stmt.on_conflict_do_update(index_elements=["dataset"], set_={
        "identity": identity, "revision": result_version.c.revision + 1, "published_at": stamp,
    }).returning(result_version.c.revision)).scalar_one()
    return revision, stamp


def prepared_days(identity: str):
    return select(result_partition.c.stat_date).join(result_day_state,
        (result_partition.c.dataset == result_day_state.c.dataset)
        & (result_partition.c.stat_date == result_day_state.c.stat_date)
        & (result_partition.c.finished_at == result_day_state.c.finished_at)).where(
            result_partition.c.dataset == "daily_count", result_partition.c.identity == identity,
            result_day_state.c.identity == identity, result_partition.c.format_version == FORMAT_VERSION)


def query_publications(engine, identity: str) -> dict:
    with engine.connect() as conn:
        versions = {row.dataset: row for row in conn.execute(select(result_version).where(
            result_version.c.identity == identity, result_version.c.dataset.in_(DATASETS)))}
    return {"identity": identity, "datasets": {
        dataset: {"revision": versions[dataset].revision if dataset in versions else 0,
                  "published_at": versions[dataset].published_at if dataset in versions else None}
        for dataset in DATASETS}}


def query_result_versions(engine, identity: str) -> dict:
    with engine.connect() as conn:
        conn.exec_driver_sql("BEGIN")
        versions = {row.dataset: row for row in conn.execute(select(result_version).where(
            result_version.c.identity == identity))}
        completed = {row.dataset: row.days for row in conn.execute(select(
            result_day_state.c.dataset, func.count().label("days")).where(
                result_day_state.c.identity == identity).group_by(result_day_state.c.dataset))}
        prepared = conn.execute(select(func.count()).select_from(prepared_days(identity).subquery())).scalar_one()
        tables = {}
        for row in conn.execute(select(meta_kv).where(meta_kv.c.key.in_("result_table:" + name for name in DATASETS))):
            values = json.loads(row.value)
            if values.get("identity") == identity:
                tables[row.key.removeprefix("result_table:")] = values
    out = {}
    for dataset in DATASETS:
        row = versions.get(dataset)
        bounds = tables.get(dataset, {})
        expected = None
        if bounds.get("first") and bounds.get("latest"):
            expected = (date.fromisoformat(bounds["latest"]) - date.fromisoformat(bounds["first"])).days + 1
            if dataset != "daily_count":
                expected = min(expected, 120)
        days = completed.get(dataset, 0)
        out[dataset] = {"revision": row.revision if row else 0, "published_at": row.published_at if row else None,
                        "completed_days": days, "expected_days": expected,
                        "prepared_days": prepared if dataset == "daily_count" else None,
                        "complete": expected is not None and days == expected}
    return {"identity": identity, "datasets": out}
