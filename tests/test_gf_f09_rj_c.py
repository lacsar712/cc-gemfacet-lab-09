# -*- coding: utf-8 -*-
"""gf_f09_rj_c · 争用失败测（分服务：mount_svc 镶托旁证 + 同石单轨占用形态）。

场景：两名「联读席」同时抢同一退琢石 CL-RUB-04 的封证口——
  - 席 A 在证书条上对同一张草稿证书点「封存」（cert_svc.update_status）；
  - 席 B 同时用另一证书号直写一张「已封存」（cert_svc.create_item）。
旧链路无事务、无占用、封证口不联读退琢态，两路都会成功并各自入账
（互相覆盖 / 双落，封存行上涨）。

本文件把争用安全拆到 mount_svc 的镶托旁证与占用形态上验收：
  - mount_svc.seal_evidence(stone_no)：镶托档须能旁证 MT-RUB-04「已出证」且挂本石，
    并读出 seal_occupancy 单轨占用（退琢石在被拒前不得占轨 -> occupancy is None）；
  - 并发抢封 CL-RUB-04：两路都必须被拒且拒因含「退琢」，cert_seal 仍只有那张草稿、
    零「已封存」、零 occupancy / attest_snapshot；
  - 对照组：全链齐套石 ST-F09-RACE 两席并发点同一张草稿，事务 + BEGIN IMMEDIATE +
    seal_occupancy 主键保证「同石封存单轨」：证书行只有一条且为已封存，
    attest_snapshot 恰好一张、seal_occupancy 恰好一条。

红阶段预期：当前代码下 c1/c2 的并发双成断言直接失败（DID NOT RAISE / 双成功），
c3 因 mount_svc 无 occupancy 接口而 error——争用夹具先红，才准改。
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import db  # noqa: E402
from db import connect, ensure_db  # noqa: E402
from services import cert_svc, mount_svc  # noqa: E402

STONE = "CL-RUB-04"
MOUNT_NO = "MT-RUB-04"
DRAFT_CERT_NO = "CE-RUB-04-D0"
RACE_CERT_NO = "CE-RUB-04-B"
RACE_STONE = "ST-F09-RACE"
RACE_MOUNT = "MT-F09-RACE"
RACE_DRAFT = "CE-F09-RACE-D0"
TS = "2026-12-04T08:00:00Z"


def _patch_db(tmp_path, monkeypatch, tag: str) -> None:
    data_dir = tmp_path / f"gf_f09_c_{tag}"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(db, "DATA_DIR", data_dir)
    monkeypatch.setattr(db, "DB_PATH", data_dir / "gemfacet.sqlite3")
    monkeypatch.setenv("GEMFACET_DATA", str(data_dir))
    ensure_db()


def _full_chain(conn, *, stone: str, clarity_no: str, clarity_status: str,
                rank: str, mount_no: str, cert_no: str, cert_status: str) -> int:
    conn.execute(
        "INSERT INTO stone_intake(stone_no,origin,carat_raw,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (stone, "缅甸抹谷·争用样", 3.6, "已点收", "race_gf_reject_09", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO cut_plan(plan_no,stone_no,cut_style,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (f"PL-{stone}", stone, "明亮式", "正式切向", "", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO rough_grind(rough_no,stone_no,plan_no,grit,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (f"RG-{stone}", stone, f"PL-{stone}", 400.0, "粗磨完工", "", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO facet_cut(facet_no,stone_no,face_count,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (f"FC-{stone}", stone, 58, "精琢齐", "", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO clarity_grade(clarity_no,stone_no,grade,rank,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (clarity_no, stone, 61.0 if clarity_status == "退琢" else 90.0, rank, clarity_status,
         "争用退琢" if clarity_status == "退琢" else "争用过审", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO carat_weigh(weigh_no,stone_no,carat_final,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (f"CW-{stone}", stone, 3.62, "已复称", "", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO mount_issue(mount_no,stone_no,mount_style,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (mount_no, stone, "六爪铂金", "已出证", "镶托旁证齐", "f09", TS, TS),
    )
    cur = conn.execute(
        "INSERT INTO cert_seal(cert_no,stone_no,mount_no,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (cert_no, stone, mount_no, cert_status, "争用草稿", "f09", TS, TS),
    )
    return int(cur.lastrowid)


def _prepare_reject_race(tmp_path, monkeypatch) -> int:
    _patch_db(tmp_path, monkeypatch, "reject")
    with connect() as conn:
        draft_id = _full_chain(
            conn, stone=STONE, clarity_no="CL-RUB-04", clarity_status="退琢",
            rank="退琢档", mount_no=MOUNT_NO, cert_no=DRAFT_CERT_NO, cert_status="草稿证书",
        )
        conn.commit()
    return draft_id


def _prepare_ready_race(tmp_path, monkeypatch) -> int:
    _patch_db(tmp_path, monkeypatch, "ok")
    with connect() as conn:
        draft_id = _full_chain(
            conn, stone=RACE_STONE, clarity_no="CL-F09-RACE", clarity_status="净度已过",
            rank="VVS", mount_no=RACE_MOUNT, cert_no=RACE_DRAFT, cert_status="草稿证书",
        )
        conn.commit()
    return draft_id


def _cert_rows(stone: str) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM cert_seal WHERE stone_no=? ORDER BY id", (stone,))]


def _count(table: str, where: str, args: tuple) -> int:
    with connect() as conn:
        return int(conn.execute(f"SELECT COUNT(*) AS c FROM {table} WHERE {where}", args).fetchone()["c"])


def _run_two_seats(seat_a, seat_b) -> list[tuple[str, str]]:
    """两路联读席在屏障后同时出手；返回 [(outcome, detail)]，outcome ∈ ok/blocked/error。"""
    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, str]] = []
    lock = threading.Lock()

    def run(name: str, fn):
        barrier.wait(timeout=10)
        try:
            result = fn()
            with lock:
                outcomes.append(("ok", f"{name}:{result.get('status') if isinstance(result, dict) else result}"))
        except Exception as exc:  # 争用测试要收集每一路的真实结局，不能让线程静默
            with lock:
                outcomes.append(("blocked", f"{name}:{type(exc).__name__}:{exc}"))

    t1 = threading.Thread(target=run, args=("席A", seat_a), name="joint-seat-A")
    t2 = threading.Thread(target=run, args=("席B", seat_b), name="joint-seat-B")
    t1.start(); t2.start()
    t1.join(timeout=30); t2.join(timeout=30)
    assert not t1.is_alive() and not t2.is_alive(), "并发封证线程超时"
    assert len(outcomes) == 2
    return outcomes


# ---------------------------------------------------------------------------
# 争用失败测：同一退琢石两端同时封存 -> 双成必须不发生
# ---------------------------------------------------------------------------

def test_c1_two_seats_same_draft_race_reject_both_blocked(tmp_path, monkeypatch):
    draft_id = _prepare_reject_race(tmp_path, monkeypatch)

    outcomes = _run_two_seats(
        lambda: cert_svc.update_status(draft_id, "已封存", "联读席A"),
        lambda: cert_svc.update_status(draft_id, "已封存", "联读席B"),
    )
    for outcome, detail in outcomes:
        assert outcome == "blocked", f"退琢石同稿抢封必须两路皆拒，实际：{outcomes}"
        assert "退琢" in detail, f"每路拒因都须卡在退琢：{detail}"

    rows = _cert_rows(STONE)
    assert len(rows) == 1 and rows[0]["id"] == draft_id
    assert rows[0]["status"] == "草稿证书"
    assert _count("cert_seal", "stone_no=? AND status='已封存'", (STONE,)) == 0
    assert _count("seal_occupancy", "stone_no=?", (STONE,)) == 0
    assert _count("attest_snapshot", "stone_no=?", (STONE,)) == 0

    # mount_svc 镶托旁证：旁证档本身齐（已出证、挂本石），但未形成占用形态
    evidence = mount_svc.seal_evidence(STONE)
    assert evidence["issued"] is True
    assert evidence["mount_no"] == MOUNT_NO
    assert evidence["occupancy"] is None


def test_c2_two_write_ports_race_reject_no_double_landing(tmp_path, monkeypatch):
    draft_id = _prepare_reject_race(tmp_path, monkeypatch)
    assert _cert_rows(STONE)[0]["id"] == draft_id

    outcomes = _run_two_seats(
        # 席 A：证书条状态流转口（同一张草稿）
        lambda: cert_svc.update_status(draft_id, "已封存", "联读席A"),
        # 席 B：本工序写入直写口（另一证书号、直接带已封存）
        lambda: cert_svc.create_item(
            {"cert_no": RACE_CERT_NO, "stone_no": STONE, "mount_no": MOUNT_NO,
             "status": "已封存", "note": "抢封双落"},
            "联读席B",
        ),
    )
    successes = [o for o in outcomes if o[0] == "ok"]
    assert successes == [], f"退琢石两路并发不得双成功：{outcomes}"
    assert all("退琢" in detail for _, detail in outcomes), outcomes

    rows = _cert_rows(STONE)
    assert len(rows) == 1, f"并发抢封后证书行必须单轨不涨，实际 {len(rows)} 行：{rows}"
    assert rows[0]["cert_no"] == DRAFT_CERT_NO
    assert rows[0]["status"] == "草稿证书"
    assert not [r for r in rows if r["cert_no"] == RACE_CERT_NO]
    assert _count("cert_seal", "stone_no=? AND status='已封存'", (STONE,)) == 0


def test_c3_ready_stone_concurrent_seal_is_single_track(tmp_path, monkeypatch):
    draft_id = _prepare_ready_race(tmp_path, monkeypatch)
    outcomes = _run_two_seats(
        lambda: cert_svc.update_status(draft_id, "已封存", "联读席A"),
        lambda: cert_svc.update_status(draft_id, "已封存", "联读席B"),
    )
    # 齐套石允许封证；并发下两路至多是「首封 + 幂等命中」，不得报错逃逸
    assert all(o[0] == "ok" for o in outcomes), outcomes

    rows = _cert_rows(RACE_STONE)
    assert len(rows) == 1, "同石同稿并发只能有一条证书轨"
    assert rows[0]["status"] == "已封存"
    assert rows[0]["id"] == draft_id
    occ = mount_svc.occupancy_get(RACE_STONE)
    assert occ is not None and occ["cert_id"] == draft_id and occ["state"] == "已封存"
    assert _count("seal_occupancy", "stone_no=?", (RACE_STONE,)) == 1
    assert _count("attest_snapshot", "stone_no=?", (RACE_STONE,)) == 1
