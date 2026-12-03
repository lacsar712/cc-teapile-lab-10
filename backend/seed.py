# -*- coding: utf-8 -*-
from __future__ import annotations
from db import connect, ensure_db, now_iso


def seed_data() -> None:
    ensure_db()
    with connect() as conn:
        if conn.execute("SELECT COUNT(*) AS c FROM leaf_intake").fetchone()["c"]:
            return
        ts = now_iso()
        leaves = [
            ("IN-勐海-01", "勐海坝区", 820.0, "已验收", "春尾"),
            ("IN-布朗-02", "布朗山", 640.0, "待验收", "湿重未核"),
            ("IN-景迈-03", "景迈山", 710.0, "已验收", "优先翻堆"),
            ("IN-南糯-04", "南糯山", 580.0, "已验收", "水分严"),
            ("IN-易武-05", "易武", 460.0, "待验收", "薄堆"),
            ("IN-班章-06", "老班章", 900.0, "已验收", "正式渥堆中"),
        ]
        for no, g, kg, st, note in leaves:
            conn.execute(
                "INSERT INTO leaf_intake(intake_no, garden, wet_kg, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (no, g, kg, st, note, "seed", ts, ts),
            )
        piles = [
            ("PILE-勐海01", "IN-勐海-01", 18.0, "已出堆"),
            ("PILE-景迈03", "IN-景迈-03", 17.5, "正式渥堆"),
            ("PILE-南糯04", "IN-南糯-04", 19.0, "正式渥堆"),
            ("PILE-班章06", "IN-班章-06", 18.5, "试堆"),
        ]
        for pno, ino, tm, st in piles:
            conn.execute(
                "INSERT INTO pile_batch(pile_no, intake_no, target_moisture, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (pno, ino, tm, st, "seed", "seed", ts, ts),
            )
        conn.execute(
            "INSERT INTO turn_log(turn_no, pile_no, gap_hours, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("TR-01", "PILE-勐海01", 72.0, "已翻", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO turn_log(turn_no, pile_no, gap_hours, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("TR-02", "PILE-景迈03", 48.0, "已翻", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO climate_patrol(patrol_no, pile_no, temp_c, rh_pct, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ("CL-01", "PILE-勐海01", 52.0, 78.0, "已巡", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO climate_patrol(patrol_no, pile_no, temp_c, rh_pct, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ("CL-02", "PILE-南糯04", 0.0, 0.0, "未巡", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO moisture_test(test_no, pile_no, moisture_pct, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("MS-01", "PILE-勐海01", 17.8, "达标", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO moisture_test(test_no, pile_no, moisture_pct, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("MS-02", "PILE-景迈03", 0.0, "未测", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO ferment_judge(judge_no, pile_no, score, rank, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ("JG-01", "PILE-勐海01", 86.0, "达标出堆", "已达终点", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO ferment_judge(judge_no, pile_no, score, rank, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ("JG-02", "PILE-景迈03", 40.0, "退堆", "退堆", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO dry_store(store_no, pile_no, days, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("DS-01", "PILE-勐海01", 14.0, "已干仓", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO blend_seal(blend_no, pile_no, judge_no, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("BL-勐海01", "PILE-勐海01", "JG-01", "已封存", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO blend_seal(blend_no, pile_no, judge_no, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("BL-景迈03", "PILE-景迈03", "JG-02", "草稿拼配", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO turn_log(turn_no, pile_no, gap_hours, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("TR-03", "PILE-南糯04", 24.0, "待翻", "间隔未满样例", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO climate_patrol(patrol_no, pile_no, temp_c, rh_pct, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ("CL-03", "PILE-景迈03", 55.0, 80.0, "已巡", "seed", "seed", ts, ts),
        )
        conn.execute(
            "INSERT INTO dry_store(store_no, pile_no, days, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("DS-02", "PILE-景迈03", 0.0, "待干仓", "退堆旁路样例", "seed", ts, ts),
        )
        conn.commit()


def seed_status_counts() -> dict[str, int]:
    ensure_db()
    with connect() as conn:
        return {
            "leaf_intake": conn.execute("SELECT COUNT(*) c FROM leaf_intake").fetchone()["c"],
            "pile_batch": conn.execute("SELECT COUNT(*) c FROM pile_batch").fetchone()["c"],
            "turn_log": conn.execute("SELECT COUNT(*) c FROM turn_log").fetchone()["c"],
            "climate_patrol": conn.execute("SELECT COUNT(*) c FROM climate_patrol").fetchone()["c"],
            "moisture_test": conn.execute("SELECT COUNT(*) c FROM moisture_test").fetchone()["c"],
            "ferment_judge": conn.execute("SELECT COUNT(*) c FROM ferment_judge").fetchone()["c"],
            "dry_store": conn.execute("SELECT COUNT(*) c FROM dry_store").fetchone()["c"],
            "blend_seal": conn.execute("SELECT COUNT(*) c FROM blend_seal").fetchone()["c"],
        }
