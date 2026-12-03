# -*- coding: utf-8 -*-
import os
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("TEAPILE_DATA", str(ROOT / ".testdata2"))

from auth import login  # noqa: E402
from seed import seed_data  # noqa: E402
from services import leaf_svc, pile_svc, pile_gate  # noqa: E402
from services.policy import policy_bundle  # noqa: E402


def test_login_and_policy():
    seed_data()
    assert login("dispatcher", "teapile")
    pb = policy_bundle()
    assert "leaf_intake" in pb["allowed_status"]
    assert pb["seal_gates"]


def test_create_leaf_and_snapshot():
    seed_data()
    item = leaf_svc.create_item(
        {"intake_no": "IN-TEST-99", "garden": "测试园", "wet_kg": 100, "status": "已验收"},
        "dispatcher",
    )
    assert item["intake_no"] == "IN-TEST-99"
    pile = pile_svc.create_item(
        {"pile_no": "PILE-TEST-99", "intake_no": "IN-TEST-99", "target_moisture": 18, "status": "试堆"},
        "dispatcher",
    )
    snap = pile_gate.snapshot("PILE-TEST-99")
    assert snap["pile"]["pile_no"] == "PILE-TEST-99"
