# -*- coding: utf-8 -*-
"""tests/test_tp_f10_bk_b.py · 失败测乙（回改对账灯假绿）。

故障形态：封后仍能回草稿时，出堆干仓页的『回改对账灯』会把已封存的
BL-勐海01 涂成『可回草稿绿』，拼配表 / 联读锁 / 干仓旁灯三处口径不一致。
假绿分属 blend_svc、pile_gate、store_svc，禁止只改一处。

本文件先红后绿：
  乙1  store_svc.dry_side_lamp() 必须把 BL-勐海01/PILE-勐海01 点成红灯（不得绿）；
  乙2  blend_svc 读引用（拆开已封存/草稿）、pile_gate 联读锁裁决、store_svc 旁灯
       三者对 BL-勐海01 的账实结论一致；拼配表与封存详情对读；
  乙3  夹具『已封存偷回草稿』（绕过写口插同号草稿影子行）必须先被对账灯/联读对账
       抓成账实异常，灯保持红、可回改集合仍排除该键。
"""
from __future__ import annotations

from pathlib import Path

import pytest

import _f10kit as kit
from services import blend_svc, pile_gate, store_svc

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def dbh(tmp_path):
    return kit.FreshTeaDB(tmp_path)


@pytest.fixture()
def srv(dbh):
    server = kit.TeaServer()
    try:
        yield server
    finally:
        server.stop()


def _lamp_for_menghai(board: dict) -> dict:
    hits = [i for i in board["items"] if i.get("pile_no") == kit.CHAIN["pile_no"]]
    assert hits, "干仓旁灯缺少 PILE-勐海01 行"
    return hits[0]


# ── 乙1：干仓旁灯不得把已封存涂成可回草稿绿 ──────────────────────────────
def test_乙1_干仓旁灯_已封存亮红不亮绿(dbh, srv):
    board = store_svc.dry_side_lamp()
    lamp = _lamp_for_menghai(board)

    assert lamp["blend_no"] == "BL-勐海01"
    assert lamp["blend_status"] == "已封存"
    assert lamp["lamp"] == "red", f"已封存被涂成 {lamp['lamp']}：{lamp}"
    assert lamp["lamp"] != "green"
    assert "已封存" in lamp["lamp_zh"] or "禁回" in lamp["lamp_zh"]
    assert "账册" in lamp["reason"] or "联读锁" in lamp["reason"] or "已封存" in lamp["reason"]
    assert lamp["revertable"] is False

    # HTTP 旁灯端点同口径
    token = srv.login("dispatcher")
    status, body = srv.get("/api/drystores/lamp", token)
    assert status == 200, body
    http_lamp = _lamp_for_menghai(body)
    assert http_lamp["lamp"] == "red"
    assert http_lamp["revertable"] is False

    # 前端干仓页必须有旁灯接线与灯色样式
    js = (ROOT / "frontend" / "js" / "pages" / "drystores.js").read_text(encoding="utf-8")
    html = (ROOT / "frontend" / "drystores.html").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "css" / "teapile.css").read_text(encoding="utf-8")
    assert "/api/drystores/lamp" in js
    assert "lamp-box" in html
    assert "lamp-red" in css and "lamp-green" in css


# ── 乙2：blend_svc / pile_gate / store_svc 三处口径一致，拼配表对详情 ────
def test_乙2_三服务对账一致_拼配表与封存详情对读(dbh, srv):
    # 1) 拼配读引用拆开已封存与草稿
    reads = blend_svc.read_board()
    sealed_keys = [r["blend_no"] for r in reads["sealed"]]
    draft_keys = [r["blend_no"] for r in reads["drafts"]]
    revertable_keys = reads["revertable_keys"]
    assert "BL-勐海01" in sealed_keys
    assert "BL-景迈03" in draft_keys
    assert "BL-勐海01" not in revertable_keys
    assert "BL-景迈03" in revertable_keys

    # 2) pile_gate 联读锁裁决 + 对账灯
    verdict = pile_gate.verdict_for_row(dbh.get_blend(dbh.blend01_id))
    assert verdict["allowed"] is False
    assert verdict["code"] == "SEALED_REVERT_DENIED"
    gate_recon = pile_gate.reconcile_lamps()
    g_item = next(i for i in gate_recon["items"] if i["blend_no"] == "BL-勐海01")
    assert g_item["lamp"] == "red"
    assert gate_recon["locked_keys"] == ["BL-勐海01"]

    # 3) store_svc 干仓旁灯同结论
    lamp = _lamp_for_menghai(store_svc.dry_side_lamp())
    assert lamp["lamp"] == "red" and lamp["revertable"] is False

    # 4) HTTP 封存详情与拼配列表对读
    token = srv.login("dispatcher")
    st, list_body = srv.get("/api/blends", token)
    assert st == 200
    table_row = next(r for r in list_body["items"] if r["blend_no"] == "BL-勐海01")
    st, detail = srv.get(f"/api/blends/{dbh.blend01_id}/detail", token)
    assert st == 200
    assert detail["item"]["status"] == table_row["status"] == "已封存"
    assert detail["verdict"]["allowed"] is False

    # 5) 联读快照（五页主链跨表账实）：干仓 DS-01 与拼配 BL-勐海01 互相指对
    st, snap = srv.get("/api/gate/snapshot?pile_no=PILE-勐海01", token)
    assert st == 200
    assert snap["store"]["store_no"] == "DS-01" and snap["store"]["status"] == "已干仓"
    assert snap["blend"]["blend_no"] == "BL-勐海01" and snap["blend"]["status"] == "已封存"


# ── 乙3：夹具『已封存偷回草稿』先红——影子行必须被对账抓出 ───────────────
def test_乙3_偷回草稿影子被对账灯抓红且不进可回改集合(dbh):
    shadow_id = dbh.insert_shadow_draft("BL-勐海01")
    assert dbh.count_blend_rows("BL-勐海01") == 2  # 封存原行 + 偷回草稿影子

    # 干仓旁灯：该链仍红，且报账实异常（同号双行 / 封后影子）
    board = store_svc.dry_side_lamp()
    lamp = _lamp_for_menghai(board)
    assert lamp["lamp"] == "red", lamp
    assert lamp["revertable"] is False
    anomalies = board.get("anomalies", [])
    assert any("BL-勐海01" in (a.get("ref") or "") for a in anomalies), anomalies
    assert any(("双行" in a.get("text", "")) or ("影子" in a.get("text", "")) or ("不符" in a.get("text", ""))
               for a in anomalies), anomalies

    # 联读对账同样抓出
    recon = pile_gate.reconcile_lamps()
    assert recon["anomalies"], recon
    assert any("BL-勐海01" in (a.get("ref") or "") for a in recon["anomalies"])

    # 可回改集合以账册锁为准：即使表里多了草稿影子行，BL-勐海01 仍被排除
    reads = blend_svc.read_board()
    assert "BL-勐海01" not in reads["revertable_keys"]
    assert shadow_id != dbh.blend01_id

    # 此时走写口回改依旧被联读锁拒（影子行也不能把封存键冲开）
    shadow_row = blend_svc.get_item(shadow_id)
    with pytest.raises(pile_gate.SealedRevertDenied):
        pile_gate.guard_row(shadow_row, "联读员甲")
    with pytest.raises(pile_gate.SealedRevertDenied):
        blend_svc.revert_to_draft(dbh.blend01_id, "联读员甲")

    # 账实终态：原封存行未被破坏
    assert dbh.get_blend(dbh.blend01_id)["status"] == "已封存"
