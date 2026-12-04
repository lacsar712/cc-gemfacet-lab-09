#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""patrol_gf_f09 · gemfacet-09（gf_f09_rj / CL-RUB-04）五页轮看与两路并发封证巡证。

轮看顺序（工单硬性指定）：
  1) 证书封存      /certificates  —— 封证齐套灯 + #cert-seal-bar 拒因卡条
  2) 净度鉴级      /clarities     —— 退琢角灯态
  3) 镶托出证      /mounts        —— MT-RUB-04 已出证旁证
  4) 精琢面        /facets        —— FC-RUB-04 58 面精琢齐
  5) 粗磨台        /roughs        —— RG-RUB-04 粗磨完工

另做：
  - /api/stone/CL-RUB-04/seal-lamp 与 /clarity-lamp 灯态契约核对；
  - 绿灯对照 ST-紫晶07（tone=ok / sealable=true）；
  - 两路并发封证 CL-RUB-04（同稿流转 + 新号直写），两路均须 HTTP 400 且拒因含「退琢」，
    事后证书封存行不涨、零已封存、零占用/快照、净度仍退琢；
  - 观察员只读 403；
  - 绿灯石 ST-海蓝03 走一遍 HTTP Track A 封证，核验 attest_snapshot + seal_occupancy 落轨形态。

用法：
  python patrol_gf_f09.py --base http://127.0.0.1:13708 \
      --db /tmp/gf-f09-web/gemfacet.sqlite3 \
      --report f09_evidence/07_five_page_patrol.json
退出码 0 = 全部核对通过。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import http.cookiejar
from pathlib import Path

STONE = "CL-RUB-04"
MOUNT_NO = "MT-RUB-04"
D0_CERT = "CE-RUB-04-D0"
RACE_CERT = "CE-RUB-04-PATROL-RACE"
GREEN_STONE = "ST-紫晶07"
TRACK_STONE = "ST-海蓝03"
TRACK_DRAFT = "CE-HLAN-PATROL-D1"

PAGE_ORDER = [
    ("证书封存", "/certificates", ["封证齐套灯", "seal-lamp-box", "lamp-stone", 'value="CL-RUB-04"', "btn-try-seal"]),
    ("净度鉴级", "/clarities", ["退琢角", "clarity-corner-box", "corner-stone", 'value="CL-RUB-04"']),
    ("镶托出证", "/mounts", ["镶托出证", "data-table"]),
    ("精琢面", "/facets", ["精琢面", "data-table"]),
    ("粗磨台", "/roughs", ["粗磨台", "data-table"]),
]


