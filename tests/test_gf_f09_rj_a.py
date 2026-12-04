# -*- coding: utf-8 -*-
"""gf_f09_rj_a · 失败测甲（分服务：cert_svc 封存写口）。

场景：CL-RUB-04 已在净度鉴级裁成「退琢」，且其余七段全部齐套
（原石已点收 / 切向正式 / 粗磨完工 / 精琢齐 58 面 / 克拉已复称 / 镶托已出证），
唯独退琢这一格是红角。旧封存写口只校验状态词表，不联读净度退琢态，
于是对退琢石仍能写出 ``已封存``，cert_seal 封存行上涨。

本文件只认四条过关线中的 cert_svc 侧两条：
  1. 对 CL-RUB-04 的任何「已封存」写口（create 直写 / status 流转）都必须拒；
  2. cert_seal 中 CL-RUB-04 的封存行不涨、不出现「已封存」，草稿档保持草稿；
     净度退琢裁断档不得被拒刷回写。

Track A（本链择轨）：非退琢全链齐套石封证时写 ``attest_snapshot`` 鉴证快照表，
并占 ``seal_occupancy`` 单轨；退琢石在同事务跨表联剔阶段即被拒，不落任何轨。

红阶段预期：本文件在未修改 backend 前运行应当失败（create/update 双双 DID NOT RAISE，
a3 因新表尚不存在而 error）——即「退琢偷封存」夹具先红。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import db  # noqa: E402
from db import connect, ensure_db  # noqa: E402
from services import cert_svc  # noqa: E402

STONE = "CL-RUB-04"
CLARITY_NO = "CL-RUB-04"
MOUNT_NO = "MT-RUB-04"
DRAFT_CERT_NO = "CE-RUB-04-D0"
SEAL_CERT_NO = "CE-RUB-04-S1"
READY_STONE = "ST-F09-OK"
READY_MOUNT = "MT-F09-OK"
READY_DRAFT = "CE-F09-OK-D0"
TS = "2026-12-04T08:00:00Z"


def _patch_db(tmp_path, monkeypatch, tag: str) -> None:
    data_dir = tmp_path / f"gf_f09_a_{tag}"
    data_dir.mkdir(parents=True, exist_ok=True)
    # db.DATA_DIR / DB_PATH 在 import 期绑定，测试必须显式改模块全局，
    # connect()/ensure_db() 运行时按模块全局寻址，线程内同样可见。
    monkeypatch.setattr(db, "DATA_DIR", data_dir)
    monkeypatch.setattr(db, "DB_PATH", data_dir / "gemfacet.sqlite3")
    monkeypatch.setenv("GEMFACET_DATA", str(data_dir))
    ensure_db()


def _insert_chain(conn, *, stone: str, clarity_no: str, clarity_status: str,
                  rank: str, mount_no: str, mount_status: str = "已出证",
                  ready: bool = True) -> None:
    """插入一条八段琢链；ready=False 时把粗磨/精琢留成未完工（本文件不用）。"""
    conn.execute(
        "INSERT INTO stone_intake(stone_no,origin,carat_raw,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (stone, "缅甸抹谷·f09样", 3.6, "已点收", "联读席夹具", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO cut_plan(plan_no,stone_no,cut_style,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (f"PL-{stone}", stone, "明亮式", "正式切向", "", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO rough_grind(rough_no,stone_no,plan_no,grit,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (f"RG-{stone}", stone, f"PL-{stone}", 400.0, "粗磨完工" if ready else "粗磨中",
         "", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO facet_cut(facet_no,stone_no,face_count,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (f"FC-{stone}", stone, 58, "精琢齐" if ready else "精琢中", "", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO clarity_grade(clarity_no,stone_no,grade,rank,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (clarity_no, stone, 61.0 if clarity_status == "退琢" else 91.0, rank, clarity_status,
         "净度裁断" if clarity_status == "退琢" else "净度已过", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO carat_weigh(weigh_no,stone_no,carat_final,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (f"CW-{stone}", stone, 3.62, "已复称", "", "f09", TS, TS),
    )
    conn.execute(
        "INSERT INTO mount_issue(mount_no,stone_no,mount_style,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (mount_no, stone, "六爪铂金", mount_status, "镶托旁证", "f09", TS, TS),
    )


def _prepare_rub04(tmp_path, monkeypatch):
    _patch_db(tmp_path, monkeypatch, "rub04")
    with connect() as conn:
        _insert_chain(
            conn, stone=STONE, clarity_no=CLARITY_NO,
            clarity_status="退琢", rank="退琢档", mount_no=MOUNT_NO,
        )
        conn.execute(
            "INSERT INTO cert_seal(cert_no,stone_no,mount_no,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (DRAFT_CERT_NO, STONE, MOUNT_NO, "草稿证书", "CL-RUB-04 证书条待封档", "f09", TS, TS),
        )
        conn.commit()


def _prepare_ready(tmp_path, monkeypatch):
    _patch_db(tmp_path, monkeypatch, "ok")
    with connect() as conn:
        _insert_chain(
            conn, stone=READY_STONE, clarity_no="CL-F09-OK",
            clarity_status="净度已过", rank="VVS", mount_no=READY_MOUNT,
        )
        conn.execute(
            "INSERT INTO cert_seal(cert_no,stone_no,mount_no,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (READY_DRAFT, READY_STONE, READY_MOUNT, "草稿证书", "对照组待封", "f09", TS, TS),
        )
        conn.commit()


def _cert_rows(stone: str) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM cert_seal WHERE stone_no=? ORDER BY id", (stone,))]


# ---------------------------------------------------------------------------
# 失败测甲：退琢石写「已封存」必须被拒，封存行不涨
# ---------------------------------------------------------------------------

def test_a1_create_sealed_for_reject_must_raise_and_not_grow(tmp_path, monkeypatch):
    _prepare_rub04(tmp_path, monkeypatch)
    before = len(_cert_rows(STONE))
    assert before == 1

    with pytest.raises(ValueError) as exc_info:
        cert_svc.create_item(
            {"cert_no": SEAL_CERT_NO, "stone_no": STONE, "mount_no": MOUNT_NO,
             "status": "已封存", "note": "退琢仍点封（偷封）"},
            "联读席-甲",
        )

    message = str(exc_info.value)
    assert "退琢" in message, f"拒因必须卡在证书条并含「退琢」，实际：{message}"
    rows = _cert_rows(STONE)
    assert len(rows) == before, "退琢石不得新增证书封存行"
    assert not [r for r in rows if r["status"] == "已封存"], "退琢石不得落出已封存行"
    assert not [r for r in rows if r["cert_no"] == SEAL_CERT_NO], "偷封证书号不得入账"


def test_a2_draft_status_to_sealed_must_be_rejected_and_clarity_locked(tmp_path, monkeypatch):
    _prepare_rub04(tmp_path, monkeypatch)
    draft = next(r for r in _cert_rows(STONE) if r["cert_no"] == DRAFT_CERT_NO)

    with pytest.raises(ValueError) as exc_info:
        cert_svc.update_status(draft["id"], "已封存", "联读席-乙")
    assert "退琢" in str(exc_info.value)

    rows = _cert_rows(STONE)
    assert len(rows) == 1, "状态流转被拒后不得新增行"
    assert rows[0]["id"] == draft["id"]
    assert rows[0]["status"] == "草稿证书", "拒刷回写：草稿证书不得被改成已封存"

    # 锁定退琢裁断档：净度行必须原样保留退琢角，不得被刷成净度已过
    with connect() as conn:
        clarity = conn.execute(
            "SELECT status, rank, note FROM clarity_grade WHERE clarity_no=?", (CLARITY_NO,)
        ).fetchone()
    assert clarity["status"] == "退琢"
    assert clarity["rank"] == "退琢档"


def test_a3_reject_reason_surfaces_in_cert_lamp_bar(tmp_path, monkeypatch):
    _prepare_rub04(tmp_path, monkeypatch)
    bundle = cert_svc.seal_lamp_bundle(STONE)
    assert bundle["stone_no"] == STONE
    assert bundle["sealable"] is False
    assert bundle["tone"] == "bad"
    assert "退琢" in bundle["bar"], "拒因必须卡在证书条（bar）"
    assert bundle["reject_corner"]["reject"] is True
    assert bundle["mount_evidence"]["issued"] is True  # 镶托旁证本身齐，挡点在退琢


def test_a4_ready_stone_seals_track_a_snapshot_and_occupancy(tmp_path, monkeypatch):
    _prepare_ready(tmp_path, monkeypatch)
    draft = next(r for r in _cert_rows(READY_STONE) if r["cert_no"] == READY_DRAFT)

    item = cert_svc.update_status(draft["id"], "已封存", "联读席-丙")
    assert item["status"] == "已封存"

    rows = _cert_rows(READY_STONE)
    assert [r["status"] for r in rows] == ["已封存"]
    with connect() as conn:
        snaps = [dict(r) for r in conn.execute(
            "SELECT * FROM attest_snapshot WHERE stone_no=? ORDER BY id", (READY_STONE,))]
        occ = conn.execute(
            "SELECT * FROM seal_occupancy WHERE stone_no=?", (READY_STONE,)).fetchone()
        audit_seal = conn.execute(
            "SELECT COUNT(*) AS c FROM audit_trail WHERE entity='cert_seal' AND action='seal'"
        ).fetchone()["c"]
    assert len(snaps) == 1, "Track A：非退琢封证须写鉴证快照表"
    assert snaps[0]["cert_no"] == READY_DRAFT
    assert "净度已过" in snaps[0]["chain_json"]
    assert occ is not None and occ["cert_id"] == draft["id"], "须占同石单轨占用"
    assert audit_seal >= 1


def test_a5_reject_seal_leaves_no_occupancy_or_snapshot(tmp_path, monkeypatch):
    _prepare_rub04(tmp_path, monkeypatch)
    draft = next(r for r in _cert_rows(STONE) if r["cert_no"] == DRAFT_CERT_NO)
    with pytest.raises(ValueError):
        cert_svc.update_status(draft["id"], "已封存", "联读席-丁")
    with connect() as conn:
        occ = conn.execute("SELECT COUNT(*) AS c FROM seal_occupancy WHERE stone_no=?", (STONE,)).fetchone()["c"]
        snaps = conn.execute("SELECT COUNT(*) AS c FROM attest_snapshot WHERE stone_no=?", (STONE,)).fetchone()["c"]
    assert occ == 0 and snaps == 0
