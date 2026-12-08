# -*- coding: utf-8 -*-
"""PV14 正式层压批锁 · 单一事实来源。

正式层压批禁回改试压：
- 正式席（lamin_batch + formal_chain_edge）只认正式档，回改试压同事务拒写；
- 回改意图沉旁路账册 trial_rollback_ledger（两轨影子试压票，只读历史）；
- 真空台等下游只读本模块给出的正式层压集合，禁止正式/试压两套读引用并行。
"""
from __future__ import annotations

from typing import Any

from db import connect, now_iso

FORMAL_STATUS = "正式"
TRIAL_STATUS = "试压"
REJECT_REASON = "正式层压批已挂签发链，禁止回改试压"
LEDGER_DISPOSITION_REJECTED = "拒绝"
EDGE_STATUS_ACTIVE = "正式链在挂"


def is_formal_batch(batch_no: str) -> bool:
    """正式链血缘边在挂即视为正式锁；与 lamin_batch 正式档同源。"""
    if not batch_no:
        return False
    with connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM formal_chain_edge WHERE batch_no=? LIMIT 1",
            (batch_no,),
        ).fetchone()
    return row is not None


def formal_batch_nos() -> set[str]:
    """真空台等下游唯一允许的读引用集合：正式层压集合。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT batch_no FROM formal_chain_edge WHERE edge_status=?",
            (EDGE_STATUS_ACTIVE,),
        ).fetchall()
    return {r["batch_no"] for r in rows}


def write_formal_edge(conn, batch_id: int, batch_no: str, actor: str) -> None:
    """升正同事务写正式链血缘边（主边批档与血缘边同写）。"""
    ts = now_iso()
    conn.execute(
        """
        INSERT INTO formal_chain_edge(batch_no, batch_id, edge_status, actor, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(batch_no) DO UPDATE SET edge_status=excluded.edge_status,
                                            updated_at=excluded.updated_at
        """,
        (batch_no, batch_id, EDGE_STATUS_ACTIVE, actor, ts, ts),
    )


def record_rollback_intent(conn, batch_id: int, batch_no: str, actor: str) -> None:
    """回改意图沉旁路账册（影子试压票），仅追加、永不回写正式席。"""
    conn.execute(
        """
        INSERT INTO trial_rollback_ledger(batch_no, batch_id, intended_status,
                                          disposition, reason, actor, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (batch_no, batch_id, TRIAL_STATUS, LEDGER_DISPOSITION_REJECTED,
         REJECT_REASON, actor or "system", now_iso()),
    )


def reject_if_rollback(old: dict[str, Any], new_status: str, actor: str) -> None:
    """命中正式锁则先把回改意图沉旁路账册（独立事务提交），再抛拒因。

    调用方随后在自己的事务里执行正式席 UPDATE；异常退出令该事务整体回滚，
    主边批档与血缘边零改，而影子票已落库——两轨双写、账实同源。
    争用双回改由 SQLite 写锁串行，两路各自走一遍本函数，各留一痕、各被拒。
    """
    if str(new_status or "") != TRIAL_STATUS:
        return
    batch_no = str(old.get("batch_no") or "")
    if not is_formal_batch(batch_no):
        return
    with connect() as conn:
        record_rollback_intent(conn, int(old["id"]), batch_no, actor)
        conn.commit()
    raise ValueError(REJECT_REASON)


def last_reject(batch_no: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM trial_rollback_ledger WHERE batch_no=? ORDER BY id DESC LIMIT 1",
            (batch_no,),
        ).fetchone()
    return dict(row) if row else None


def attempt_count(batch_no: str) -> int:
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM trial_rollback_ledger WHERE batch_no=?",
            (batch_no,),
        ).fetchone()["c"]


def batch_detail(batch_id: int) -> dict[str, Any]:
    """批详情正式锁视图：锁态、最近拒因、累计回改意图。"""
    with connect() as conn:
        row = conn.execute(
            "SELECT id, batch_no, status FROM lamin_batch WHERE id=?",
            (batch_id,),
        ).fetchone()
    if not row:
        return {"locked": False, "last_reject": "", "attempts": 0}
    batch_no = row["batch_no"]
    locked = is_formal_batch(batch_no)
    last = last_reject(batch_no)
    return {
        "batch_id": batch_id,
        "batch_no": batch_no,
        "status": row["status"],
        "locked": locked,
        "last_reject": (last or {}).get("reason", ""),
        "attempts": attempt_count(batch_no),
    }


def lock_board() -> dict[str, Any]:
    """三显正式锁的聚合数据：层压正式列表、试压候补区、真空依赖卡片。"""
    with connect() as conn:
        formal_rows = conn.execute(
            """
            SELECT b.id, b.batch_no, b.status, b.updated_at, e.edge_status
              FROM lamin_batch b
              JOIN formal_chain_edge e ON e.batch_no = b.batch_no
             ORDER BY b.id DESC
            """
        ).fetchall()
        trial_rows = conn.execute(
            "SELECT id, batch_no, status, updated_at FROM lamin_batch "
            "WHERE status=? ORDER BY id DESC",
            (TRIAL_STATUS,),
        ).fetchall()
        ledger_rows = conn.execute(
            "SELECT * FROM trial_rollback_ledger ORDER BY id DESC LIMIT 50"
        ).fetchall()
        vac_rows = conn.execute(
            "SELECT vac_no, batch_no, status FROM vacuum_segment ORDER BY id DESC LIMIT 200"
        ).fetchall()
    formal_nos = formal_batch_nos()
    vacuum_cards = []
    for v in vac_rows:
        v = dict(v)
        v["formal_locked"] = v["batch_no"] in formal_nos
        v["readable"] = v["batch_no"] in formal_nos
        vacuum_cards.append(v)
    return {
        "formal_batches": [dict(r) for r in formal_rows],
        "trial_bench": [dict(r) for r in trial_rows],
        "shadow_intents": [dict(r) for r in ledger_rows],
        "vacuum_dependencies": vacuum_cards,
        "formal_batch_nos": sorted(formal_nos),
    }
