# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 证书封存（宝石切磨主链，非渥堆/轧染/矿样同骨）。"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

import db
from db import audit, connect, ensure_db, now_iso
from services import clarity_svc, gem_gate, mount_svc


class SealBlockedError(ValueError):
    """退琢/链阻断/单轨占用：证书封证被联读席拒绝。

    继承 ValueError，cherry_app._resource 的 ValueError 分支会映射为 HTTP 400，
    拒因经 ``detail`` 回到证书条 flash / 齐套灯 bar。
    """


TRACK_EXTERNAL = "对外证书档"


def _seal_conn() -> sqlite3.Connection:
    """封证专用连接：busy_timeout 放大 + 调用方显式 BEGIN IMMEDIATE 抢写锁。

    两名联读席并发抢同一石时，SQLite 写锁把「检查-落轨」串行化，
    配合 seal_occupancy 主键保证同石封存单轨。
    """
    ensure_db()
    # 经 db 模块全局寻址 DB_PATH：测试 monkeypatch db.DB_PATH 后封证连接同样隔离，
    # 与 db.connect() 的运行时解析保持一致。
    conn = sqlite3.connect(str(db.DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def _rejection_audit(item_id: int | None, reason: str, actor: str) -> None:
    try:
        audit("cert_seal", item_id, "seal_rejected", reason, actor or "system")
    except Exception:  # 审计失败不得掩盖封证拒绝本身
        pass


def _check_seal_allowed(conn: sqlite3.Connection, stone_no: str, mount_no: str | None) -> dict[str, Any]:
    """同事务跨表联剔（gf_f09_rj 核心闸）。

    顺序：① 锁定净度退琢裁断档（clarity_svc 退琢灯，同连接读）——退琢即拒，
    本链只要求这一条硬禁；② 全链 blockers 联读（gem_gate，同事务）；
    ③ mount_svc 镶托旁证核齐且挂接一致。任一不过抛 SealBlockedError，
    调用方回滚，绝不产生「已封存」行。
    """
    corner = clarity_svc.reject_corner(stone_no, conn=conn)
    if corner["reject"]:
        raise SealBlockedError(f"退琢判定禁封证书：{corner['reason']}")
    blockers = gem_gate.explain_blockers(stone_no, conn=conn)
    if blockers:
        raise SealBlockedError("证书封存联读阻断：" + "；".join(blockers))
    evidence = mount_svc.seal_evidence(stone_no, conn=conn)
    if not evidence.get("issued"):
        raise SealBlockedError("镶托旁证不齐：镶托尚未出证，不得封证")
    evidence_mount = evidence.get("mount_no")
    if mount_no and evidence_mount and str(evidence_mount) != str(mount_no):
        raise SealBlockedError(
            f"镶托旁证挂接不一致：证书引用 {mount_no}，镶托档为 {evidence_mount}"
        )
    return evidence


def _chain_evidence_json(conn: sqlite3.Connection, stone_no: str) -> str:
    """把封证瞬间八段档（不含正在写的证书）压成鉴证快照 JSON。"""
    chain = {
        "stone": gem_gate.latest_stone(stone_no, conn),
        "plan": gem_gate.latest_plan(stone_no, conn),
        "rough": gem_gate.latest_rough(stone_no, conn),
        "facet": gem_gate.latest_facet(stone_no, conn),
        "clarity": gem_gate.latest_clarity(stone_no, conn),
        "carat": gem_gate.latest_carat(stone_no, conn),
        "mount": gem_gate.latest_mount(stone_no, conn),
    }
    return json.dumps(chain, ensure_ascii=False, default=str)


def _write_seal_track(conn: sqlite3.Connection, *, cert_id: int, cert_no: str,
                      stone_no: str, actor: str) -> None:
    """封证落轨（与 cert_seal 状态更新同一事务）：

    - attest_snapshot：非退琢裁断的鉴证快照表（Track A），只快照、不拒刷回写上游；
    - seal_occupancy：同石单轨占用（stone_no 主键）；
    - audit_trail：同事务留痕 action='seal'。
    """
    clarity = clarity_svc.latest_clarity(stone_no, conn=conn) or {}
    ts = now_iso()
    conn.execute(
        "INSERT INTO attest_snapshot(snapshot_no,stone_no,cert_no,track,clarity_no,"
        "clarity_status,chain_json,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (f"AS-{cert_no}", stone_no, cert_no, TRACK_EXTERNAL,
         clarity.get("clarity_no"), clarity.get("status"),
         _chain_evidence_json(conn, stone_no), actor or "system", ts),
    )
    mount_svc.occupancy_acquire(
        conn, stone_no=stone_no, cert_id=cert_id, cert_no=cert_no,
        actor=actor or "system", track=TRACK_EXTERNAL,
    )
    conn.execute(
        "INSERT INTO audit_trail(entity,entity_id,action,detail,actor,created_at)"
        " VALUES ('cert_seal',?,'seal',?,?,?)",
        (cert_id, f"证书封存落轨 {cert_no}（Track A：鉴证快照+同石单轨占用）",
         actor or "system", ts),
    )


def seal_new_cert(data: dict[str, Any], actor: str) -> dict[str, Any]:
    """直写口的「已封存」分支：带事务联剔的封证（create_item(status=已封存) 走此）。

    退琢石在 _check_seal_allowed 即被拒，cert_seal 不插入、快照/占用不落。
    """
    stone_no = str(data["stone_no"])
    mount_no = str(data["mount_no"])
    cert_no = str(data["cert_no"])
    note = data.get("note") or ""
    actor = actor or data.get("actor") or "system"
    conn = _seal_conn()
    item_id: int | None = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        _check_seal_allowed(conn, stone_no, mount_no)
        ts = now_iso()
        cur = conn.execute(
            "INSERT INTO cert_seal(cert_no,stone_no,mount_no,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (cert_no, stone_no, mount_no, "已封存", note, actor, ts, ts),
        )
        item_id = int(cur.lastrowid)
        _write_seal_track(conn, cert_id=item_id, cert_no=cert_no,
                          stone_no=stone_no, actor=actor)
        conn.commit()
    except SealBlockedError as exc:
        conn.rollback()
        _rejection_audit(item_id, str(exc), actor)
        raise
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise SealBlockedError(f"证书号唯一或同石单轨占用冲突：{exc}") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def seal_existing(item_id: int, actor: str) -> dict[str, Any]:
    """状态流转口的「已封存」分支：对既有草稿证书做事务封证。

    并发抢封同一草稿时，BEGIN IMMEDIATE 串行化；首封提交后落败席在事务内
    重读见「已封存」，幂等返回同一行，不重复落轨（单轨）。
    """
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    if str(old.get("status")) == "已封存":
        return old
    actor = actor or old.get("actor") or "system"
    conn = _seal_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM cert_seal WHERE id=?", (item_id,)).fetchone()
        if row is None:
            conn.rollback()
            raise ValueError("记录不存在")
        row = dict(row)
        if str(row.get("status")) == "已封存":
            conn.commit()
            return row
        stone_no = str(row["stone_no"])
        mount_no = str(row["mount_no"])
        cert_no = str(row["cert_no"])
        _check_seal_allowed(conn, stone_no, mount_no)
        occ = mount_svc.occupancy_get(stone_no, conn=conn)
        if occ and int(occ.get("cert_id") or -1) != int(item_id):
            raise SealBlockedError(
                f"同石封存单轨已由 {occ.get('cert_no')} 占用，退琢/旧档与已封不得并列"
            )
        ts = now_iso()
        conn.execute(
            "UPDATE cert_seal SET status='已封存', updated_at=? WHERE id=?",
            (ts, item_id),
        )
        _write_seal_track(conn, cert_id=item_id, cert_no=cert_no,
                          stone_no=stone_no, actor=actor)
        conn.commit()
    except SealBlockedError as exc:
        conn.rollback()
        _rejection_audit(item_id, str(exc), actor)
        raise
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise SealBlockedError(f"同石封存单轨占用冲突：{exc}") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def seal_lamp_bundle(stone_no: str) -> dict[str, Any]:
    """证书页「封证齐套灯」聚合包：clarity 退琢灯 + mount 旁证/占用 + 全链阻断。

    封边后证书读引用只挂被选对外档：退琢石 tone=bad、sealable=False、bar 卡拒因，
    且其 cert 引用不可能是「已封存」行（写口事务已保证）。
    """
    corner = clarity_svc.reject_corner(stone_no)
    kit = clarity_svc.cert_kit_lamp(stone_no)
    evidence = mount_svc.seal_evidence(stone_no)
    report = gem_gate.gem_report(stone_no)
    blockers = list(report.get("blockers") or [])
    cert = report.get("snapshot", {}).get("cert")
    if corner["reject"]:
        tone, sealable = "bad", False
        bar = f"拒封｜{corner['reason']}｜退琢档只进退琢角，不进对外证书轨"
    elif report.get("seal", {}).get("ok"):
        tone, sealable = "ok", True
        bar = "齐套｜八段联读全过，可按 Track A 封证（写鉴证快照、占单轨）"
    else:
        tone, sealable = "warn", False
        bar = "暂不可封｜" + "；".join(blockers)
    return {
        "stone_no": stone_no,
        "sealable": sealable,
        "tone": tone,
        "bar": bar,
        "track_policy": "A：非退琢写入 attest_snapshot 鉴证快照并拒刷回写；封存簿按禁封集合联读，退琢在封证集合之外",
        "clarity_lamp": kit,
        "reject_corner": corner,
        "mount_evidence": evidence,
        "blockers": blockers,
        "cert": cert,
        "occupancy": evidence.get("occupancy"),
    }


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM cert_seal ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM cert_seal WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿证书')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("cert_no") in (None, ""):
        raise ValueError("cert_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("mount_no") in (None, ""):
        raise ValueError("mount_no不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")


    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['cert_no', 'stone_no', 'mount_no', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    if data.get("status") == "已封存":
        # 「已封存」是封证动作而非普通草稿写入：必须走事务联剔 + 单轨落轨。
        # 退琢石在此被 SealBlockedError 拒掉（HTTP 400），不落任何 cert_seal 行。
        return seal_new_cert(data, actor)
    cols = ['cert_no', 'stone_no', 'mount_no', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO cert_seal (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("cert_seal", item_id, "create", "证书封存写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("cert_seal", status)
    if status == "已封存":
        # 点「封存」的主写口：事务内联读退琢态/全链/镶托旁证并占单轨。
        return seal_existing(item_id, actor)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE cert_seal SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("cert_seal", item_id, "status", transition_note("cert_seal", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "证书封存", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "cert_svc.py",
        "title": "证书封存",
        "table": "cert_seal",
        "summary": summarize(),
        "note": "证书封存写口只服务本工序；下游可读须走 gem_gate 联读。",
    }


def stone_snapshot(stone_no: str) -> dict[str, Any]:
    with connect() as conn:
        stone = conn.execute("SELECT * FROM stone_intake WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        plan = conn.execute("SELECT * FROM cut_plan WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        rough = conn.execute("SELECT * FROM rough_grind WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        facet = conn.execute("SELECT * FROM facet_cut WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        clarity = conn.execute("SELECT * FROM clarity_grade WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        carat = conn.execute("SELECT * FROM carat_weigh WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        mount = conn.execute("SELECT * FROM mount_issue WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        cert = conn.execute("SELECT * FROM cert_seal WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
    return {
        "stone_no": stone_no,
        "stone": dict(stone) if stone else None,
        "plan": dict(plan) if plan else None,
        "rough": dict(rough) if rough else None,
        "facet": dict(facet) if facet else None,
        "clarity": dict(clarity) if clarity else None,
        "carat": dict(carat) if carat else None,
        "mount": dict(mount) if mount else None,
        "cert": dict(cert) if cert else None,
    }


def gem_check_01() -> str:
    """鉴证台值班核对 1：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：证书封存与邻工序对照。"""
    s = summarize()
    return '证书封存核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]
