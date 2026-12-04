#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""race_gf_reject_09 · CL-RUB-04 退琢石两路联读抢封脚本（gf_f09_rj_c 争用夹具）。

故事：CL-RUB-04 已被净度鉴级裁成「退琢」，但证书封证口旧实现不联读退琢态、
不加事务占用。两名联读席在屏障后同时抢封同一退琢石：
  R1 同稿双席：两席都对同一张草稿证书 CE-RUB-04-D0 调 status -> 已封存；
  R2 双写口  ：席 A 对第二张草稿 CE-RUB-04-D1 走 status 流转；
               席 B 用新证书号 CE-RUB-04-RACE-B 走 create 直写「已封存」。

红阶段（backend 未改）预期：四路全部成功，CL-RUB-04 落下多条「已封存」——
即「双成功仍入账 / 互相覆盖双落」。脚本以退出码 2 报告复现。
修复后（Track A：退琢同事务跨表联剔 + IMMEDIATE 事务 + seal_occupancy 单轨）：
四路全部被拒且拒因含「退琢」，cert_seal 中 CL-RUB-04 零「已封存」、行数不涨，
净度档仍为 退琢；脚本输出 PASS，退出码 0。

用法：
  python race_gf_reject_09.py                 # 进程内服务层两路并发（默认）
  python race_gf_reject_09.py --http URL       # 对已运行服务跑 HTTP 两路并发
  python race_gf_reject_09.py --serve PORT     # 本脚本自启 CherryPy 后跑 HTTP 并发
  python race_gf_reject_09.py --db-dir DIR     # 指定数据目录（默认全新临时目录）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
import http.cookiejar
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent
BACKEND = WORKSPACE / "backend"

STONE = "CL-RUB-04"
CLARITY_NO = "CL-RUB-04"
MOUNT_NO = "MT-RUB-04"
D0 = "CE-RUB-04-D0"
D1 = "CE-RUB-04-D1"
RACE_B = "CE-RUB-04-RACE-B"
TS = "2026-12-04T08:00:00Z"


def build_fixture(conn) -> dict[str, int]:
    """插入 CL-RUB-04 八段齐套、唯净度退琢的夹具，含两张草稿证书。"""
    conn.execute(
        "INSERT INTO stone_intake(stone_no,origin,carat_raw,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (STONE, "缅甸抹谷·CL-RUB-04", 3.6, "已点收", "race_gf_reject_09 夹具", "race", TS, TS),
    )
    conn.execute(
        "INSERT INTO cut_plan(plan_no,stone_no,cut_style,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("PL-RUB-04", STONE, "明亮式", "正式切向", "", "race", TS, TS),
    )
    conn.execute(
        "INSERT INTO rough_grind(rough_no,stone_no,plan_no,grit,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        ("RG-RUB-04", STONE, "PL-RUB-04", 400.0, "粗磨完工", "粗磨台核对 CL-RUB-04", "race", TS, TS),
    )
    conn.execute(
        "INSERT INTO facet_cut(facet_no,stone_no,face_count,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("FC-RUB-04", STONE, 58, "精琢齐", "精琢面核对 CL-RUB-04", "race", TS, TS),
    )
    conn.execute(
        "INSERT INTO clarity_grade(clarity_no,stone_no,grade,rank,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (CLARITY_NO, STONE, 61.0, "退琢档", "退琢", "净度鉴级裁成退琢：禁封证书", "race", TS, TS),
    )
    conn.execute(
        "INSERT INTO carat_weigh(weigh_no,stone_no,carat_final,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("CW-RUB-04", STONE, 3.62, "已复称", "", "race", TS, TS),
    )
    conn.execute(
        "INSERT INTO mount_issue(mount_no,stone_no,mount_style,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (MOUNT_NO, STONE, "六爪铂金", "已出证", "镶托出证旁证 MT-RUB-04", "race", TS, TS),
    )
    ids: dict[str, int] = {}
    for cert_no in (D0, D1):
        cur = conn.execute(
            "INSERT INTO cert_seal(cert_no,stone_no,mount_no,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (cert_no, STONE, MOUNT_NO, "草稿证书", "抢封前草稿", "race", TS, TS),
        )
        ids[cert_no] = int(cur.lastrowid)
    conn.commit()
    return ids


