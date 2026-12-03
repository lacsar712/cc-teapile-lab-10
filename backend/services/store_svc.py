# -*- coding: utf-8 -*-
"""渥堆发酵仓 · 出堆干仓（茶叶主链，非窑火/冷链/色牢度同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM dry_store ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM dry_store WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '待干仓')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("store_no") in (None, ""):
        raise ValueError("store_no不能为空")
    if data.get("pile_no") in (None, ""):
        raise ValueError("pile_no不能为空")
    if data.get("days") in (None, ""):
        raise ValueError("days不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["days"] = float(data["days"])

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['store_no', 'pile_no', 'days', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['store_no', 'pile_no', 'days', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO dry_store (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("dry_store", item_id, "create", "出堆干仓写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("dry_store", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE dry_store SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("dry_store", item_id, "status", transition_note("dry_store", str(old.get("status")), status), actor)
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
    return {"title": "出堆干仓", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "store_svc.py",
        "title": "出堆干仓",
        "table": "dry_store",
        "summary": summarize(),
        "note": "出堆干仓写口只服务本工序；下游可读须走 pile_gate 联读。",
    }


def dry_side_lamp() -> dict[str, Any]:
    """出堆干仓页『回改对账灯』（干仓旁灯）。

    跨 dry_store / blend_seal / unseal_ledger 三表账实对照，灯色口径与
    pile_gate 联读锁、blend_svc 回改写口三处一致（假绿不得只改一处）：
      red   = 拼配已封存或账册挂锁定键（含偷回草稿影子/同号多行）→ 禁回草稿；
      green = 拼配为草稿且账册无锁 → 在可回改集合内；
      amber = 无拼配 / 作废 / 干仓未齐套 / 状态未定。
    """
    from services import pile_gate

    with connect() as conn:
        stores = [dict(r) for r in conn.execute("SELECT * FROM dry_store ORDER BY id").fetchall()]
        blends = [dict(r) for r in conn.execute("SELECT * FROM blend_seal ORDER BY id").fetchall()]
        locks = {
            r["blend_no"]: dict(r)
            for r in conn.execute("SELECT * FROM unseal_ledger").fetchall()
        }

    blends_by_pile: dict[str, list[dict[str, Any]]] = {}
    blends_by_no: dict[str, list[dict[str, Any]]] = {}
    for b in blends:
        blends_by_pile.setdefault(str(b.get("pile_no") or ""), []).append(b)
        blends_by_no.setdefault(str(b.get("blend_no") or ""), []).append(b)

    items: list[dict[str, Any]] = []
    anomalies: list[dict[str, str]] = []
    for s in stores:
        pile_no = str(s.get("pile_no") or "")
        chain_blends = blends_by_pile.get(pile_no, [])
        b = chain_blends[-1] if chain_blends else None
        blend_no = str(b["blend_no"]) if b else None
        lock = locks.get(blend_no) if blend_no else None
        lock_state = (lock or {}).get("seal_state")
        locked = bool(lock_state == pile_gate.LOCK_STATE)
        sealed_here = bool(b and str(b.get("status")) == pile_gate.SEALED_STATUS)

        key_rows = blends_by_no.get(blend_no, []) if blend_no else []
        key_statuses = {str(r.get("status")) for r in key_rows}

        if sealed_here or locked:
            lamp, lamp_zh = "red", "已封存 · 禁回草稿"
            reason = (lock or {}).get("last_deny_reason") or (
                f"拼配 {blend_no} 已封存：封存键已写入渥堆切流账册（联读锁），"
                "干仓旁灯不得涂成可回草稿绿；回改一律拒绝"
            )
            revertable = False
        elif b and str(b.get("status")) == pile_gate.DRAFT_STATUS:
            lamp, lamp_zh = "green", "草稿 · 可回改"
            reason = f"拼配 {blend_no} 为草稿拼配且账册无封存锁键，属于可回改集合"
            revertable = True
        elif b and str(b.get("status")) == "作废":
            lamp, lamp_zh = "amber", "拼配已作废"
            reason = f"拼配 {blend_no} 已作废，不属封后回改草稿范围"
            revertable = False
        else:
            lamp, lamp_zh = "amber", (
                "干仓已立 · 拼配未立" if str(s.get("status")) == "已干仓" else "干仓未齐套 · 拼配未定"
            )
            reason = "该干仓批尚无拼配封存行，回改对账灯暂置黄"
            revertable = False

        items.append({
            "store_id": s["id"],
            "store_no": s["store_no"],
            "pile_no": pile_no,
            "store_status": s["status"],
            "blend_id": b["id"] if b else None,
            "blend_no": blend_no,
            "blend_status": b.get("status") if b else None,
            "lock_state": lock_state,
            "deny_count": int((lock or {}).get("deny_count") or 0),
            "last_deny_reason": (lock or {}).get("last_deny_reason"),
            "lamp": lamp,
            "lamp_zh": lamp_zh,
            "revertable": revertable,
            "reason": reason,
        })

        if blend_no and len(key_rows) > 1:
            anomalies.append({
                "kind": "同号多行", "ref": blend_no,
                "text": f"干仓旁灯对账：拼配号 {blend_no} 存在 {len(key_rows)} 行"
                        f"（{'/'.join(sorted(key_statuses))}），疑两名联读员同刻回改叠出双行草稿，"
                        "列表与封存旗对不上",
            })
        if blend_no and locked and pile_gate.DRAFT_STATUS in key_statuses \
                and pile_gate.SEALED_STATUS not in key_statuses:
            anomalies.append({
                "kind": "封后偷回草稿影子", "ref": blend_no,
                "text": f"干仓旁灯对账：{blend_no} 渥堆切流账册仍挂已封存键，拼配表只剩草稿影子行，"
                        "跨表账实不符",
            })
        elif blend_no and locked and len(key_rows) > 1 and pile_gate.DRAFT_STATUS in key_statuses:
            anomalies.append({
                "kind": "封后影子并生", "ref": blend_no,
                "text": f"干仓旁灯对账：{blend_no} 已封存原行与偷回草稿影子行并存，旁灯必须保持红",
            })

    counts = {"red": 0, "green": 0, "amber": 0}
    for i in items:
        counts[i["lamp"]] = counts.get(i["lamp"], 0) + 1
    return {
        "title": "出堆干仓 · 回改对账旁灯",
        "service": "store_svc.py",
        "table": "dry_store",
        "count": len(items),
        "summary": counts,
        "items": items,
        "anomalies": anomalies,
        "rule": "已封存/账册锁定亮红禁回；仅草稿且无锁亮绿可回改；其余亮黄",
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
    """茶仓值班核对 1：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_02() -> str:
    """茶仓值班核对 2：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_03() -> str:
    """茶仓值班核对 3：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_04() -> str:
    """茶仓值班核对 4：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_05() -> str:
    """茶仓值班核对 5：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_06() -> str:
    """茶仓值班核对 6：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_07() -> str:
    """茶仓值班核对 7：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_08() -> str:
    """茶仓值班核对 8：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_09() -> str:
    """茶仓值班核对 9：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_10() -> str:
    """茶仓值班核对 10：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_11() -> str:
    """茶仓值班核对 11：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_12() -> str:
    """茶仓值班核对 12：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_13() -> str:
    """茶仓值班核对 13：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_14() -> str:
    """茶仓值班核对 14：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_15() -> str:
    """茶仓值班核对 15：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def tea_check_16() -> str:
    """茶仓值班核对 16：出堆干仓与邻工序对照。"""
    s = summarize()
    return '出堆干仓核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def tea_bundle() -> list[str]:
    return [fn() for fn in [tea_check_01, tea_check_02, tea_check_03, tea_check_04, tea_check_05, tea_check_06, tea_check_07, tea_check_08, tea_check_09, tea_check_10, tea_check_11, tea_check_12, tea_check_13, tea_check_14, tea_check_15, tea_check_16]]
