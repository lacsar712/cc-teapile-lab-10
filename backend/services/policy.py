# -*- coding: utf-8 -*-
"""渥堆状态策略（茶叶发酵语义，非扣留/贯验/色牢度）。"""
from __future__ import annotations
from typing import Any

ALLOWED_STATUS = {
    "leaf_intake": {"待验收", "已验收"},
    "pile_batch": {"试堆", "正式渥堆", "已出堆"},
    "turn_log": {"待翻", "已翻"},
    "climate_patrol": {"未巡", "已巡"},
    "moisture_test": {"未测", "达标", "未达标"},
    "ferment_judge": {"待判", "已达终点", "退堆"},
    "dry_store": {"待干仓", "已干仓"},
    "blend_seal": {"草稿拼配", "已封存", "作废"},
}
RANKS = {"待定", "达标出堆", "续渥", "退堆"}

PAGE_HINTS = {
    "leaves": "待验收鲜叶不得立正式渥堆批。",
    "piles": "试堆可改；正式渥堆后才允许翻堆。",
    "turns": "翻堆间隔未满不得再翻。",
    "climates": "温湿未巡阻断水分抽检。",
    "moistures": "水分未测阻断发酵终点判定。",
    "judges": "退堆不得封存拼配样。",
    "drystores": "未达终点禁出堆；未干仓禁拼配。",
    "blends": "草稿拼配不得冒充已封存对外。",
}


def validate_status(table: str, status: str) -> None:
    allowed = ALLOWED_STATUS.get(table)
    if not allowed:
        raise ValueError(f"未知表 {table}")
    if status not in allowed:
        raise ValueError(f"状态「{status}」非法，允许：{' / '.join(sorted(allowed))}")


def validate_rank(rank: str) -> None:
    if rank not in RANKS:
        raise ValueError("终点档只能是 待定 / 达标出堆 / 续渥 / 退堆")


def transition_note(table: str, old: str, new: str) -> str:
    return f"{table} 从 {old} 改为 {new}；渥堆联读须重算。"


def seal_gate_text() -> list[str]:
    return [
        "鲜叶须已验收",
        "渥堆须正式渥堆或已出堆",
        "翻堆须有已翻记录",
        "温湿须已巡",
        "水分须达标",
        "终点须已达终点且非退堆",
        "干仓须已干仓",
    ]


MIN_TURN_GAP_HOURS = 48.0
TARGET_MOISTURE_BAND = (12.0, 25.0)
CLIMATE_TEMP_BAND = (35.0, 65.0)
CLIMATE_RH_BAND = (55.0, 95.0)


def assert_moisture_target(value: float) -> None:
    lo, hi = TARGET_MOISTURE_BAND
    if value < lo or value > hi:
        raise ValueError(f"目标含水须在 {lo}～{hi}% 工艺带内")


def assert_climate_reading(temp_c: float, rh_pct: float) -> None:
    t0, t1 = CLIMATE_TEMP_BAND
    r0, r1 = CLIMATE_RH_BAND
    if temp_c < t0 or temp_c > t1:
        raise ValueError(f"堆心温度须在 {t0}～{t1}℃ 可记档")
    if rh_pct < r0 or rh_pct > r1:
        raise ValueError(f"相对湿度须在 {r0}～{r1}% 可记档")


def can_open_turn(pile_status: str) -> tuple[bool, str]:
    if pile_status == "试堆":
        return False, "试堆禁开翻堆"
    if pile_status == "已出堆":
        return False, "已出堆禁回退翻堆"
    if pile_status != "正式渥堆":
        return False, "仅正式渥堆可开翻堆"
    return True, "可开翻堆"


def can_draw_moisture(climate_status: str | None) -> tuple[bool, str]:
    if climate_status != "已巡":
        return False, "温湿未巡不得抽水分"
    return True, "可抽水分"


def can_judge_endpoint(moisture_status: str | None, turn_status: str | None, climate_status: str | None) -> tuple[bool, str]:
    missing = []
    if moisture_status in (None, "未测"):
        missing.append("水分未测")
    if turn_status != "已翻":
        missing.append("翻堆未齐")
    if climate_status != "已巡":
        missing.append("温湿未巡")
    if missing:
        return False, "、".join(missing) + "，不得判发酵终点"
    return True, "三项齐套可判终点"


def can_dry_store(judge_status: str | None, judge_rank: str | None) -> tuple[bool, str]:
    if judge_status == "退堆" or judge_rank == "退堆":
        return False, "退堆判定不得出堆干仓"
    if judge_status != "已达终点":
        return False, "发酵未达终点禁出堆干仓"
    return True, "可出堆干仓"


def can_seal_blend(store_status: str | None, judge_status: str | None, blend_status: str | None) -> tuple[bool, str]:
    if judge_status == "退堆":
        return False, "退堆判定不得封存拼配样"
    if store_status != "已干仓":
        return False, "未干仓禁立拼配样封存"
    if blend_status == "已封存":
        return False, "已封存禁回改草稿拼配"
    return True, "可封存拼配"


def policy_bundle() -> dict[str, Any]:
    return {
        "allowed_status": {k: sorted(v) for k, v in ALLOWED_STATUS.items()},
        "ranks": sorted(RANKS),
        "page_hints": [{"slug": k, "hint": v} for k, v in PAGE_HINTS.items()],
        "seal_gates": seal_gate_text(),
        "min_turn_gap_hours": MIN_TURN_GAP_HOURS,
        "target_moisture_band": list(TARGET_MOISTURE_BAND),
        "climate_temp_band": list(CLIMATE_TEMP_BAND),
        "climate_rh_band": list(CLIMATE_RH_BAND),
        "note": "本仓不使用扣留匣/齐套贯验/放行证/轧染色牢度语义。",
    }
