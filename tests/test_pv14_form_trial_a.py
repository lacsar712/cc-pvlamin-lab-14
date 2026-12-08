# -*- coding: utf-8 -*-
"""PV14 甲侧（主边）复现：FORMAL-ROW-2 正式层压批偷回试压。

夹具事实：正式层压批已挂签发链（formal_chain_edge），有人把同号批回改成
试压，真空段会读到错档。正式批禁回改试压；回改意图同事务拒写，主边批档与
正式链血缘边零回改，拒因沉批详情，回改试压不涨。
"""
from __future__ import annotations

import pytest

from db import connect
from seed import seed_data
from services import batches_svc
from services.formal_lock import FORMAL_STATUS, TRIAL_STATUS, REJECT_REASON


def _make_batch(batch_no: str = "BATC-FORMAL-A") -> dict:
    return batches_svc.create_item(
        {"batch_no": batch_no, "layout_no": "LAYO-A", "stack_pcs": 12, "status": TRIAL_STATUS},
        "dispatcher",
    )


def _promote(item_id: int) -> dict:
    return batches_svc.update_status(item_id, FORMAL_STATUS, "dispatcher")


def _count(table: str, where: str, args: tuple) -> int:
    with connect() as conn:
        return conn.execute(f"SELECT COUNT(*) AS c FROM {table} WHERE {where}", args).fetchone()["c"]


def test_formal_batch_rollback_to_trial_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    batch = _make_batch()
    _promote(batch["id"])

    trial_before = _count("lamin_batch", "status=?", (TRIAL_STATUS,))
    edge_before = _count("formal_chain_edge", "batch_no=?", (batch["batch_no"],))

    with pytest.raises(ValueError) as ei:
        batches_svc.update_status(batch["id"], TRIAL_STATUS, "intruder")
    assert REJECT_REASON in str(ei.value)

    # 主边批档零回改：正式档未解
    fresh = batches_svc.get_item(batch["id"])
    assert fresh["status"] == FORMAL_STATUS
    # 回改试压不涨
    trial_after = _count("lamin_batch", "status=?", (TRIAL_STATUS,))
    assert trial_after == trial_before
    # 正式链血缘边零回改
    edge_after = _count("formal_chain_edge", "batch_no=?", (batch["batch_no"],))
    assert edge_after == edge_before == 1


def test_reject_reason_visible_in_batch_detail(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    batch = _make_batch("BATC-FORMAL-A2")
    _promote(batch["id"])

    with pytest.raises(ValueError):
        batches_svc.update_status(batch["id"], TRIAL_STATUS, "intruder")

    detail = batches_svc.formal_lock_detail(batch["id"])
    assert detail["locked"] is True
    assert detail["batch_no"] == "BATC-FORMAL-A2"
    assert REJECT_REASON in detail["last_reject"]
    assert detail["attempts"] == 1


def test_rollback_rejection_writes_shadow_intent_in_same_tx(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    batch = _make_batch("BATC-FORMAL-A3")
    _promote(batch["id"])

    with pytest.raises(ValueError):
        batches_svc.update_status(batch["id"], TRIAL_STATUS, "intruder")

    # 旁路账册留痕，但主边批席零改
    with connect() as conn:
        ledger = conn.execute(
            "SELECT * FROM trial_rollback_ledger WHERE batch_no=?",
            (batch["batch_no"],),
        ).fetchall()
    assert len(ledger) == 1
    row = dict(ledger[0])
    assert row["intended_status"] == TRIAL_STATUS
    assert row["disposition"] == "拒绝"
    assert row["actor"] == "intruder"
    assert REJECT_REASON in row["reason"]


def test_trial_promotion_and_other_formal_transitions_remain_open(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    batch = _make_batch("BATC-FORMAL-A4")
    promoted = _promote(batch["id"])
    assert promoted["status"] == FORMAL_STATUS
    # 升正同事务写血缘边
    assert _count("formal_chain_edge", "batch_no=?", (batch["batch_no"],)) == 1
    # 正式批的非回改流转不受锁影响
    moved = batches_svc.update_status(batch["id"], "已签发", "dispatcher")
    assert moved["status"] == "已签发"
    # 签发后依旧禁回试压，血缘边不动
    with pytest.raises(ValueError):
        batches_svc.update_status(batch["id"], TRIAL_STATUS, "intruder")
    assert _count("formal_chain_edge", "batch_no=?", (batch["batch_no"],)) == 1
