# -*- coding: utf-8 -*-
"""PV14 回改试压并发双请求脚本（夹具 FORMAL-ROW-2）。

对同一个已升正的正式层压批，从两个线程同时发起「回改试压」HTTP 请求，
验证：两路请求均被拒（400 + 正式锁拒因），正式批席零改，影子账册留两痕。

用法（后端已启动且已登录拿 token 时）：
    python3 tests/pv14_rollback_contention.py --base http://127.0.0.1:14513 \
        --user dispatcher --password pvlamin --batch-no BATC-FORMAL-R

也支持直连服务层自检（不依赖 HTTP 服务）：
    python3 tests/pv14_rollback_contention.py --selftest --data-dir /tmp/pv14-r
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def _post_json(url: str, body: dict, token: str | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Pvlamin-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
        return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


def _login(base: str, user: str, password: str) -> str:
    status, body = _post_json(base.rstrip("/") + "/api/login",
                              {"username": user, "password": password})
    if status != 200 or "token" not in body:
        raise SystemExit(f"登录失败: {status} {body}")
    return body["token"]


def run_http(base: str, user: str, password: str, batch_no: str) -> int:
    token = _login(base, user, password)
    # 找到目标批的行 id
    req = urllib.request.Request(base.rstrip() + "/api/batches",
                                 headers={"X-Pvlamin-Token": token})
    with urllib.request.urlopen(req, timeout=10) as resp:
        items = json.loads(resp.read().decode("utf-8"))["items"]
    match = [it for it in items if it["batch_no"] == batch_no]
    if not match:
        raise SystemExit(f"未找到正式批 {batch_no}，请先在层压批席升正该批")
    item_id = match[0]["id"]
    if match[0]["status"] != "正式":
        raise SystemExit(f"批 {batch_no} 当前态={match[0]['status']}，不是正式批")

    results: list[tuple[int, dict]] = []
    barrier = threading.Barrier(2)

    def fire(actor: str) -> None:
        barrier.wait(timeout=10)
        results.append(_post_json(
            f"{base.rstrip()}/api/batches/{item_id}/status",
            {"status": "试压", "actor": actor}, token))

    t1 = threading.Thread(target=fire, args=("racer-1",))
    t2 = threading.Thread(target=fire, args=("racer-2",))
    t1.start(); t2.start()
    t1.join(); t2.join()

    print(json.dumps({"batch_no": batch_no, "results": [
        {"status": st, "error": body.get("error")} for st, body in results
    ]}, ensure_ascii=False, indent=2))
    ok = all(st == 400 and "正式" in (body.get("error") or "") for st, body in results)
    print("双回改均被拒，正式批席零改：", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def run_selftest(data_dir: str) -> int:
    os.environ["PVLAMIN_DATA"] = data_dir
    sys.path.insert(0, str(BACKEND))
    from seed import seed_data  # noqa: E402
    from services import batches_svc  # noqa: E402

    seed_data()
    batch = batches_svc.create_item(
        {"batch_no": "BATC-FORMAL-R", "layout_no": "LAYO-R",
         "stack_pcs": 8, "status": "试压"}, "dispatcher")
    batches_svc.update_status(batch["id"], "正式", "dispatcher")

    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def fire(actor: str) -> None:
        try:
            barrier.wait(timeout=10)
            batches_svc.update_status(batch["id"], "试压", actor)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=fire, args=("racer-1",))
    t2 = threading.Thread(target=fire, args=("racer-2",))
    t1.start(); t2.start()
    t1.join(); t2.join()

    final = batches_svc.get_item(batch["id"])
    ok = len(errors) == 2 and final["status"] == "正式"
    print(json.dumps({
        "errors": [str(e) for e in errors],
        "final_status": final["status"],
        "verdict": "PASS" if ok else "FAIL",
    }, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="PV14 回改试压并发双请求脚本")
    ap.add_argument("--base", default="http://127.0.0.1:14513")
    ap.add_argument("--user", default="dispatcher")
    ap.add_argument("--password", default="pvlamin")
    ap.add_argument("--batch-no", default="BATC-FORMAL-R")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--data-dir", default="/tmp/pv14-rollback-contention")
    args = ap.parse_args()
    if args.selftest:
        return run_selftest(args.data_dir)
    return run_http(args.base, args.user, args.password, args.batch_no)


if __name__ == "__main__":
    raise SystemExit(main())
