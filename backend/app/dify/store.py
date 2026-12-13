"""智能体执行过程的存储（独立 SQLite 文件）。"""

import json

from sqlalchemy import Column, Engine, Float, Integer, MetaData, String, Table, Text, delete, select
from sqlalchemy.dialects.sqlite import insert

from app.store.db import make_engine

agent_metadata = MetaData()

agent_trace = Table(
    "agent_trace",
    agent_metadata,
    Column("message_id", String, primary_key=True),
    Column("conversation_id", String, index=True),
    Column("workflow_run_id", String),
    Column("query", Text),
    Column("status", String),
    Column("elapsed_s", Float),
    Column("total_tokens", Integer),
    Column("nodes_json", Text),
    Column("created_at", String),
)


def make_agent_engine(path: str) -> Engine:
    eng = make_engine(path)
    agent_metadata.create_all(eng)
    return eng


def save_trace(engine: Engine, rec: dict) -> None:
    values = {
        "message_id": rec["message_id"],
        "conversation_id": rec.get("conversation_id"),
        "workflow_run_id": rec.get("workflow_run_id"),
        "query": rec.get("query"),
        "status": rec.get("status"),
        "elapsed_s": rec.get("elapsed_s"),
        "total_tokens": rec.get("total_tokens"),
        "nodes_json": json.dumps(rec.get("nodes") or [], ensure_ascii=False),
        "created_at": rec.get("created_at"),
    }
    stmt = insert(agent_trace).values(**values)
    update = {k: v for k, v in values.items() if k != "message_id"}
    with engine.begin() as c:
        c.execute(stmt.on_conflict_do_update(index_elements=["message_id"], set_=update))


def load_traces(engine: Engine, message_ids: list[str]) -> dict[str, dict]:
    if not message_ids:
        return {}
    with engine.connect() as c:
        rows = c.execute(select(agent_trace).where(agent_trace.c.message_id.in_(message_ids))).mappings().all()
    out = {}
    for r in rows:
        rec = dict(r)
        rec["nodes"] = json.loads(rec.pop("nodes_json") or "[]")
        out[rec["message_id"]] = rec
    return out


def first_queries(engine: Engine, conversation_ids: list[str]) -> dict[str, str]:
    if not conversation_ids:
        return {}
    with engine.connect() as c:
        rows = c.execute(
            select(agent_trace.c.conversation_id, agent_trace.c.query)
            .where(agent_trace.c.conversation_id.in_(conversation_ids))
            .order_by(agent_trace.c.created_at.desc())
        ).all()
    # 按 created_at 倒序遍历，后写入的覆盖先写入的，最终留下最早的一条
    return {cid: q for cid, q in rows}


def delete_traces(engine: Engine, conversation_id: str) -> None:
    with engine.begin() as c:
        c.execute(delete(agent_trace).where(agent_trace.c.conversation_id == conversation_id))
