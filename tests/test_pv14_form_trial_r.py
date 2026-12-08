# -*- coding: utf-8 -*-
"""PV14 争用复现：同一正式层压批双回改试压。

夹具事实：争用失败测同正式批双回改试压；只一路拒（两路回改意图都被拒，
正式批席零改，无双读引用）。回改试压并发双请求脚本见
tests/pv14_rollback_contention.py。
"""
from __future__ import annotations

import threading

from db import connect
from seed import seed_data
from services import batches_svc
from services.formal_lock import FORMAL_STATUS, TRIAL_STATUS


def _formal_batch(batch_no: str) -> dict:
    batch = batches_svc.create_item(
        {"batch_no": batch_no, "layout_no": "LAYO-R", "stack_pcs": 8, "status": TRIAL_STATUS},
        "dispatcher",
    )
    return batches_svc.update_status(batch["id"], FORMAL_STATUS, "dispatcher")


def test_concurrent_double_rollback_only_rejects(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    seed_data()
    batch = _formal_batch("BATC-FORMAL-R")

    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def rollback(actor: str) -> None:
        try:
            barrier.wait(timeout=5)
            batches_svc.update_status(batch["id"], TRIAL_STATUS, actor)
        except Exception as exc:  # noqa: BLE001 - 争用两路都必须带错返回
            errors.append(exc)

    t1 = threading.Thread(target=rollback, args=("racer-1",))
    t2 = threading.Thread(target=rollback, args=("racer-2",))
    t1.start(); t2.start()
    t1.join(timeout=10); t2.join(timeout=10)

    # 两路回改全部被拒，没有任何一路写穿
    assert len(errors) == 2
    assert all("正式" in str(e) for e in errors)
    assert batches_svc.get_item(batch["id"])["status"] == FORMAL_STATUS

    with connect() as conn:
        n_ledger = conn.execute(
            "SELECT COUNT(*) AS c FROM trial_rollback_ledger WHERE batch_no=?",
            (batch["batch_no"],),
        ).fetchone()["c"]
        n_edge = conn.execute(
            "SELECT COUNT(*) AS c FROM formal_chain_edge WHERE batch_no=?",
            (batch["batch_no"],),
        ).fetchone()["c"]
        n_trial = conn.execute(
            "SELECT COUNT(*) AS c FROM lamin_batch WHERE batch_no=? AND status=?",
            (batch["batch_no"], TRIAL_STATUS),
        ).fetchone()["c"]
    # 两条影子票都沉账（各留各的痕），血缘边仍唯一，试压档零行
    assert n_ledger == 2
    assert n_edge == 1
    assert n_trial == 0
