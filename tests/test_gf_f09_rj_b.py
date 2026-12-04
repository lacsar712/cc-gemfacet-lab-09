# -*- coding: utf-8 -*-
"""gf_f09_rj_b · 失败测乙（分服务：clarity_svc 退琢灯 / 证书齐套灯净度格）。

场景：证书封存页有一盏「齐套灯」，灯态由各工序联读拼出。CL-RUB-04 的净度档
已经裁成「退琢」（status=退琢 / rank=退琢档），但旧 clarity_svc 只有裸 CRUD，
没有退琢角灯态；任何只看「净度记录存在 / grade 非空」的齐套算法都会把它涂成
可封绿灯（假绿）。

本文件锁定 clarity_svc 必须提供的退琢灯契约：
  - reject_corner(stone_no)：净度页对退琢角，reject=True / lamp=red / seal_forbidden；
  - cert_kit_lamp(stone_no)：证书齐套灯的「净度格」对 CL-RUB-04 必须 lit=False、
    tone=bad、sealable=False、标签含「退琢」、拒因含「退琢」；
  - 对照组（净度已过 VVS）必须亮绿可封，防止把所有石头一律涂红（单点救齐式造假）。

红阶段预期：当前 clarity_svc 无这些函数，pytest 以 AttributeError 红；
即便以旧裸写口对照，退琢态也从未被任何灯读取——夹具先红，才准改。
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
from services import clarity_svc  # noqa: E402

STONE = "CL-RUB-04"
CLARITY_NO = "CL-RUB-04"
GREEN_STONE = "ST-F09-GREEN"
GREEN_NO = "CL-F09-GREEN"
TS = "2026-12-04T08:00:00Z"


def _patch_db(tmp_path, monkeypatch, tag: str) -> None:
    data_dir = tmp_path / f"gf_f09_b_{tag}"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(db, "DATA_DIR", data_dir)
    monkeypatch.setattr(db, "DB_PATH", data_dir / "gemfacet.sqlite3")
    monkeypatch.setenv("GEMFACET_DATA", str(data_dir))
    ensure_db()


def _add_clarity(stone: str, clarity_no: str, grade: float, rank: str, status: str,
                 note: str = "") -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO clarity_grade(clarity_no,stone_no,grade,rank,status,note,actor,"
            "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (clarity_no, stone, grade, rank, status, note, "f09", TS, TS),
        )
        conn.commit()


def _prepare_reject(tmp_path, monkeypatch):
    _patch_db(tmp_path, monkeypatch, "reject")
    _add_clarity(STONE, CLARITY_NO, 61.0, "退琢档", "退琢", "CL-RUB-04 净度裁断退琢")


def _prepare_green(tmp_path, monkeypatch):
    _patch_db(tmp_path, monkeypatch, "green")
    _add_clarity(GREEN_STONE, GREEN_NO, 92.0, "VVS", "净度已过", "高净样")


# ---------------------------------------------------------------------------
# 失败测乙：证书齐套灯不得把退琢涂成可封
# ---------------------------------------------------------------------------

def test_b1_reject_corner_matches_clarity_page_bad_角(tmp_path, monkeypatch):
    _prepare_reject(tmp_path, monkeypatch)
    corner = clarity_svc.reject_corner(STONE)
    assert corner["stone_no"] == STONE
    assert corner["clarity_no"] == CLARITY_NO
    assert corner["status"] == "退琢"
    assert corner["rank"] == "退琢档"
    assert corner["corner"] == "退琢角"
    assert corner["reject"] is True
    assert corner["lamp"] == "red"
    assert corner["seal_forbidden"] is True
    assert "退琢" in str(corner["reason"])


def test_b2_cert_kit_lamp_must_not_paint_reject_sealable(tmp_path, monkeypatch):
    _prepare_reject(tmp_path, monkeypatch)
    lamp = clarity_svc.cert_kit_lamp(STONE)
    # 这是「证书齐套灯」净度格的判灯契约：旧实现缺这一格 -> 假绿
    assert lamp["stage"] == "clarity"
    assert lamp["stone_no"] == STONE
    assert lamp["exists"] is True
    assert lamp["reject"] is True
    assert lamp["lit"] is False, "退琢格不得点亮齐套绿灯"
    assert lamp["tone"] == "bad"
    assert lamp["sealable"] is False, "误把退琢涂成可封即假绿"
    assert "退琢" in str(lamp["label"])
    assert "退琢" in str(lamp["reason"])


def test_b3_reject_predicate_reads_latest_row_not_grade_presence(tmp_path, monkeypatch):
    """假绿根源：只看 grade 非空 / 记录存在。退琢档也有 grade=61，必须按状态/档判。"""
    _prepare_reject(tmp_path, monkeypatch)
    assert clarity_svc.is_reject_cut(STONE) is True
    assert clarity_svc.latest_clarity(STONE)["grade"] == 61.0
    assert clarity_svc.reject_reason(STONE) is not None and "退琢" in clarity_svc.reject_reason(STONE)


def test_b4_passing_clarity_lamp_is_green_not_all_red(tmp_path, monkeypatch):
    _prepare_green(tmp_path, monkeypatch)
    corner = clarity_svc.reject_corner(GREEN_STONE)
    assert corner["reject"] is False
    assert corner["lamp"] == "green"
    assert corner["seal_forbidden"] is False
    lamp = clarity_svc.cert_kit_lamp(GREEN_STONE)
    assert lamp["lit"] is True
    assert lamp["tone"] == "ok"
    assert lamp["sealable"] is True
    assert lamp["label"] == "净度已过"


def test_b5_missing_clarity_is_muted_not_green(tmp_path, monkeypatch):
    _patch_db(tmp_path, monkeypatch, "empty")
    lamp = clarity_svc.cert_kit_lamp("ST-NO-CLARITY")
    assert lamp["exists"] is False
    assert lamp["lit"] is False
    assert lamp["tone"] == "muted"
    assert lamp["sealable"] is False
    assert clarity_svc.is_reject_cut("ST-NO-CLARITY") is False