def snapshot_db() -> dict:
    from db import connect
    with connect() as conn:
        certs = [dict(r) for r in conn.execute(
            "SELECT id,cert_no,status FROM cert_seal WHERE stone_no=? ORDER BY id", (STONE,))]
        clarity = conn.execute(
            "SELECT clarity_no,status,rank FROM clarity_grade WHERE stone_no=? ORDER BY id DESC LIMIT 1",
            (STONE,)).fetchone()
        occ = 0
        snaps = 0
        try:
            occ = int(conn.execute(
                "SELECT COUNT(*) AS c FROM seal_occupancy WHERE stone_no=?", (STONE,)).fetchone()["c"])
            snaps = int(conn.execute(
                "SELECT COUNT(*) AS c FROM attest_snapshot WHERE stone_no=?", (STONE,)).fetchone()["c"])
        except Exception:
            pass
    return {
        "certs": certs,
        "sealed_rows": [c for c in certs if c["status"] == "已封存"],
        "clarity": dict(clarity) if clarity else None,
        "occupancy": occ,
        "attest_snapshots": snaps,
    }


def _race_direct(ids: dict[str, int]) -> list[dict]:
    from services import cert_svc
    attempts: list[dict] = []
    lock = threading.Lock()

    def seat(name: str, fn):
        barrier.wait(timeout=15)
        t0 = time.monotonic()
        try:
            item = fn()
            with lock:
                attempts.append({"seat": name, "path": "service", "outcome": "ok",
                                 "status": item.get("status"), "ms": round((time.monotonic() - t0) * 1000, 1)})
        except Exception as exc:  # noqa: BLE001 - 脚本必须收齐每一路结局
            with lock:
                attempts.append({"seat": name, "path": "service", "outcome": "blocked",
                                 "error_type": type(exc).__name__, "reason": str(exc),
                                 "ms": round((time.monotonic() - t0) * 1000, 1)})

    barrier = threading.Barrier(4)
    threads = [
        threading.Thread(target=seat, args=("席A-R1同稿", lambda: cert_svc.update_status(ids[D0], "已封存", "race-seat-A")), name="race-A1"),
        threading.Thread(target=seat, args=("席B-R1同稿", lambda: cert_svc.update_status(ids[D0], "已封存", "race-seat-B")), name="race-B1"),
        threading.Thread(target=seat, args=("席A-R2流转", lambda: cert_svc.update_status(ids[D1], "已封存", "race-seat-A2")), name="race-A2"),
        threading.Thread(target=seat, args=("席B-R2直写", lambda: cert_svc.create_item(
            {"cert_no": RACE_B, "stone_no": STONE, "mount_no": MOUNT_NO, "status": "已封存", "note": "抢封双落"},
            "race-seat-B2")), name="race-B2"),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert all(not t.is_alive() for t in threads), "并发抢封线程超时"
    return attempts


def _http_opener(base_url: str) -> urllib.request.OpenerDirector:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/login",
        data=json.dumps({"username": "dispatcher", "password": "gemfacet"}).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with opener.open(req, timeout=20) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if not body.get("ok"):
        raise RuntimeError(f"HTTP 登录失败: {body}")
    return opener


def _http_race(base_url: str) -> list[dict]:
    from db import connect
    with connect() as conn:
        d0 = conn.execute("SELECT id FROM cert_seal WHERE cert_no=?", (D0,)).fetchone()["id"]
        d1 = conn.execute("SELECT id FROM cert_seal WHERE cert_no=?", (D1,)).fetchone()["id"]
    opener = _http_opener(base_url)
    attempts: list[dict] = []
    lock = threading.Lock()
    barrier = threading.Barrier(4)

    def post(path: str, payload: dict | None):
        data = json.dumps(payload or {}).encode("utf-8")
        req = urllib.request.Request(base_url.rstrip("/") + path, data=data,
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with opener.open(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            except Exception:
                return exc.code, {"detail": str(exc)}

    def seat(name: str, fn):
        barrier.wait(timeout=15)
        t0 = time.monotonic()
        try:
            status, body = fn()
            outcome = "ok" if status == 200 and body.get("ok") else "blocked"
            with lock:
                attempts.append({"seat": name, "path": "http", "outcome": outcome,
                                 "http_status": status,
                                 "status": (body.get("item") or {}).get("status"),
                                 "reason": body.get("detail"),
                                 "ms": round((time.monotonic() - t0) * 1000, 1)})
        except Exception as exc:  # noqa: BLE001
            with lock:
                attempts.append({"seat": name, "path": "http", "outcome": "error",
                                 "error_type": type(exc).__name__, "reason": str(exc),
                                 "ms": round((time.monotonic() - t0) * 1000, 1)})

    threads = [
        threading.Thread(target=seat, args=("席A-R1同稿", lambda: post(f"/api/certificates/{d0}/status", {"status": "已封存"}))),
        threading.Thread(target=seat, args=("席B-R1同稿", lambda: post(f"/api/certificates/{d0}/status", {"status": "已封存"}))),
        threading.Thread(target=seat, args=("席A-R2流转", lambda: post(f"/api/certificates/{d1}/status", {"status": "已封存"}))),
        threading.Thread(target=seat, args=("席B-R2直写", lambda: post("/api/certificates",
            {"cert_no": RACE_B, "stone_no": STONE, "mount_no": MOUNT_NO, "status": "已封存", "note": "抢封双落"}))),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert all(not t.is_alive() for t in threads), "HTTP 并发线程超时"
    return attempts


def _serve_and_race(port: int, db_dir: Path) -> dict:
    os.environ["GEMFACET_DATA"] = str(db_dir)
    os.environ["GEMFACET_PORT"] = str(port)
    sys.path.insert(0, str(BACKEND))
    import cherrypy  # noqa: F401
    from db import ensure_db
    ensure_db()
    with __import__("db").connect() as conn:
        ids = build_fixture(conn)
    from cherry_app import mount_app
    mount_app(port)
    cherrypy = sys.modules["cherrypy"]
    cherrypy.engine.start()
    base = f"http://127.0.0.1:{port}"
    last_err = None
    for _ in range(60):
        try:
            _http_opener(base)
            break
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.5)
    else:
        cherrypy.engine.exit()
        raise RuntimeError(f"服务未就绪: {last_err}")
    try:
        attempts = _http_race(base)
        state = snapshot_db()
    finally:
        cherrypy.engine.exit()
    return {"mode": "serve-http", "base": base, "ids": ids, "attempts": attempts, "after": state}


def evaluate(report: dict) -> bool:
    attempts = report["attempts"]
    state = report["after"]
    double_success = [a for a in attempts if a["outcome"] == "ok" and a.get("status") == "已封存"]
    reject_ok = all(("退琢" in str(a.get("reason") or "")) for a in attempts if a["outcome"] == "blocked")
    passed = (
        len(attempts) == 4
        and not double_success
        and all(a["outcome"] == "blocked" for a in attempts)
        and reject_ok
        and len(state["sealed_rows"]) == 0
        and state["clarity"] is not None and state["clarity"]["status"] == "退琢"
        and state["occupancy"] == 0
        and state["attest_snapshots"] == 0
    )
    report["verdict"] = "PASS-退琢抢封被单轨联读挡下，无双成双落" if passed else "FAIL-复现退琢偷封双成功/双落"
    return passed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", help="对已运行服务跑 HTTP 并发，如 http://127.0.0.1:13708")
    ap.add_argument("--serve", type=int, help="自启 CherryPy 于指定端口并跑 HTTP 并发")
    ap.add_argument("--db-dir", default=None, help="数据目录（默认全新临时目录）")
    ap.add_argument("--report", default=str(WORKSPACE / "race_gf_reject_09_report.json"))
    args = ap.parse_args()

    db_dir = Path(args.db_dir) if args.db_dir else Path(tempfile.mkdtemp(prefix="race-gf-reject-09-"))
    db_dir.mkdir(parents=True, exist_ok=True)
    # 必须在 import db 前定好 GEMFACET_DATA（db 在 import 期绑定 DB_PATH）
    os.environ["GEMFACET_DATA"] = str(db_dir)
    sys.path.insert(0, str(BACKEND))

    if args.serve:
        report = _serve_and_race(args.serve, db_dir)
    elif args.http:
        import db  # noqa: F401
        from db import ensure_db
        ensure_db()
        with db.connect() as conn:
            ids = build_fixture(conn)
        attempts = _http_race(args.http.rstrip("/"))
        report = {"mode": "http", "base": args.http, "ids": ids, "attempts": attempts, "after": snapshot_db()}
    else:
        import db  # noqa: F401
        from db import ensure_db
        ensure_db()
        with db.connect() as conn:
            ids = build_fixture(conn)
        attempts = _race_direct(ids)
        report = {"mode": "direct-service", "db_dir": str(db_dir), "ids": ids,
                  "attempts": attempts, "after": snapshot_db()}

    passed = evaluate(report)
    report["stone"] = STONE
    report["checked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    out = Path(args.report)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n[race_gf_reject_09] 报告已写 {out}")
    print(f"[race_gf_reject_09] 结论：{report['verdict']}")
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
