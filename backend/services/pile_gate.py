# -*- coding: utf-8 -*-
"""渥堆联读闸：跨表只读拼装 + 封后回改联读锁（teapile-f10 形态一定档）。

工程形态（题目二选一，本仓定档形态一）：
  已封存键写入『渥堆切流账册』unseal_ledger（blend_no 唯一键 + 锁状态 +
  拒回计数/拒因），回改写口必须经 verdict_for_row / guard_row 裁决；
  『回改栏』改读 revertable_set()——可回改集合只含草稿且账册未锁的键，
  已封存一律在外。拼配读引用由 blend_svc.read_board() 拆开已封存/草稿。
  账册同时是争用锁：revert_to_draft 在 BEGIN IMMEDIATE 事务内同连接裁决+
  记拒，双会话同刻回改只会双双被拒，绝不叠出双行草稿。

形态二（偷回草稿影子 → 茶窖独立账册双写两轨）未采用，但 reconcile_lamps()
会把『账册仍锁、表里出现草稿影子/同号多行』识别为账实异常并亮红。
"""
from __future__ import annotations

from typing import Any

from db import connect, now_iso
from services.ferment_rules import readiness_from_snapshot

SEALED_STATUS = "已封存"
DRAFT_STATUS = "草稿拼配"
LOCK_STATE = "已封存锁定"
DENY_CODE = "SEALED_REVERT_DENIED"
BAR_HANG = "seal_state_bar"


class SealedRevertDenied(ValueError):
    """已封存拼配尝试回改草稿：联读锁拒绝。载荷直接挂封存态条。"""

    code = DENY_CODE

    def __init__(self, reason: str, *, blend_no: str | None = None,
                 item_id: int | None = None, status: str = SEALED_STATUS,
                 deny: dict[str, Any] | None = None):
        super().__init__(reason)
        self.reason = reason
        self.blend_no = blend_no
        self.item_id = item_id
        self.status = status
        self._deny = deny

    def deny_payload(self) -> dict[str, Any]:
        if self._deny:
            return self._deny
        return {
            "code": self.code,
            "reason": self.reason,
            "hang": BAR_HANG,
            "blend_no": self.blend_no,
            "item_id": self.item_id,
            "status": self.status,
        }


def _row(conn, sql: str, args: tuple = ()) -> Any:
    return conn.execute(sql, args).fetchone()


def seal_lock_key(blend_no: str) -> str:
    """已封存键在渥堆切流账册里的锁键名。"""
    return f"SEALED-KEY::{blend_no}"


# ── 渥堆切流账册（联读锁） ──────────────────────────────────────────────
def register_seal(blend: dict[str, Any] | Any, actor: str = "system",
                  conn=None) -> dict[str, Any]:
    """拼配封存确认时把已封存键写入账册（幂等；不覆盖拒回计数）。"""
    b = dict(blend)
    ts = now_iso()
    own = conn is None
    if own:
        conn = connect()
    try:
        conn.execute(
            """INSERT INTO unseal_ledger(blend_no, blend_id, pile_no, judge_no, lock_key,
                   seal_state, sealed_at, actor, note, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(blend_no) DO UPDATE SET
                   blend_id=excluded.blend_id,
                   pile_no=excluded.pile_no,
                   judge_no=excluded.judge_no,
                   lock_key=excluded.lock_key,
                   seal_state=?,
                   updated_at=excluded.updated_at""",
            (b.get("blend_no"), b.get("id"), b.get("pile_no"), b.get("judge_no"),
             seal_lock_key(str(b.get("blend_no"))), LOCK_STATE, ts, actor,
             "拼配封存确认，封存键写入渥堆切流账册", ts, ts, LOCK_STATE),
        )
        if own:
            conn.commit()
        row = conn.execute(
            "SELECT * FROM unseal_ledger WHERE blend_no=?", (b.get("blend_no"),)
        ).fetchone()
        return dict(row) if row else {}
    finally:
        if own:
            conn.close()


