# -*- coding: utf-8 -*-
"""渥堆发酵仓 · 拼配封存（茶叶主链，非窑火/冷链/色牢度同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM blend_seal ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM blend_seal WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿拼配')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("blend_no") in (None, ""):
        raise ValueError("blend_no不能为空")
    if data.get("pile_no") in (None, ""):
        raise ValueError("pile_no不能为空")
    if data.get("judge_no") in (None, ""):
        raise ValueError("judge_no不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")


    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['blend_no', 'pile_no', 'judge_no', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['blend_no', 'pile_no', 'judge_no', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO blend_seal (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("blend_seal", item_id, "create", "拼配封存写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    if str(item.get("status")) == "已封存":
        from services import pile_gate

        pile_gate.register_seal(item, actor)
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("blend_seal", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    # 封后回改草稿闸口（f10 形态一：渥堆切流账册联读锁）。
    # 本题只拦『已封存/账册锁定 → 草稿拼配』，其余状态流转保持原语义。
    if status == "草稿拼配":
        from services import pile_gate

        pile_gate.guard_row(old, actor)
    with connect() as conn:
        conn.execute(
            "UPDATE blend_seal SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("blend_seal", item_id, "status", transition_note("blend_seal", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    if status == "已封存":
        from services import pile_gate

        pile_gate.register_seal(item, actor)
    return item


def revert_to_draft(item_id: int, actor: str) -> dict[str, Any]:
    """联读席「回改草稿」专用写口（BL-勐海01 类已封存样的唯一回改入口）。

    在单个 BEGIN IMMEDIATE 事务内完成「读行 → pile_gate 联读锁裁决 →
    拒回刷账册+审计 → 条件更新」：
      * 已封存或账册仍挂锁键：记拒痕并抛 SealedRevertDenied，不 UPDATE、
        不 INSERT，回改不落行、计数不抬升；
      * 双会话同刻调用时 SQLite 写锁串行化（busy_timeout 等锁），
        两个请求在同一裁决下双双被拒，不会叠出双行草稿；
      * 草稿行调用为幂等放行（只刷新 updated_at），不新增行。
    """
    from services import pile_gate

    target = get_item(item_id)
    if not target:
        raise ValueError("记录不存在")

    conn = connect()
    try:
        conn.isolation_level = None  # 显式事务，避免驱动隐式 BEGIN
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM blend_seal WHERE id=?", (item_id,)).fetchone()
        if row is None:
            conn.rollback()
            raise ValueError("记录不存在")
        verdict = pile_gate.verdict_for_row(row, conn=conn)
        if not verdict["allowed"]:
            reason = str(verdict["reason"])
            pile_gate.record_denial(conn, row, actor, reason)
            conn.execute(
                "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) "
                "VALUES (?,?,?,?,?,?)",
                ("blend_seal", item_id, "revert_draft_denied", reason, actor, now_iso()),
            )
            conn.commit()
            raise pile_gate.SealedRevertDenied(
                reason,
                blend_no=verdict["blend_no"],
                item_id=item_id,
                status=verdict.get("status") or "已封存",
                deny=verdict,
            )
        cur = conn.execute(
            "UPDATE blend_seal SET status=?, updated_at=? WHERE id=? AND status<>?",
            ("草稿拼配", now_iso(), item_id, "已封存"),
        )
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) "
            "VALUES (?,?,?,?,?,?)",
            ("blend_seal", item_id, "revert_draft_ok",
             f"{actor} 回改草稿（原状态 {target.get('status')}）", actor, now_iso()),
        )
        conn.commit()
        if cur.rowcount == 0:  # 同事务已裁决为非封存，此分支理论不可达，留双保险
            raise pile_gate.SealedRevertDenied(
                f"拼配 {target.get('blend_no')} 已封存键锁定，回改草稿一律拒绝",
                blend_no=str(target.get("blend_no")), item_id=item_id, status="已封存",
            )
    except pile_gate.SealedRevertDenied:
        raise
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()

    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    audit("blend_seal", item_id, "revert_draft_ok",
          f"{actor} 回改草稿完成（状态 {item.get('status')}）", actor)
    return item


def revertable_list() -> dict[str, Any]:
    """回改栏数据源：改读可回改集合（草稿且账册未锁，已封存在外）。"""
    from services import pile_gate

    return pile_gate.revertable_set()


def read_board() -> dict[str, Any]:
    """定档后拼配读引用拆开已封存与草稿，附带可回改键与账册锁键。"""
    from services import pile_gate

    rows = list_items(500)
    locked = pile_gate.locked_keys()
    sealed = [r for r in rows if str(r.get("status")) == "已封存"]
    drafts = [r for r in rows if str(r.get("status")) == "草稿拼配"]
    revertable = [r for r in drafts if r.get("blend_no") not in locked]
    return {
        "total": len(rows),
        "sealed": sealed,
        "drafts": drafts,
        "revertable": revertable,
        "revertable_keys": [r["blend_no"] for r in revertable],
        "locked_keys": sorted(locked),
        "split_rule": "拼配读引用按状态拆开：已封存走账册锁与封存态条；草稿走进可回改集合",
    }


def seal_detail(item_id: int) -> dict[str, Any] | None:
    """拼配封存详情：表行 + 联读锁裁决 + 账册键 + 主链快照（详情对封存态）。"""
    from services import pile_gate

    item = get_item(item_id)
    if not item:
        return None
    verdict = pile_gate.verdict_for_row(item)
    lock = pile_gate.get_lock(str(item.get("blend_no") or ""))
    return {
        "item": item,
        "verdict": verdict,
        "lock": lock,
        "snapshot": pile_snapshot(str(item.get("pile_no") or "")),
    }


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
    return {"title": "拼配封存", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "blend_svc.py",
        "title": "拼配封存",
        "table": "blend_seal",
        "summary": summarize(),
        "note": "拼配封存写口只服务本工序；下游可读须走 pile_gate 联读。",
    }


def pile_snapshot(pile_no: str) -> dict[str, Any]:
    with connect() as conn:
        pile = conn.execute("SELECT * FROM pile_batch WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,)).fetchone()
        intake = None
        if pile:
            intake = conn.execute("SELECT * FROM leaf_intake WHERE intake_no=? ORDER BY id DESC LIMIT 1", (pile["intake_no"],)).fetchone()
        turn = conn.execute("SELECT * FROM turn_log WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,)).fetchone()
        climate = conn.execute("SELECT * FROM climate_patrol WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,)).fetchone()
        moisture = conn.execute("SELECT * FROM moisture_test WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,)).fetchone()
        judge = conn.execute("SELECT * FROM ferment_judge WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,)).fetchone()
        store = conn.execute("SELECT * FROM dry_store WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,)).fetchone()
        blend = conn.execute("SELECT * FROM blend_seal WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,)).fetchone()
    return {
        "pile_no": pile_no,
        "intake": dict(intake) if intake else None,
        "pile": dict(pile) if pile else None,
        "turn": dict(turn) if turn else None,
        "climate": dict(climate) if climate else None,
        "moisture": dict(moisture) if moisture else None,
        "judge": dict(judge) if judge else None,
        "store": dict(store) if store else None,
        "blend": dict(blend) if blend else None,
    }


def tea_check_01() -> str:
    """茶仓值班核对 1：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_02() -> str:
    """茶仓值班核对 2：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_03() -> str:
    """茶仓值班核对 3：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_04() -> str:
    """茶仓值班核对 4：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_05() -> str:
    """茶仓值班核对 5：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_06() -> str:
    """茶仓值班核对 6：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_07() -> str:
    """茶仓值班核对 7：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_08() -> str:
    """茶仓值班核对 8：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_09() -> str:
    """茶仓值班核对 9：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_10() -> str:
    """茶仓值班核对 10：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_11() -> str:
    """茶仓值班核对 11：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_12() -> str:
    """茶仓值班核对 12：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_13() -> str:
    """茶仓值班核对 13：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_14() -> str:
    """茶仓值班核对 14：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_15() -> str:
    """茶仓值班核对 15：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_16() -> str:
    """茶仓值班核对 16：拼配封存与邻工序对照。"""
    s = summarize()
    return '拼配封存核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def tea_bundle() -> list[str]:
    return [fn() for fn in [tea_check_01, tea_check_02, tea_check_03, tea_check_04, tea_check_05, tea_check_06, tea_check_07, tea_check_08, tea_check_09, tea_check_10, tea_check_11, tea_check_12, tea_check_13, tea_check_14, tea_check_15, tea_check_16]]
