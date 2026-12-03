# -*- coding: utf-8 -*-
"""tests/test_tp_f10_bk_c.py · 争用失败测（两名联读员同刻回草稿）。

故障形态：没有联读锁时，两个联读席对同一条已封存 BL-勐海01 同时发起
『回改草稿』，两个请求都成功，叠出双行草稿 / 计数抬升、列表与封存旗错位。

本文件先红后绿：
  丙1 服务层双线程同刻调用 blend_svc.revert_to_draft：两次都必须被
       pile_gate 联读锁拒绝（SealedRevertDenied），不得有一次成功；
  丙2 HTTP 双会话（两个登录令牌）屏障齐发 POST /revert-draft：两个响应
       都必须是 409 / SEALED_REVERT_DENIED；
  丙3 争用后账实：BL-勐海01 仍只有 1 行且已封存、无草稿行、
       账册 deny_count=2、干仓旁灯仍红、可回改集合不含该键。
"""
from __future__ import annotations

import threading

import pytest

import _f10kit as kit
from services import blend_svc, pile_gate, store_svc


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


def _run_concurrent_service(dbh, n: int = 2):
    """n 个线程在屏障处齐发，返回每个线程的 (ok, error_type_name, message)。"""
    barrier = threading.Barrier(n)
    results: list[dict] = [{} for _ in range(n)]

    def worker(idx: int, actor: str):
        barrier.wait()
        try:
            item = blend_svc.revert_to_draft(dbh.blend01_id, actor)
            results[idx] = {"ok": True, "status": item.get("status")}
        except BaseException as e:  # 争用下任何异常都要记录，不能让线程吞掉
            results[idx] = {"ok": False, "err": type(e).__name__, "msg": str(e)}

    threads = [threading.Thread(target=worker, args=(i, f"联读员{'甲乙'[i]}"), name=f"f10-race-{i}")
               for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert all(not t.is_alive() for t in threads), "争用线程超时未结束"
    return results


def test_丙1_服务层双线程同刻回改双双被拒(dbh):
    before_total = dbh.total_blend_rows()
    results = _run_concurrent_service(dbh, 2)

    assert len(results) == 2
    for i, r in enumerate(results):
        assert r["ok"] is False, f"联读员{i} 竟回改成功：{r}"
        assert r["err"] == "SealedRevertDenied", f"联读员{i} 异常类型不对：{r}"
        assert "已封存" in r["msg"]

    # 没有任何一行落库 / 改态
    assert dbh.total_blend_rows() == before_total == 2
    assert dbh.count_blend_rows(kit.CHAIN["blend_no"]) == 1
    assert dbh.count_blend_rows(kit.CHAIN["blend_no"], "草稿拼配") == 0
    assert dbh.get_blend(dbh.blend01_id)["status"] == "已封存"

    ledger = dbh.ledger()
    assert ledger is not None
    assert ledger["deny_count"] == 2, ledger


def test_丙2_HTTP双会话屏障齐发均409(dbh, srv):
    token_a = srv.login("dispatcher")  # 联读席 A 会话
    token_b = srv.login("dispatcher")  # 联读席 B 会话（另一枚令牌）
    assert token_a != token_b

    barrier = threading.Barrier(2)
    outcomes: list[dict] = [{} for _ in range(2)]

    def hit(idx: int, token: str):
        barrier.wait()
        status, body = srv.revert_draft(dbh.blend01_id, token)
        outcomes[idx] = {"status": status, "body": body}

    ta = threading.Thread(target=hit, args=(0, token_a), name="race-session-a")
    tb = threading.Thread(target=hit, args=(1, token_b), name="race-session-b")
    ta.start(); tb.start()
    ta.join(timeout=30); tb.join(timeout=30)
    assert not ta.is_alive() and not tb.is_alive()

    for i, out in enumerate(outcomes):
        assert out["status"] == 409, f"会话{i} 响应 {out}"
        assert out["body"].get("code") == "SEALED_REVERT_DENIED", out["body"]
        assert out["body"].get("deny", {}).get("hang") == "seal_state_bar"


def test_丙3_争用后跨表账实仍一致(dbh, srv):
    token_a = srv.login("dispatcher")
    token_b = srv.login("dispatcher")
    barrier = threading.Barrier(2)
    errors: list[str] = []

    def hit(token: str):
        barrier.wait()
        st, body = srv.revert_draft(dbh.blend01_id, token)
        if st != 409 or body.get("code") != "SEALED_REVERT_DENIED":
            errors.append(f"unexpected {st} {body}")

    threads = [threading.Thread(target=hit, args=(t,)) for t in (token_a, token_b)]
    for t in threads: t.start()
    for t in threads: t.join(timeout=30)
    assert not errors, errors

    # 拼配表：同号仅一行且已封存（无叠出双行草稿）
    st, body = srv.get("/api/blends", token_a)
    assert st == 200
    key_rows = [r for r in body["items"] if r["blend_no"] == "BL-勐海01"]
    assert len(key_rows) == 1, key_rows
    assert key_rows[0]["status"] == "已封存"

    # 账册：两枚会话各留一次拒痕
    st, ledger_body = srv.get("/api/gate/ledger", token_a)
    assert st == 200
    row = next(x for x in ledger_body["items"] if x["blend_no"] == "BL-勐海01")
    assert row["deny_count"] == 2, row

    # 干仓旁灯仍红、可回改集合不含该键、联读对账无新增异常
    lamp = next(i for i in store_svc.dry_side_lamp()["items"] if i["pile_no"] == "PILE-勐海01")
    assert lamp["lamp"] == "red" and lamp["revertable"] is False
    assert "BL-勐海01" not in blend_svc.revertable_list()["keys"]
    recon = pile_gate.reconcile_lamps()
    assert not [a for a in recon["anomalies"] if "BL-勐海01" in (a.get("ref") or "")]