def backfill_seal_ledger(actor: str = "system") -> int:
    """启动/夹具时把 blend_seal 里所有『已封存』补登账册，返回补登条数。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM blend_seal WHERE status=?", (SEALED_STATUS,)
        ).fetchall()
        sealed = [dict(r) for r in rows]
    for b in sealed:
        register_seal(b, actor)
    return len(sealed)


def get_lock(blend_no: str, conn=None) -> dict[str, Any] | None:
    own = conn is None
    if own:
        conn = connect()
    try:
        row = conn.execute("SELECT * FROM unseal_ledger WHERE blend_no=?", (blend_no,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def locked_keys() -> set[str]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT blend_no FROM unseal_ledger WHERE seal_state=?", (LOCK_STATE,)
        ).fetchall()
    return {r["blend_no"] for r in rows}


def verdict_for_row(blend_row: dict[str, Any] | Any | None, conn=None) -> dict[str, Any]:
    """联读锁唯一裁决：某条拼配行能否回改草稿。

    已封存（表态）或账册仍挂锁定键（含偷回草稿影子）一律拒绝。
    """
    if blend_row is None:
        return {"allowed": False, "code": "BLEND_NOT_FOUND",
                "reason": "拼配记录不存在", "blend_no": None, "item_id": None,
                "status": None, "locked": False, "lock": None, "hang": None}
    b = dict(blend_row)
    blend_no = b.get("blend_no")
    status = str(b.get("status") or "")
    lock = get_lock(str(blend_no), conn=conn) if blend_no else None
    locked_by_ledger = bool(lock and lock.get("seal_state") == LOCK_STATE)

    if status == SEALED_STATUS or locked_by_ledger:
        reason = (
            f"拼配 {blend_no} 已封存：封存键 {seal_lock_key(str(blend_no))} "
            "已写入渥堆切流账册（联读锁），封后禁止回改草稿拼配；本窗回草稿一律失败。"
        )
        return {
            "allowed": False, "code": DENY_CODE, "reason": reason,
            "blend_no": blend_no, "item_id": b.get("id"),
            "status": status or SEALED_STATUS, "locked": True, "lock": lock,
            "hang": BAR_HANG,
        }
    return {
        "allowed": True, "code": "REVERT_OK",
        "reason": f"拼配 {blend_no} 为草稿拼配，属于可回改集合",
        "blend_no": blend_no, "item_id": b.get("id"), "status": status,
        "locked": False, "lock": lock, "hang": None,
    }


def guard_row(blend_row: dict[str, Any] | Any, actor: str = "联读席") -> dict[str, Any]:
    """写口预检：不通过即抛 SealedRevertDenied（拒因带封存态条挂载契约）。"""
    verdict = verdict_for_row(blend_row)
    if not verdict["allowed"] and verdict["code"] == DENY_CODE:
        raise SealedRevertDenied(
            verdict["reason"], blend_no=verdict["blend_no"],
            item_id=verdict["item_id"], status=verdict["status"], deny=verdict,
        )
    return verdict


def record_denial(conn, blend_row: dict[str, Any] | Any, actor: str, reason: str) -> dict[str, Any]:
    """在调用方事务内把拒回刷入账册（计数 + 最近拒因/人/时间），返回账册行。"""
    b = dict(blend_row)
    ts = now_iso()
    conn.execute(
        """INSERT INTO unseal_ledger(blend_no, blend_id, pile_no, judge_no, lock_key,
               seal_state, deny_count, last_deny_reason, last_deny_actor, last_denied_at,
               sealed_at, actor, note, created_at, updated_at)
           VALUES (?,?,?,?,?,?,1,?,?,?,?,?,?,?,?)
           ON CONFLICT(blend_no) DO UPDATE SET
               blend_id=COALESCE(excluded.blend_id, unseal_ledger.blend_id),
               pile_no=COALESCE(excluded.pile_no, unseal_ledger.pile_no),
               judge_no=COALESCE(excluded.judge_no, unseal_ledger.judge_no),
               lock_key=excluded.lock_key,
               seal_state=?,
               deny_count=unseal_ledger.deny_count + 1,
               last_deny_reason=excluded.last_deny_reason,
               last_deny_actor=excluded.last_deny_actor,
               last_denied_at=excluded.last_denied_at,
               updated_at=excluded.updated_at""",
        (b.get("blend_no"), b.get("id"), b.get("pile_no"), b.get("judge_no"),
         seal_lock_key(str(b.get("blend_no"))), LOCK_STATE, reason, actor, ts, ts, actor,
         "封后回改被联读锁拒绝", ts, ts, LOCK_STATE),
    )
    row = conn.execute(
        "SELECT * FROM unseal_ledger WHERE blend_no=?", (b.get("blend_no"),)
    ).fetchone()
    return dict(row) if row else {}


def revertable_set() -> dict[str, Any]:
    """回改栏数据源：可回改集合 = 草稿拼配 且 账册未锁（已封存一律在外）。"""
    with connect() as conn:
        rows = conn.execute("SELECT * FROM blend_seal ORDER BY id DESC").fetchall()
        locked = {
            r["blend_no"]
            for r in conn.execute(
                "SELECT blend_no FROM unseal_ledger WHERE seal_state=?", (LOCK_STATE,)
            ).fetchall()
        }
    items = [
        dict(r) for r in rows
        if str(r["status"]) == DRAFT_STATUS and r["blend_no"] not in locked
    ]
    return {
        "keys": [r["blend_no"] for r in items],
        "items": items,
        "excluded_locked_keys": sorted(locked),
        "rule": "仅草稿拼配且账册无已封存锁键可回改；已封存键一律排除",
    }


def ledger_board() -> dict[str, Any]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM unseal_ledger ORDER BY id").fetchall()
    items = [dict(r) for r in rows]
    return {
        "title": "渥堆切流账册 · 封后回改联读锁",
        "count": len(items),
        "locked_keys": [r["blend_no"] for r in items if r.get("seal_state") == LOCK_STATE],
        "items": items,
    }


def reconcile_lamps() -> dict[str, Any]:
    """联读对账灯（权威口径）：逐拼配行给灯色，并抓同号多行/偷回草稿影子。"""
    with connect() as conn:
        blends = [dict(r) for r in conn.execute("SELECT * FROM blend_seal ORDER BY id").fetchall()]
        locks = {
            r["blend_no"]: dict(r)
            for r in conn.execute("SELECT * FROM unseal_ledger").fetchall()
        }

    items: list[dict[str, Any]] = []
    by_key: dict[str, list[dict[str, Any]]] = {}
    for b in blends:
        by_key.setdefault(str(b["blend_no"]), []).append(b)
        verdict = verdict_for_row(b)
        lock = locks.get(str(b["blend_no"]))
        if verdict["locked"]:
            lamp, lamp_zh = "red", "已封存 · 禁回草稿"
        elif str(b["status"]) == DRAFT_STATUS:
            lamp, lamp_zh = "green", "草稿 · 可回改"
        elif str(b["status"]) == "作废":
            lamp, lamp_zh = "amber", "已作废"
        else:
            lamp, lamp_zh = "amber", str(b["status"] or "状态未定")
        items.append({
            "blend_id": b["id"],
            "blend_no": b["blend_no"],
            "pile_no": b.get("pile_no"),
            "blend_status": b["status"],
            "lamp": lamp,
            "lamp_zh": lamp_zh,
            "revertable": lamp == "green",
            "reason": verdict["reason"],
            "deny_count": int((lock or {}).get("deny_count") or 0),
            "last_deny_reason": (lock or {}).get("last_deny_reason"),
        })

    anomalies: list[dict[str, str]] = []
    for key, rows in by_key.items():
        statuses = {str(r["status"]) for r in rows}
        lock = locks.get(key)
        if len(rows) > 1:
            anomalies.append({
                "kind": "同号多行", "ref": key,
                "text": f"拼配号 {key} 存在 {len(rows)} 行（{'/'.join(sorted(statuses))}），"
                        "疑两名联读员同刻回改叠出双行草稿，须对账并轨",
            })
        if lock and lock.get("seal_state") == LOCK_STATE and DRAFT_STATUS in statuses:
            if SEALED_STATUS not in statuses:
                anomalies.append({
                    "kind": "封后偷回草稿影子", "ref": key,
                    "text": f"渥堆切流账册仍挂 {key} 已封存键，拼配表却只剩草稿影子行，"
                            "封后回改无效且跨表账实不符",
                })
            else:
                anomalies.append({
                    "kind": "封后影子并生", "ref": key,
                    "text": f"{key} 已封存原行与偷回草稿影子行并存，对账灯必须保持红、"
                            "可回改集合不得收录该键",
                })

    counts = {"red": 0, "green": 0, "amber": 0}
    for i in items:
        counts[i["lamp"]] = counts.get(i["lamp"], 0) + 1
    locked_keys = sorted(
        {k for k, l in locks.items() if l.get("seal_state") == LOCK_STATE}
        | {i["blend_no"] for i in items if i["lamp"] == "red"}
    )
    return {
        "title": "渥堆联读 · 回改对账灯",
        "count": len(items),
        "items": items,
        "anomalies": anomalies,
        "locked_keys": locked_keys,
        "summary": counts,
    }


# ── 跨表只读拼装（原有能力） ────────────────────────────────────────────
def snapshot(pile_no: str) -> dict[str, Any]:
    with connect() as conn:
        pile = _row(conn, "SELECT * FROM pile_batch WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        intake = None
        if pile:
            intake = _row(
                conn,
                "SELECT * FROM leaf_intake WHERE intake_no=? ORDER BY id DESC LIMIT 1",
                (pile["intake_no"],),
            )
        turn = _row(conn, "SELECT * FROM turn_log WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        climate = _row(conn, "SELECT * FROM climate_patrol WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        moisture = _row(conn, "SELECT * FROM moisture_test WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        judge = _row(conn, "SELECT * FROM ferment_judge WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        store = _row(conn, "SELECT * FROM dry_store WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        blend = _row(conn, "SELECT * FROM blend_seal WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        turn_count = conn.execute(
            "SELECT COUNT(*) AS c FROM turn_log WHERE pile_no=? AND status='已翻'", (pile_no,)
        ).fetchone()["c"]
    snap = {
        "pile_no": pile_no,
        "intake": dict(intake) if intake else None,
        "pile": dict(pile) if pile else None,
        "turn": dict(turn) if turn else None,
        "climate": dict(climate) if climate else None,
        "moisture": dict(moisture) if moisture else None,
        "judge": dict(judge) if judge else None,
        "store": dict(store) if store else None,
        "blend": dict(blend) if blend else None,
        "turn_count": int(turn_count or 0),
    }
    snap["readiness"] = readiness_from_snapshot(snap)
    return snap


def triage() -> dict[str, Any]:
    """只读阻断提示队列（页面可见中文）。"""
    hints: list[dict[str, str]] = []
    with connect() as conn:
        for row in conn.execute("SELECT * FROM leaf_intake WHERE status='待验收'").fetchall():
            hints.append({"kind": "鲜叶待验收", "ref": row["intake_no"], "text": "待验收鲜叶不得立正式渥堆批、不得开温湿巡检"})
        for row in conn.execute("SELECT * FROM pile_batch WHERE status='试堆'").fetchall():
            hints.append({"kind": "试堆", "ref": row["pile_no"], "text": "试堆禁开翻堆"})
        for row in conn.execute("SELECT * FROM pile_batch WHERE status='正式渥堆'").fetchall():
            hints.append({"kind": "正式渥堆", "ref": row["pile_no"], "text": "正式渥堆档禁回改试堆；进行中禁改目标含水工艺档"})
        for row in conn.execute("SELECT * FROM pile_batch WHERE status='已出堆'").fetchall():
            hints.append({"kind": "已出堆", "ref": row["pile_no"], "text": "已出堆禁回退渥堆中"})
        for row in conn.execute("SELECT * FROM climate_patrol WHERE status='未巡'").fetchall():
            hints.append({"kind": "温湿未巡", "ref": row["pile_no"], "text": "温湿未巡不得抽水分"})
        for row in conn.execute("SELECT * FROM moisture_test WHERE status='未测'").fetchall():
            hints.append({"kind": "水分未测", "ref": row["pile_no"], "text": "水分未测不得判发酵终点"})
        for row in conn.execute("SELECT * FROM ferment_judge WHERE status='退堆'").fetchall():
            hints.append({"kind": "退堆", "ref": row["pile_no"], "text": "退堆判定不得封存拼配样"})
        for row in conn.execute("SELECT * FROM ferment_judge WHERE status!='已达终点' OR status IS NULL").fetchall():
            if row["status"] == "退堆":
                continue
            hints.append({"kind": "终点未达", "ref": row["pile_no"], "text": "发酵未达终点禁出堆干仓"})
        for row in conn.execute("SELECT * FROM dry_store WHERE status!='已干仓'").fetchall():
            hints.append({"kind": "未干仓", "ref": row["pile_no"], "text": "未干仓禁立拼配样"})
        for row in conn.execute("SELECT * FROM blend_seal WHERE status='草稿拼配'").fetchall():
            hints.append({"kind": "草稿拼配", "ref": row["blend_no"], "text": "草稿拼配不得冒充已封存"})
        for row in conn.execute("SELECT * FROM blend_seal WHERE status='已封存'").fetchall():
            hints.append({"kind": "已封存", "ref": row["blend_no"],
                          "text": "已封存键已入渥堆切流账册（联读锁），禁回改草稿拼配"})
    return {"count": len(hints), "items": hints[:80]}


def board() -> dict[str, Any]:
    """仓内主链看板：按渥堆批汇总 readiness。"""
    with connect() as conn:
        piles = conn.execute("SELECT pile_no, status FROM pile_batch ORDER BY id").fetchall()
    cards = []
    for p in piles:
        snap = snapshot(p["pile_no"])
        cards.append({
            "pile_no": p["pile_no"],
            "status": p["status"],
            "blocked_count": snap["readiness"]["blocked_count"],
            "summary_zh": snap["readiness"]["summary_zh"],
        })
    return {"count": len(cards), "items": cards}