class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _open(self, method: str, path: str, payload=None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def json(self, method: str, path: str, payload=None):
        status, text = self._open(method, path, payload)
        try:
            return status, json.loads(text)
        except json.JSONDecodeError:
            return status, {"_raw": text}

    def text(self, path: str) -> tuple[int, str]:
        return self._open("GET", path)

    def login(self, username: str = "dispatcher", password: str = "gemfacet") -> dict:
        status, body = self.json("POST", "/api/login", {"username": username, "password": password})
        assert status == 200 and body.get("ok"), f"登录失败 {username}: {status} {body}"
        return body


def db_state(db_path: str) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        certs = [dict(r) for r in conn.execute(
            "SELECT id,cert_no,stone_no,status FROM cert_seal WHERE stone_no=? ORDER BY id", (STONE,))]
        clarity = conn.execute(
            "SELECT clarity_no,status,rank FROM clarity_grade WHERE stone_no=? ORDER BY id DESC LIMIT 1",
            (STONE,)).fetchone()
        occ = int(conn.execute("SELECT COUNT(*) AS c FROM seal_occupancy WHERE stone_no=?", (STONE,)).fetchone()["c"])
        snaps = int(conn.execute("SELECT COUNT(*) AS c FROM attest_snapshot WHERE stone_no=?", (STONE,)).fetchone()["c"])
        race_b = conn.execute("SELECT COUNT(*) AS c FROM cert_seal WHERE cert_no=?", (RACE_CERT,)).fetchone()["c"]
        green_occ = conn.execute(
            "SELECT cert_id,cert_no FROM seal_occupancy WHERE stone_no=?", (TRACK_STONE,)).fetchone()
        green_snap = conn.execute(
            "SELECT snapshot_no,chain_json FROM attest_snapshot WHERE stone_no=? ORDER BY id DESC LIMIT 1",
            (TRACK_STONE,)).fetchone()
    finally:
        conn.close()
    return {
        "cl_rub_04_certs": certs,
        "cl_rub_04_sealed": [c for c in certs if c["status"] == "已封存"],
        "clarity": dict(clarity) if clarity else None,
        "occupancy_cl_rub_04": occ,
        "snapshots_cl_rub_04": snaps,
        "race_cert_landed": int(race_b),
        "track_green_occupancy": dict(green_occ) if green_occ else None,
        "track_green_snapshot": dict(green_snap) if green_snap else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:13708")
    ap.add_argument("--db", default="/tmp/gf-f09-web/gemfacet.sqlite3")
    ap.add_argument("--report", default="f09_evidence/07_five_page_patrol.json")
    args = ap.parse_args()

    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> bool:
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:600]})
        flag = "PASS" if ok else "FAIL"
        print(f"[{flag}] {name}" + (f" — {detail}" if detail and not ok else ""))
        return bool(ok)

    admin = Client(args.base)
    admin.login("dispatcher", "gemfacet")

    # ---- 1~5：五页按序轮看 HTML + 前端接线资产 ----
    page_evidence = []
    for title, path, markers in PAGE_ORDER:
        st, html = admin.text(path)
        hits = {m: (m in html) for m in markers}
        ok = st == 200 and all(hits.values())
        page_evidence.append({"page": title, "path": path, "http": st, "markers": hits,
                              "bytes": len(html.encode("utf-8"))})
        check(f"五页轮看·{title} {path}", ok, f"http={st} markers={hits}")

    for asset, needles in {
        "/static/js/common.js": ["mountStoneWidget", "lampPill", "this.session = s"],
        "/static/js/pages/certificates.js": ["seal-lamp", "cert-seal-bar", "/seal-lamp", "btn-try-seal"],
        "/static/js/pages/clarities.js": ["clarity-lamp", "clarity-reject-bar", "退琢角"],
        "/static/css/gemfacet.css": ["gf-lamp-card", "cert-seal-bar", "gf-corner-tag"],
    }.items():
        st, text = admin.text(asset)
        missing = [n for n in needles if n not in text]
        check(f"前端资产接线 {asset}", st == 200 and not missing, f"http={st} missing={missing}")

    # ---- 各页 API 列表中的 CL-RUB-04 档 ----
    st, certs_body = admin.json("GET", "/api/certificates")
    cert_rows = certs_body.get("items", []) if isinstance(certs_body, dict) else []
    d0 = next((r for r in cert_rows if r.get("cert_no") == D0_CERT and r.get("stone_no") == STONE), None)
    rub_sealed = [r for r in cert_rows if r.get("stone_no") == STONE and r.get("status") == "已封存"]
    check("证书列表含 CE-RUB-04-D0 草稿证书", st == 200 and d0 is not None and d0.get("status") == "草稿证书",
          f"d0={d0}")
    check("证书列表中 CL-RUB-04 无已封存行", not rub_sealed, f"sealed={rub_sealed}")

    st, cl_body = admin.json("GET", "/api/clarities")
    cl_rows = cl_body.get("items", []) if isinstance(cl_body, dict) else []
    cl = next((r for r in cl_rows if r.get("clarity_no") == STONE), None)
    check("净度列表 CL-RUB-04=退琢/退琢档",
          cl is not None and cl.get("status") == "退琢" and cl.get("rank") == "退琢档", f"cl={cl}")

    st, mt_body = admin.json("GET", "/api/mounts")
    mt_rows = mt_body.get("items", []) if isinstance(mt_body, dict) else []
    mt = next((r for r in mt_rows if r.get("mount_no") == MOUNT_NO), None)
    check("镶托列表 MT-RUB-04=已出证旁证", mt is not None and mt.get("status") == "已出证", f"mt={mt}")

    st, fc_body = admin.json("GET", "/api/facets")
    fc_rows = fc_body.get("items", []) if isinstance(fc_body, dict) else []
    fc = next((r for r in fc_rows if r.get("facet_no") == "FC-RUB-04"), None)
    check("精琢面 FC-RUB-04=58面精琢齐",
          fc is not None and fc.get("status") == "精琢齐" and int(fc.get("face_count") or 0) == 58, f"fc={fc}")

    st, rg_body = admin.json("GET", "/api/roughs")
    rg_rows = rg_body.get("items", []) if isinstance(rg_body, dict) else []
    rg = next((r for r in rg_rows if r.get("rough_no") == "RG-RUB-04"), None)
    check("粗磨台 RG-RUB-04=粗磨完工", rg is not None and rg.get("status") == "粗磨完工", f"rg={rg}")

    # ---- 证书页齐套灯聚合口 ----
    st, lamp = admin.json("GET", f"/api/stone/{STONE}/seal-lamp")
    lamp_ok = (
        st == 200 and lamp.get("tone") == "bad" and lamp.get("sealable") is False
        and "退琢" in str(lamp.get("bar")) and "拒封" in str(lamp.get("bar"))
        and (lamp.get("reject_corner") or {}).get("reject") is True
        and (lamp.get("reject_corner") or {}).get("corner") == "退琢角"
        and (lamp.get("clarity_lamp") or {}).get("label") == "退琢·禁封"
        and (lamp.get("mount_evidence") or {}).get("issued") is True
        and (lamp.get("mount_evidence") or {}).get("mount_no") == MOUNT_NO
        and lamp.get("occupancy") is None
        and (lamp.get("cert") or {}).get("cert_no") == D0_CERT
        and (lamp.get("cert") or {}).get("status") == "草稿证书"
    )
    check("seal-lamp CL-RUB-04 红灯/拒因卡条/旁证齐/无占用/证书仍草稿", lamp_ok,
          json.dumps({k: lamp.get(k) for k in ("tone", "sealable", "bar", "occupancy")}, ensure_ascii=False))

    # ---- 净度页退琢角自有口 ----
    st, klamp = admin.json("GET", f"/api/stone/{STONE}/clarity-lamp")
    klamp_ok = (
        st == 200 and klamp.get("tone") == "bad" and klamp.get("reject") is True
        and klamp.get("sealable") is False and klamp.get("corner") == "退琢角"
        and klamp.get("label") == "退琢·禁封" and "退琢" in str(klamp.get("reason"))
    )
    check("clarity-lamp CL-RUB-04 退琢角红态且禁封", klamp_ok, json.dumps(klamp, ensure_ascii=False))

    # ---- 绿灯对照 ----
    st, green = admin.json("GET", f"/api/stone/{urllib.parse.quote(GREEN_STONE)}/seal-lamp")
    green_ok = st == 200 and green.get("tone") == "ok" and green.get("sealable") is True
    check(f"绿灯对照 {GREEN_STONE} 齐套可封", green_ok,
          json.dumps({k: green.get(k) for k in ("tone", "sealable", "bar")}, ensure_ascii=False))

    # ---- 观察员只读 ----
    observer = Client(args.base)
    observer.login("observer", "gemfacet")
    st, obody = observer.json("POST", f"/api/certificates/{d0['id']}/status", {"status": "已封存"})
    check("观察员封存被 403 拒绝", st == 403 and "只读" in str(obody.get("detail", "")), f"http={st} body={obody}")

    # ---- 两路并发封证 CL-RUB-04（工单「两路并发脚本封证」）----
    barrier = threading.Barrier(2)
    race_out: list[tuple] = []
    race_lock = threading.Lock()

    def seat_a():
        barrier.wait(timeout=15)
        t0 = time.monotonic()
        st2, body = admin.json("POST", f"/api/certificates/{d0['id']}/status", {"status": "已封存"})
        with race_lock:
            race_out.append({"seat": "路A-同稿D0流转", "http": st2,
                             "detail": body.get("detail") if isinstance(body, dict) else str(body),
                             "ms": round((time.monotonic() - t0) * 1000, 1)})

    def seat_b():
        barrier.wait(timeout=15)
        t0 = time.monotonic()
        st2, body = admin.json("POST", "/api/certificates", {
            "cert_no": RACE_CERT, "stone_no": STONE, "mount_no": MOUNT_NO,
            "status": "已封存", "note": "patrol 两路并发直写"})
        with race_lock:
            race_out.append({"seat": "路B-新号直写", "http": st2,
                             "detail": body.get("detail") if isinstance(body, dict) else str(body),
                             "ms": round((time.monotonic() - t0) * 1000, 1)})

    threads = [threading.Thread(target=seat_a, name="patrol-road-A"),
               threading.Thread(target=seat_b, name="patrol-road-B")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    race_ok = (
        len(race_out) == 2
        and all(r["http"] == 400 and "退琢" in str(r["detail"]) for r in race_out)
    )
    check("两路并发封证 CL-RUB-04 双路 400 且拒因含退琢", race_ok, json.dumps(race_out, ensure_ascii=False))

    # ---- 事后库态：封存行不涨 / 净度仍退琢 / 单轨与快照为空 ----
    state = db_state(args.db)
    db_ok = (
        len(state["cl_rub_04_certs"]) == 1
        and state["cl_rub_04_certs"][0]["cert_no"] == D0_CERT
        and state["cl_rub_04_certs"][0]["status"] == "草稿证书"
        and not state["cl_rub_04_sealed"]
        and state["race_cert_landed"] == 0
        and state["clarity"] == {"clarity_no": STONE, "status": "退琢", "rank": "退琢档"}
        and state["occupancy_cl_rub_04"] == 0
        and state["snapshots_cl_rub_04"] == 0
    )
    check("并发后库态：证书封存行不涨/净度仍退琢/无占用无快照/新号未落地", db_ok,
          json.dumps(state, ensure_ascii=False))

    # ---- HTTP Track A 绿灯落轨形态（ST-海蓝03 全链齐套）----
    st, draft = admin.json("POST", "/api/certificates", {
        "cert_no": TRACK_DRAFT, "stone_no": TRACK_STONE, "mount_no": "MT-02",
        "status": "草稿证书", "note": "patrol Track A 绿灯落轨核验"})
    draft_id = (draft.get("item") or {}).get("id") if isinstance(draft, dict) else None
    check(f"绿灯石 {TRACK_STONE} 建草稿 {TRACK_DRAFT}", st == 200 and bool(draft_id), f"http={st} draft={draft}")
    st, sealed = admin.json("POST", f"/api/certificates/{draft_id}/status", {"status": "已封存"})
    seal_item = sealed.get("item") or {} if isinstance(sealed, dict) else {}
    check("绿灯草稿 HTTP 封存成功", st == 200 and seal_item.get("status") == "已封存",
          f"http={st} sealed={sealed}")
    state2 = db_state(args.db)
    track_occ = state2["track_green_occupancy"]
    track_snap = state2["track_green_snapshot"] or {}
    track_ok = (
        track_occ is not None and int(track_occ.get("cert_id") or -1) == int(draft_id)
        and track_occ.get("cert_no") == TRACK_DRAFT
        and track_snap.get("snapshot_no") == f"AS-{TRACK_DRAFT}"
        and "净度已过" in str(track_snap.get("chain_json") or "")
    )
    check("Track A 落轨形态：attest_snapshot 1 份含净度已过 + seal_occupancy 单轨挂本证书",
          track_ok, json.dumps({"occ": track_occ, "snap_no": track_snap.get("snapshot_no"),
                                "chain_has_pass": "净度已过" in str(track_snap.get("chain_json") or "")},
                               ensure_ascii=False))

    failed = [c for c in checks if not c["ok"]]
    report = {
        "label": "gemfacet-09 patrol gf_f09_rj",
        "base": args.base,
        "db": args.db,
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "page_order": [p[0] for p in PAGE_ORDER],
        "pages": page_evidence,
        "race_two_paths": race_out,
        "db_after_reject_race": state,
        "track_a_green": {"occupancy": track_occ, "snapshot": track_snap},
        "checks": checks,
        "summary": {"total": len(checks), "passed": len(checks) - len(failed), "failed": len(failed)},
        "verdict": "PASS-五页轮看CL-RUB-04全核对，退琢禁封/拒因卡条/单轨单效" if not failed
                   else f"FAIL-{len(failed)}项核对未过",
    }
    out = Path(args.report)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[patrol] 报告已写 {out}")
    print(f"[patrol] 汇总 {report['summary']}")
    print(f"[patrol] 结论：{report['verdict']}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
