# -*- coding: utf-8 -*-
"""渥堆工序 readiness：把联读快照翻成中文可点结论，供页面与写口预检共用。"""
from __future__ import annotations
from typing import Any
from services.policy import (
    MIN_TURN_GAP_HOURS,
    can_draw_moisture,
    can_dry_store,
    can_judge_endpoint,
    can_open_turn,
    can_seal_blend,
)


def _st(row: dict[str, Any] | None, key: str = "status") -> str | None:
    if not row:
        return None
    return str(row.get(key) or "") or None


def readiness_from_snapshot(snap: dict[str, Any]) -> dict[str, Any]:
    pile = snap.get("pile") or {}
    intake = snap.get("intake") or {}
    turn = snap.get("turn") or {}
    climate = snap.get("climate") or {}
    moisture = snap.get("moisture") or {}
    judge = snap.get("judge") or {}
    store = snap.get("store") or {}
    blend = snap.get("blend") or {}

    checks: list[dict[str, Any]] = []
    intake_ok = _st(intake) == "已验收"
    checks.append({
        "code": "leaf_accepted",
        "title": "鲜叶已验收",
        "ok": intake_ok,
        "detail": "已验收" if intake_ok else "待验收鲜叶不得立正式渥堆批、不得开温湿巡检",
    })

    pile_st = _st(pile) or ""
    turn_ok, turn_msg = can_open_turn(pile_st) if pile_st else (False, "无渥堆批")
    checks.append({"code": "open_turn", "title": "可否开翻堆", "ok": turn_ok, "detail": turn_msg})

    moist_ok, moist_msg = can_draw_moisture(_st(climate))
    checks.append({"code": "draw_moisture", "title": "可否抽水分", "ok": moist_ok, "detail": moist_msg})

    judge_ok, judge_msg = can_judge_endpoint(_st(moisture), _st(turn), _st(climate))
    checks.append({"code": "judge_endpoint", "title": "可否判终点", "ok": judge_ok, "detail": judge_msg})

    dry_ok, dry_msg = can_dry_store(_st(judge), _st(judge, "rank"))
    checks.append({"code": "dry_store", "title": "可否出堆干仓", "ok": dry_ok, "detail": dry_msg})

    seal_ok, seal_msg = can_seal_blend(_st(store), _st(judge), _st(blend))
    checks.append({"code": "seal_blend", "title": "可否封存拼配", "ok": seal_ok, "detail": seal_msg})

    gap = float(turn.get("gap_hours") or 0) if turn else 0.0
    gap_ok = (not turn) or gap >= MIN_TURN_GAP_HOURS or _st(turn) != "已翻"
    checks.append({
        "code": "turn_gap",
        "title": "翻堆间隔",
        "ok": gap_ok if turn else True,
        "detail": f"最近间隔 {gap}h，下限 {MIN_TURN_GAP_HOURS}h" if turn else "尚无翻堆记录",
    })

    blocked = [c for c in checks if not c["ok"]]
    return {
        "pile_no": snap.get("pile_no"),
        "ready_count": sum(1 for c in checks if c["ok"]),
        "blocked_count": len(blocked),
        "checks": checks,
        "blocked": blocked,
        "summary_zh": ("主链可继续" if not blocked else "；".join(c["detail"] for c in blocked[:4])),
    }
