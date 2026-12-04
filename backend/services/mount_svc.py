# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 镶托出证（宝石切磨主链，非渥堆/轧染/矿样同骨）。"""
from __future__ import annotations

import sqlite3
from typing import Any

from db import audit, connect, now_iso


# ---------------------------------------------------------------------------
# gf_f09_rj · 镶托旁证与同石封存单轨占用形态（mount_svc 自有证据面）
#
# 封证事务必须拿镶托出证档做旁证：mount_issue 最新档须为「已出证」且挂同一原石号、
# 镶托号与证书引用一致；seal_occupancy 以 stone_no 为主键，是两名联读抢同一退琢石时
# 「同石封存单轨」的库级最后一道闸。退琢石在联剔阶段即被 cert_svc 拒掉，
# 根本不会走到 occupancy_acquire，因此退琢石占用形态恒为空。
# ---------------------------------------------------------------------------

class OccupancyConflict(ValueError):
    """同石封存单轨占用冲突：同一原石已有一条对外证书轨。"""


def _latest_mount_row(stone_no: str, conn: Any | None = None) -> dict[str, Any] | None:
    sql = "SELECT * FROM mount_issue WHERE stone_no=? ORDER BY id DESC LIMIT 1"
    if conn is not None:
        row = conn.execute(sql, (stone_no,)).fetchone()
        return dict(row) if row else None
    with connect() as own_conn:
        row = own_conn.execute(sql, (stone_no,)).fetchone()
    return dict(row) if row else None


def latest_mount(stone_no: str, conn: Any | None = None) -> dict[str, Any] | None:
    """最新镶托出证档（封证前的镶托旁证）。"""
    return _latest_mount_row(stone_no, conn)


def occupancy_get(stone_no: str, conn: Any | None = None) -> dict[str, Any] | None:
    sql = "SELECT * FROM seal_occupancy WHERE stone_no=?"
    if conn is not None:
        row = conn.execute(sql, (stone_no,)).fetchone()
        return dict(row) if row else None
    with connect() as own_conn:
        row = own_conn.execute(sql, (stone_no,)).fetchone()
    return dict(row) if row else None


def occupancy_acquire(conn: Any, *, stone_no: str, cert_id: int, cert_no: str,
                      actor: str, track: str = "对外证书档", state: str = "已封存") -> dict[str, Any]:
    """在封证事务的同一连接上占单轨；主键冲突转 OccupancyConflict（不吞错）。"""
    try:
        conn.execute(
            "INSERT INTO seal_occupancy(stone_no,cert_id,cert_no,track,state,actor,occupied_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (stone_no, int(cert_id), cert_no, track, state, actor or "system", now_iso()),
        )
    except sqlite3.IntegrityError as exc:
        existing = occupancy_get(stone_no, conn=conn)
        who = (existing or {}).get("cert_no") or "另一证书"
        raise OccupancyConflict(f"同石封存单轨已被 {who} 占用：{stone_no}") from exc
    row = conn.execute("SELECT * FROM seal_occupancy WHERE stone_no=?", (stone_no,)).fetchone()
    return dict(row) if row else {}


def seal_evidence(stone_no: str, conn: Any | None = None) -> dict[str, Any]:
    """封证策略旁证包：镶托档 + 出证态 + 与证书引用的挂接 + 当前单轨占用形态。"""
    mount = _latest_mount_row(stone_no, conn)
    occ = occupancy_get(stone_no, conn)
    return {
        "stone_no": stone_no,
        "mount": dict(mount) if mount else None,
        "mount_no": mount.get("mount_no") if mount else None,
        "mount_status": mount.get("status") if mount else None,
        "issued": bool(mount and mount.get("status") == "已出证"),
        "occupancy": dict(occ) if occ else None,
        "track": occ.get("track") if occ else None,
        "occupied": bool(occ),
    }


def list_occupancy(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM seal_occupancy ORDER BY occupied_at DESC LIMIT ?",
                            (limit,)).fetchall()
    return [dict(r) for r in rows]


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM mount_issue ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM mount_issue WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿出证')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("mount_no") in (None, ""):
        raise ValueError("mount_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("mount_style") in (None, ""):
        raise ValueError("mount_style不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")


    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['mount_no', 'stone_no', 'mount_style', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['mount_no', 'stone_no', 'mount_style', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO mount_issue (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("mount_issue", item_id, "create", "镶托出证写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("mount_issue", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE mount_issue SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("mount_issue", item_id, "status", transition_note("mount_issue", str(old.get("status")), status), actor)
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
    return {"title": "镶托出证", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "mount_svc.py",
        "title": "镶托出证",
        "table": "mount_issue",
        "summary": summarize(),
        "note": "镶托出证写口只服务本工序；下游可读须走 gem_gate 联读。",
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
    """鉴证台值班核对 1：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：镶托出证与邻工序对照。"""
    s = summarize()
    return '镶托出证核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]
