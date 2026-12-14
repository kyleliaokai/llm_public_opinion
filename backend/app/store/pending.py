from datetime import date

from sqlalchemy import case, func, literal, select
from sqlalchemy.dialects.sqlite import insert

from app.store.schema import result_day_state, result_pending, result_pending_stage, result_pending_state


def prepared_pending_days(identity: str, dictionary: str | None = None):
    state = result_pending_state
    query = select(state.c.stat_date).join(result_day_state,
        (result_day_state.c.dataset == "daily_count")
        & (result_day_state.c.stat_date == state.c.stat_date)
        & (result_day_state.c.finished_at == state.c.finished_at)).where(
            state.c.identity == identity, result_day_state.c.identity == identity)
    if dictionary is not None:
        query = query.where(state.c.dictionary_version == dictionary)
    return query


def stage_pending(conn, build_id: str, items):
    rows = [{"build_id": build_id, **item} for item in items]
    if not rows:
        return
    stmt = insert(result_pending_stage)
    conn.execute(stmt.on_conflict_do_update(index_elements=["build_id", "kind", "alias_folded"], set_={
        "count": result_pending_stage.c.count + stmt.excluded.count,
        "scope": case((result_pending_stage.c.scope == stmt.excluded.scope, stmt.excluded.scope), else_="both"),
    }), rows)


def publish_pending(conn, stamp: str, build_id: str, identity: str, dictionary: str, finished: str):
    conn.execute(result_pending.delete().where(result_pending.c.stat_date == stamp))
    columns = [name for name in result_pending.c.keys() if name != "stat_date"]
    conn.execute(result_pending.insert().from_select(["stat_date", *columns], select(
        literal(stamp), *(result_pending_stage.c[name] for name in columns)).where(
            result_pending_stage.c.build_id == build_id)))
    state = {"stat_date": stamp, "identity": identity, "dictionary_version": dictionary, "finished_at": finished}
    stmt = insert(result_pending_state).values(**state)
    conn.execute(stmt.on_conflict_do_update(index_elements=["stat_date"], set_=state))


def query_pending(engine, identity: str, dictionary: str, start: date | None, end: date | None) -> dict:
    days = prepared_pending_days(identity)
    current = prepared_pending_days(identity, dictionary)
    if start and end:
        days = days.where(result_pending_state.c.stat_date >= start.isoformat(),
                          result_pending_state.c.stat_date <= end.isoformat())
        current = current.where(result_pending_state.c.stat_date >= start.isoformat(),
                                result_pending_state.c.stat_date <= end.isoformat())
    table = result_pending
    totals = select(table.c.kind, table.c.alias_folded, func.min(table.c.alias_raw).label("alias_raw"),
                    case((func.min(table.c.scope) == func.max(table.c.scope), func.min(table.c.scope)),
                         else_="both").label("scope"), func.sum(table.c.count).label("count")).where(
        table.c.stat_date.in_(days)).group_by(table.c.kind, table.c.alias_folded).subquery()
    with engine.connect() as conn:
        conn.exec_driver_sql("BEGIN")
        pending = [dict(row) for row in conn.execute(select(totals).order_by(
            totals.c.count.desc(), totals.c.kind, totals.c.alias_folded).limit(500)).mappings()]
        summary = conn.execute(select(func.count(), func.coalesce(func.sum(totals.c.count), 0)).select_from(totals)).one()
        completed = conn.execute(select(func.count()).select_from(current.subquery())).scalar_one()
    expected = (end - start).days + 1 if start and end else None
    return {"pending": pending, "pending_total": summary[0], "pending_occurrences": summary[1],
            "pending_coverage": {"completed_days": completed, "expected_days": expected,
                                 "complete": expected is not None and completed == expected}}
