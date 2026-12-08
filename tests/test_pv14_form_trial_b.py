# -*- coding: utf-8 -*-
"""PV14 乙侧复现：真空依赖误标试压批可抽真空（假绿）。

夹具事实：乙侧回改意图沉旁路账册（双写两轨影子试压票），正式层压批席零改；
升正后真空仍改读正式层压集合，试压意图沉只读历史。禁止正式与试压两套读引用
并行。失败测：乙真空依赖误标试压批可抽真空假绿。
"""
from __future__ import annotations

import pytest

from db import connect
from seed import seed_data
from services import batches_svc, vacuums_svc
from services.formal_lock import FORMAL_STATUS, TRIAL_STATUS, REJECT_REASON


def _formal_batch(batch_no: str) -> dict:
    batch = batches_svc.create_item(
        {"batch_no": batch_no, "layout_no": "LAYO-B", "stack_pcs": 10, "status": TRIAL_STATUS},
        "dispatcher",
    )
    return batches_svc.update_status(batch["id"], FORMAL_STATUS, "dispatcher")


def test_rollback_intent_only_touches_shadow_ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    batch = _formal_batch("BATC-FORMAL-B")

    with pytest.raises(ValueError):
        batches_svc.update_status(batch["id"], TRIAL_STATUS, "side-b")

    # 两轨：正式席零改；影子试压票只沉旁路账册
    assert batches_svc.get_item(batch["id"])["status"] == FORMAL_STATUS
    with connect() as conn:
        shadow_rows = conn.execute(
            "SELECT * FROM trial_rollback_ledger WHERE batch_no=? ORDER BY id",
            (batch["batch_no"],),
        ).fetchall()
    assert len(shadow_rows) == 1
    assert dict(shadow_rows[0])["disposition"] == "拒绝"


def test_vacuum_dependency_reads_formal_set_only_no_false_green(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    locked = _formal_batch("BATC-FORMAL-B2")
    # 一个从未升正的真试压批
    trial = batches_svc.create_item(
        {"batch_no": "BATC-TRIAL-B", "layout_no": "LAYO-B", "stack_pcs": 4, "status": TRIAL_STATUS},
        "dispatcher",
    )
    # 对正式批发起被拒回改，留下影子试压票
    with pytest.raises(ValueError):
        batches_svc.update_status(locked["id"], TRIAL_STATUS, "side-b")

    dep = vacuums_svc.batch_dependency(locked["batch_no"])
    # 正式锁同显，真空台只认正式层压集合
    assert dep["formal_locked"] is True
    assert dep["readable"] is True
    assert dep["source"] == "formal"

    # 真试压批不可抽真空：不得假绿
    bad = vacuums_svc.batch_dependency(trial["batch_no"])
    assert bad["readable"] is False
    assert bad["formal_locked"] is False
    assert "试压" in "|".join(bad["blockers"])

    # 影子票绝不能成为真空读引用：同一正式批即便有影子试压票，判定仍来自正式档
    assert vacuums_svc.batch_dependency(locked["batch_no"])["source"] == "formal"


def test_vacuum_create_rejects_non_formal_batch(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    trial = batches_svc.create_item(
        {"batch_no": "BATC-TRIAL-B2", "layout_no": "LAYO-B", "stack_pcs": 4, "status": TRIAL_STATUS},
        "dispatcher",
    )
    with pytest.raises(ValueError) as ei:
        vacuums_svc.create_item(
            {"vac_no": "VAC-B1", "batch_no": trial["batch_no"], "mbar": 2.0, "status": "待开"},
            "dispatcher",
        )
    assert "正式" in str(ei.value)


def test_dual_write_shadow_and_formal_edge_are_cross_checkable(tmp_path, monkeypatch):
    """正式档与试压影子跨表双写联查：账实同源（同 batch_no），且各自只写一轨。"""
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    batch = _formal_batch("BATC-FORMAL-B3")
    with pytest.raises(ValueError):
        batches_svc.update_status(batch["id"], TRIAL_STATUS, "side-b")

    with connect() as conn:
        joined = conn.execute(
            """
            SELECT b.batch_no AS bno, b.status AS bstatus, e.batch_no AS eno, l.batch_no AS lno,
                   l.disposition AS ldisp
              FROM lamin_batch b
              LEFT JOIN formal_chain_edge e ON e.batch_no = b.batch_no
              LEFT JOIN trial_rollback_ledger l ON l.batch_no = b.batch_no
             WHERE b.batch_no = ?
            """,
            (batch["batch_no"],),
        ).fetchone()
    row = dict(joined)
    assert row["bno"] == row["eno"] == row["lno"]
    assert row["bstatus"] == FORMAL_STATUS
    assert row["ldisp"] == "拒绝"


def test_el_not_pre_hung_with_trial_after_rejected_rollback(tmp_path, monkeypatch):
    """EL 不预挂试压：被拒回改不产生任何试压 EL 票。"""
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    batch = _formal_batch("BATC-FORMAL-B4")
    with pytest.raises(ValueError):
        batches_svc.update_status(batch["id"], TRIAL_STATUS, "side-b")
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM el_inspect WHERE batch_no=? AND status=?",
            (batch["batch_no"], TRIAL_STATUS),
        ).fetchone()["c"]
    assert n == 0
