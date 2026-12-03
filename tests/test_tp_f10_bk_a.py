# -*- coding: utf-8 -*-
"""tests/test_tp_f10_bk_a.py · 失败测甲（验核四条）。

场景：BL-勐海01 已封存（拼配封存确认已封存），联读席点「回改草稿」。
本文件先于实现编写：当前快照里 blend_svc 没有回改闸口、/revert-draft 不存在，
因此首跑必须全红；实现后必须全绿。

验核四条（题目原话）：
  1. 回改草稿不落行（blend_seal 不新增行、BL-勐海01 下不出现草稿行、计数不抬升）；
  2. 拒因挂在封存态条（409 载荷 deny.hang=seal_state_bar，前端封存态条有挂载接线）；
  3. 状态仍已封存（拼配表行与封存详情都对「已封存」）；
  4. 本窗回草稿一律失败（同一会话连续多次 + 双请求面，全部被拒，拒因入账册）。
"""
from __future__ import annotations

from pathlib import Path

import pytest

import _f10kit as kit
from services import blend_svc, pile_gate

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


# ── 验核 1：回改草稿不落行 ──────────────────────────────────────────────
def test_甲1_封后回改不落行且计数不抬升(dbh):
    total_before = dbh.total_blend_rows()
    key_draft_before = dbh.count_blend_rows(kit.CHAIN["blend_no"], "草稿拼配")
    assert dbh.get_blend(dbh.blend01_id)["status"] == "已封存"

    with pytest.raises(pile_gate.SealedRevertDenied) as exc:
        blend_svc.revert_to_draft(dbh.blend01_id, "联读员甲")

    # 拒因必须是封后锁，而不是别的错误
    assert "已封存" in str(exc.value)
    # 不落行：总行数不变；BL-勐海01 名下没有任何草稿行
    assert dbh.total_blend_rows() == total_before
    assert dbh.count_blend_rows(kit.CHAIN["blend_no"], "草稿拼配") == key_draft_before == 0
    # 原行仍在且仍是同一行（没有被 UPDATE 成草稿、没有被影子行顶替）
    row = dbh.get_blend(dbh.blend01_id)
    assert row["blend_no"] == "BL-勐海01"
    assert row["status"] == "已封存"


# ── 验核 2：拒因挂在封存态条（服务载荷 + HTTP + 前端接线） ───────────────
def test_甲2_拒因载荷挂封存态条(dbh, srv):
    token = srv.login("dispatcher")
    status, body = srv.revert_draft(dbh.blend01_id, token)

    assert status == 409, body
    assert body.get("code") == "SEALED_REVERT_DENIED", body
    deny = body.get("deny") or {}
    assert deny.get("hang") == "seal_state_bar", deny
    assert deny.get("status") == "已封存", deny
    assert deny.get("blend_no") == "BL-勐海01", deny
    assert "已封存" in (body.get("error") or "")
    assert "账册" in (body.get("error") or "") or "联读锁" in (body.get("error") or "")

    # 拒因已落渥堆切流账册，刷新后封存态条仍能读到同一条拒因
    ledger = dbh.ledger()
    assert ledger is not None
    assert ledger["deny_count"] >= 1
    assert "已封存" in (ledger["last_deny_reason"] or "")


def test_甲2b_前端拒因挂载在封存态条上():
    js = (ROOT / "frontend" / "js" / "pages" / "blends.js").read_text(encoding="utf-8")
    html = (ROOT / "frontend" / "blends.html").read_text(encoding="utf-8")
    # 回改按钮走专用闸口
    assert "/api/blends/" in js and "/revert-draft" in js
    # 封存态条结构 + 拒因槽位
    assert "seal-state-bar" in js
    assert "seal-bar-deny" in js or "deny-slot" in js
    # 失败时把拒因写进该条，而不是只弹全局 flash
    assert "deny" in js and ("seal-bar-deny" in js or "deny-slot" in js)
    # 回改栏改读可回改集合
    assert "/api/blends/revertable" in js
    # 账册卡
    assert "/api/gate/ledger" in js
    assert 'id="ledger-box"' in html
    assert 'id="revert-set-bar"' in html


# ── 验核 3：状态仍已封存，拼配表与封存详情对读 ─────────────────────────
def test_甲3_状态仍已封存且详情对封存态(dbh, srv):
    token = srv.login("dispatcher")

    # 先打一次被拒，再对读
    st, body = srv.revert_draft(dbh.blend01_id, token)
    assert st == 409

    st, rows_body = srv.get("/api/blends", token)
    assert st == 200
    row = next(r for r in rows_body["items"] if r["id"] == dbh.blend01_id)
    assert row["status"] == "已封存"  # 拼配表

    st, detail = srv.get(f"/api/blends/{dbh.blend01_id}/detail", token)
    assert st == 200, detail
    assert detail["item"]["status"] == "已封存"  # 封存详情
    assert detail["verdict"]["allowed"] is False
    assert detail["verdict"]["code"] == "SEALED_REVERT_DENIED"
    assert detail["lock"]["blend_no"] == "BL-勐海01"
    # 详情里的主链快照同样指向已干仓 DS-01 / 已达终点 JG-01
    assert detail["snapshot"]["store"]["store_no"] == "DS-01"
    assert detail["snapshot"]["judge"]["status"] == "已达终点"


# ── 验核 4：本窗回草稿一律失败（连续尝试 + 只读账号） ──────────────────
def test_甲4_本窗多次回草稿一律失败(dbh, srv):
    token = srv.login("dispatcher")
    for i in range(3):
        status, body = srv.revert_draft(dbh.blend01_id, token)
        assert status == 409, (i, status, body)
        assert body["code"] == "SEALED_REVERT_DENIED"

    # 服务层同一窗口再试两次，同样一律拒绝
    for _ in range(2):
        with pytest.raises(pile_gate.SealedRevertDenied):
            blend_svc.revert_to_draft(dbh.blend01_id, "联读员甲")

    # 账册拒因计数 = HTTP 3 + 服务 2 = 5（每次拒绝都留痕）
    ledger = dbh.ledger()
    assert ledger["deny_count"] == 5, ledger

    # 终态四条不变
    assert dbh.get_blend(dbh.blend01_id)["status"] == "已封存"
    assert dbh.total_blend_rows() == 2  # 种子两行，未落新行

    # 只读联读席（observer）连写口都进不去：403，同样不可能回改
    obs = srv.login("observer", "teapile")
    status, body = srv.revert_draft(dbh.blend01_id, obs)
    assert status == 403, (status, body)
    assert dbh.get_blend(dbh.blend01_id)["status"] == "已封存"


# ── 边界：未封存的草稿 BL-景迈03 不在本闸拦截范围（只拦封后回改） ───────
def test_甲5_只拦封后_草稿样不受影响(dbh):
    # 草稿行调用回改：幂等成功且不新增行（联读席只拦封后回改草稿）
    before = dbh.total_blend_rows()
    item = blend_svc.revert_to_draft(dbh.blend03_id, "联读员乙")
    assert item["status"] == "草稿拼配"
    assert dbh.total_blend_rows() == before
    # 可回改集合包含草稿 BL-景迈03，且排除已封存 BL-勐海01
    board = blend_svc.revertable_list()
    keys = board["keys"]
    assert "BL-景迈03" in keys
    assert "BL-勐海01" not in keys
