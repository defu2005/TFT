from copy import deepcopy
import os
from pathlib import Path

import pytest

from benchmark_hud_timing import Screen, EMPTY, SHA, frame_proposal, load_and_verify_checkpoint
from student_batch_intent import propose_batch

OFFERS = tuple(zip("abcde", (1, 1, 1, 2, 3)))


@pytest.fixture(scope="module")
def model():
    if not os.getenv("TFT_HUD_CHECKPOINT"):
        pytest.skip("requires pinned synthetic Student checkpoint")
    return load_and_verify_checkpoint(Path(os.environ["TFT_HUD_CHECKPOINT"]), expected_sha256=SHA)[0]


def start(model, screen=None, xp=None):
    screen = screen or Screen(gold=3, offers=OFFERS)
    hud = screen.hud()
    if xp:
        hud["xp"] = dict(current=xp[0], needed=xp[1])
    verified = frame_proposal(screen.render(), hud, model, plan_xp_batch=True)
    return dict(hud=hud, verified=verified, home=True, phase="chuan_bi")


def test_student_selects_three_purchases_without_modifying_the_screen(model):
    args = start(model)
    original = deepcopy(args)
    result = propose_batch(model, **args, owned={})
    assert args == original
    assert [step["action"] for step in result["steps"]] == ["buy_1", "buy_2", "buy_3"]
    assert [step["unit"] for step in result["steps"]] == ["a", "b", "c"]
    assert [step["gold_after"] for step in result["steps"]] == [2, 1, 0]
    assert result["steps"][0]["action"] == args["verified"]["proposal"]
    assert not result["executed"] and result["reason"] == "hold"


def test_student_selects_five_xp_and_stops_at_first_level(model):
    args = start(model, Screen(gold=32, level=5, offers=EMPTY), xp=(4, 24))
    plan = propose_batch(model, **args)
    assert len(plan["steps"]) == args["verified"]["xpClicks"] == 5
    assert [s["gold_after"] for s in plan["steps"]] == [28, 24, 20, 16, 12]
    assert all(s["action"] == "level" for s in plan["steps"])
    assert plan["reason"] == "level_boundary" and not plan["executed"]


def test_model_can_stop_xp_while_still_affordable(model):
    args = start(model, Screen(gold=20, offers=EMPTY), xp=(0, 20))
    plan = propose_batch(model, **args)
    assert 0 < len(plan["steps"]) == args["verified"]["xpClicks"] < 5
    assert plan["reason"] == "hold" and plan["steps"][-1]["gold_after"] >= 4


def test_uncertain_merge_limits_projection_to_current_step(model):
    args = start(model)
    assert len(propose_batch(model, **args)["steps"]) == 1
    result = propose_batch(model, **args, owned={"b": 2})
    assert [x["unit"] for x in result["steps"]] == ["a", "b"]
    assert result["reason"] == "possible_merge"


def test_no_purchase_beyond_last_free_bench_slot(model):
    args = start(model, Screen(gold=3, offers=OFFERS, bench=tuple(range(8))))
    assert args["verified"]["benchCandidates"] == 8
    assert len(propose_batch(model, **args, owned={})["steps"]) <= 1
    args = start(model)
    args["verified"]["verifiedEmptyBenchSlots"] = [8]
    assert len(propose_batch(model, **args, owned={})["steps"]) == 1
    args["verified"]["verifiedEmptyBenchSlots"] = []
    assert not propose_batch(model, **args, owned={})["steps"]


@pytest.mark.parametrize("field,value", [("gold", None), ("gold", True), ("gold", -1),
                                         ("hudDetected", False), ("hp", None), ("level", 0),
                                         ("xpPrice", 5), ("rerollPrice", None)])
def test_unknown_economy_is_not_an_intent(model, field, value):
    args = start(model)
    args["hud"][field] = value
    assert not propose_batch(model, **args, owned={})["steps"]


def test_unverified_view_or_changed_first_decision(model):
    args = start(model)
    for change in (dict(home=None), dict(home=False), dict(phase="giao_tranh")):
        assert not propose_batch(model, **(args | change), owned={})["steps"]
    args["verified"]["proposal"] = "buy_5"
    assert propose_batch(model, **args, owned={})["reason"] == "proposal_changed"


def test_incomplete_shop_and_invalid_receipt_inputs(model):
    args = start(model)
    for card in (None, {"id": "a"}, {"price": 1}, {"id": "a", "price": False}):
        bad = deepcopy(args)
        bad["hud"]["shopSlots"][0] = card
        assert not propose_batch(model, **bad, owned={})["steps"]
    assert not propose_batch(model, **args, owned={"a": True})["steps"]


def test_no_mixed_xp_after_spending_the_shop_budget(model):
    args = start(model, Screen(gold=28, offers=OFFERS))
    result = propose_batch(model, **args, owned={})
    names = [s["action"] for s in result["steps"]]
    assert names == ["buy_1", "buy_2", "buy_3", "buy_4", "buy_5"]
    assert result["reason"] == "shop_exhausted"


def test_xp_repeat_must_match_existing_frame_proposal(model):
    args = start(model, Screen(gold=32, level=5, offers=EMPTY), xp=(4, 24))
    args["verified"]["xpClicks"] = 4
    assert not propose_batch(model, **args)["steps"]



@pytest.mark.parametrize("change", [
    {"verifiedEmptyBenchSlots": [0]}, {"verifiedEmptyBenchSlots": [7, 7]},
    {"verifiedEmptyBenchSlots": [True]}, {"rosterTargets": []}, {"boardCandidates": False},
    {"benchCandidates": 10}, {"observedHp": None}, {"unknownPriceSlots": [2]},
])
def test_inconsistent_inventory_or_evidence_cannot_start_a_batch(model, change):
    args = start(model)
    args["verified"].update(change)
    assert not propose_batch(model, **args, owned={})["steps"]


def test_empty_projection_has_no_runner_intent():
    from student_batch_intent import to_intent
    with pytest.raises(ValueError):
        to_intent(dict(executed=False, steps=[]), intent_id="empty", round_id="2-1", runner=None)


def test_simple_bridge_carries_slot_price_and_cap(model):
    from types import SimpleNamespace
    from student_batch_intent import to_intent

    runner = SimpleNamespace(Step=lambda *args: args, Intent=dict)
    projection = propose_batch(model, **start(model), owned={})
    intent = to_intent(projection, intent_id="abc", round_id="2-1", runner=runner)
    assert intent == dict(intent_id="abc", round_id="2-1", level_cap=10,
                          steps=(("buy_1", 1, "a"), ("buy_2", 1, "b"), ("buy_3", 1, "c")))
