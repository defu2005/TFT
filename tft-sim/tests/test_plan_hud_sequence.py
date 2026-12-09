from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from plan_hud_sequence import plan_hud_sequence


def test_plan_buys_distinct_affordable_offers_and_respects_the_bench():
    w, v = np.zeros((15, 1)), np.zeros((1, 26))
    w[0, 0] = 1
    v[0, 3:8] = [5, 4, 3, 2, 1]
    weights = {"w": w, "v": v}
    hud = dict(hudDetected=True, gold=6, hp=100, level=4, xp={"current": 2},
               shopSlots=[dict(id=str(i), price=2) for i in range(5)])
    decision = dict(proposal="buy_1", boardCandidates=4, benchCandidates=6)
    plan = plan_hud_sequence(hud, decision, weights)
    assert [step["slot"] for step in plan["steps"]] == [1, 2, 3]
    assert [step["goldAfter"] for step in plan["steps"]] == [4, 2, 0]
    assert len(plan_hud_sequence(hud, dict(decision, benchCandidates=8), weights)["steps"]) == 1
    assert plan_hud_sequence(hud, dict(decision, proposal="buy_2"), weights) is None


def test_level_plan_needs_all_five_clicks_to_meet_next_level_goal():
    hud = dict(hudDetected=True, gold=21, level=5, xp={"current": 0, "needed": 20}, xpPrice=4)
    decision = {"proposal": "level"}
    plan = plan_hud_sequence(hud, decision, {})
    assert plan["targetLevel"] == 6 and plan["cost"] == 20
    assert [step["xpAfter"] for step in plan["steps"]] == [4, 8, 12, 16, 0]
    assert plan["steps"][-1]["goldAfter"] == 1
    assert plan["steps"][-1]["levelAfter"] == 6
    assert plan_hud_sequence(dict(hud, gold=19), decision, {}) is None
    assert plan_hud_sequence(dict(hud, xpPrice=None), decision, {}) is None
