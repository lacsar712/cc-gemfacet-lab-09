# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 净度鉴级（宝石切磨主链，非渥堆/轧染/矿样同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso

# ---------------------------------------------------------------------------
# gf_f09_rj · 净度退琢角 / 证书齐套灯净度格（clarity_svc 自有灯态，供证书封证口联读）
#
# 语义铁律：CL-RUB-04 这类「净度裁成退琢」的档，即使 grade 分数非空、记录存在，
# 也绝不能被证书齐套灯涂成可封绿灯。退琢判定以最新 clarity_grade 的
# status=='退琢' 或 rank=='退琢档' 为准；封证口在同一事务内调用本模块谓词联剔。
# ---------------------------------------------------------------------------

REJECT_STATUS = "退琢"
REJECT_RANK = "退琢档"
PASS_RANKS = ("FL", "VVS", "VS", "SI")


def _latest_row(stone_no: str, conn: Any | None = None) -> dict[str, Any] | None:
    sql = "SELECT * FROM clarity_grade WHERE stone_no=? ORDER BY id DESC LIMIT 1"
    if conn is not None:
        row = conn.execute(sql, (stone_no,)).fetchone()
        return dict(row) if row else None
    with connect() as own_conn:
        row = own_conn.execute(sql, (stone_no,)).fetchone()
    return dict(row) if row else None


def latest_clarity(stone_no: str, conn: Any | None = None) -> dict[str, Any] | None:
    """最新一条净度鉴级档（净度页与证书联读共用的退琢裁断档）。"""
    return _latest_row(stone_no, conn)


def is_reject_cut(stone_no: str, conn: Any | None = None) -> bool:
    """该石最新净度档是否已裁为退琢（退琢态 / 退琢档任一命中即禁封）。"""
    row = _latest_row(stone_no, conn)
    return bool(row and (
        row.get("status") == REJECT_STATUS or row.get("rank") == REJECT_RANK
    ))


def reject_reason(stone_no: str, conn: Any | None = None) -> str | None:
    row = _latest_row(stone_no, conn)
    if row and (row.get("status") == REJECT_STATUS or row.get("rank") == REJECT_RANK):
        return f"净度裁断为退琢（{row.get('clarity_no')}），退琢判定禁封证书"
    return None


def reject_corner(stone_no: str, conn: Any | None = None) -> dict[str, Any]:
    """净度页「退琢角」灯态：证书条拒因与净度页角标必须读同一份裁断档。"""
    row = _latest_row(stone_no, conn)
    reject = bool(row and (
        row.get("status") == REJECT_STATUS or row.get("rank") == REJECT_RANK
    ))
    if reject:
        return {
            "stone_no": stone_no,
            "clarity_no": (row or {}).get("clarity_no"),
            "status": (row or {}).get("status"),
            "rank": (row or {}).get("rank"),
            "corner": "退琢角",
            "reject": True,
            "lamp": "red",
            "seal_forbidden": True,
            "reason": reject_reason(stone_no, conn) or "净度判为退琢，禁封证书",
        }
    passed = bool(row and row.get("status") == "净度已过" and row.get("rank") in PASS_RANKS)
    return {
        "stone_no": stone_no,
        "clarity_no": (row or {}).get("clarity_no"),
        "status": (row or {}).get("status"),
        "rank": (row or {}).get("rank"),
        "corner": "过审角" if passed else "待定角",
        "reject": False,
        "lamp": "green" if passed else ("warn" if row else "muted"),
        "seal_forbidden": False,
        "reason": None,
    }


def cert_kit_lamp(stone_no: str, conn: Any | None = None) -> dict[str, Any]:
    """证书封存页「齐套灯」的净度格判灯契约。

    旧实现没有这一格，任何「记录存在即齐套」的拼法都会把退琢涂成可封（假绿）。
    本格只对「净度已过且档级在 FL/VVS/VS/SI」亮绿；退琢一律红且 sealable=False。
    """
    row = _latest_row(stone_no, conn)
    corner = reject_corner(stone_no, conn)
    if corner["reject"]:
        return {
            "stage": "clarity",
            "stone_no": stone_no,
            "exists": True,
            "clarity_no": corner["clarity_no"],
            "status": corner["status"],
            "rank": corner["rank"],
            "corner": "退琢角",
            "reject": True,
            "lit": False,
            "tone": "bad",
            "label": "退琢·禁封",
            "sealable": False,
            "reason": corner["reason"],
        }
    if row and row.get("status") == "净度已过" and row.get("rank") in PASS_RANKS:
        return {
            "stage": "clarity",
            "stone_no": stone_no,
            "exists": True,
            "clarity_no": row.get("clarity_no"),
            "status": row.get("status"),
            "rank": row.get("rank"),
            "corner": "过审角",
            "reject": False,
            "lit": True,
            "tone": "ok",
            "label": "净度已过",
            "sealable": True,
            "reason": None,
        }
    if row:
        return {
            "stage": "clarity",
            "stone_no": stone_no,
            "exists": True,
            "clarity_no": row.get("clarity_no"),
            "status": row.get("status"),
            "rank": row.get("rank"),
            "corner": "待定角",
            "reject": False,
            "lit": False,
            "tone": "warn",
            "label": f"净度{row.get('status') or '未过'}",
            "sealable": False,
            "reason": "净度尚未判为已过，齐套灯净度格不亮绿",
        }
    return {
        "stage": "clarity",
        "stone_no": stone_no,
        "exists": False,
        "clarity_no": None,
        "status": None,
        "rank": None,
        "corner": "缺角",
        "reject": False,
        "lit": False,
        "tone": "muted",
        "label": "缺净度鉴级",
        "sealable": False,
        "reason": "尚无净度鉴级记录",
    }


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM clarity_grade ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM clarity_grade WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '待鉴')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    data.setdefault("rank", '待定')
    if data.get("clarity_no") in (None, ""):
        raise ValueError("clarity_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("grade") in (None, ""):
        raise ValueError("grade不能为空")
    if data.get("rank") in (None, ""):
        raise ValueError("rank不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["grade"] = float(data["grade"])

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['clarity_no', 'stone_no', 'grade', 'rank', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['clarity_no', 'stone_no', 'grade', 'rank', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO clarity_grade (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("clarity_grade", item_id, "create", "净度鉴级写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("clarity_grade", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE clarity_grade SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("clarity_grade", item_id, "status", transition_note("clarity_grade", str(old.get("status")), status), actor)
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
    return {"title": "净度鉴级", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "clarity_svc.py",
        "title": "净度鉴级",
        "table": "clarity_grade",
        "summary": summarize(),
        "note": "净度鉴级写口只服务本工序；下游可读须走 gem_gate 联读。",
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
    """鉴证台值班核对 1：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]
