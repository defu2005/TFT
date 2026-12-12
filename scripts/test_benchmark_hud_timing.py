"""Synthetic-only checks for the HUD timing bridge and dry-run planner."""
import json
import os
from pathlib import Path

import pytest

import benchmark_hud_timing as bench
from replay_hud_purchase import compare_control, compare_purchase


def scripted_buy(image, hud, weights, *, plan_xp_batch):
    return dict(proposal="buy_1", boardCandidates=4, benchCandidates=2)


def check(case, *, first=30, recheck=25, infer=scripted_buy, weights=None):
    ticks = iter(t * 1_000_000 for t in (0, first, 2000, 2000 + recheck))
    boxes = json.loads(bench.PROFILE.read_text(encoding="utf-8"))["shop"]
    return bench.trial(bench.scenarios()[case], weights, boxes, infer=infer, clock=ticks.__next__)


@pytest.mark.parametrize("case,status", [
    ("shop_swap_then_back", "shop_changed"), ("price_only", "shop_changed"),
    ("lost_view_then_back", "view_unverified"), ("combat", "planning_ended"),
    ("no_longer_affordable", "illegal"), ("gold_changed_still_legal", "hud_changed"),
])
def test_changed_state_cannot_yield_a_plan(case, status):
    _, record = check(case)
    assert record["status"] == status and "target" not in record


def test_arms_wait_for_their_own_observation():
    pair, plan = check("swap_at_half_second", first=250)
    assert pair.checkpoint.checked_at_s == .25 and plan["target"] == "shop:1"
    assert pair.teacher.checked_at_s == .5 and pair.teacher.reason == "shop_changed"
    assert check("swap_at_half_second", first=251)[1] == {"status": "shop_changed"}


@pytest.mark.parametrize("delay,recheck,reason", [
    (0, 10, "no_fresh_frame"), (1000, 10, "response_expired"),
    (751, 10, "frame_expired"), (30, 250, "recheck_superseded"),
    (720, 250, "recheck_expired"),
])
def test_no_plan_on_stale_or_missing_evidence(delay, recheck, reason):
    _, plan = check("buy", first=delay, recheck=recheck)
    assert plan["status"] == reason and "target" not in plan


def test_inference_only_sees_cut_before_rechecking():
    calls = []

    def spy(image, hud, weights, **kwargs):
        calls.append(hud["gold"])
        return scripted_buy(image, hud, weights, **kwargs)

    check("no_longer_affordable", infer=spy)
    assert calls == [2]
    calls.clear()
    check("gold_changed_still_legal", infer=spy)
    assert calls == [2, 3]


def test_checkpoint_mismatch_rejected_before_loading(tmp_path):
    path = tmp_path / "wrong.npz"
    path.write_bytes(b"not weights")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        bench.benchmark(path, 1)


@pytest.fixture(scope="module")
def pinned():
    if not os.environ.get("TFT_HUD_CHECKPOINT"):
        pytest.skip("set TFT_HUD_CHECKPOINT to run the pinned model integration checks")
    return bench.load_and_verify_checkpoint(Path(os.environ["TFT_HUD_CHECKPOINT"]),
                                            expected_sha256=bench.SHA)[0]


@pytest.mark.parametrize("case,status", [
    ("hold", "hold"), ("abstain", "abstain"), ("bench_moved", "roster_targets_changed"),
])
def test_real_student_does_not_plan(pinned, case, status):
    _, record = check(case, weights=pinned, infer=bench.frame_proposal)
    assert record["status"] == status and "target" not in record


@pytest.mark.parametrize("case,target,count", [
    ("buy", "shop:1", 1), ("xp_batch", "control:xp", 2), ("reroll", "control:reroll", 1),
])
def test_real_student_plan_and_synthetic_receipt(pinned, case, target, count):
    _, plan = check(case, weights=pinned, infer=bench.frame_proposal)
    assert plan["status"] == "planned" and (plan["target"], plan["repeats"]) == (target, count)
    before = bench.scenarios()[case][0].hud()
    if case == "buy":
        after = dict(before, gold=1, shopSlots=[{"kind": "empty"}, *before["shopSlots"][1:]])
        verify = compare_purchase
    elif case == "xp_batch":
        after = dict(before, gold=16, level=5, xp=dict(current=0, needed=20))

        def verify(name, old, new):
            return compare_control(name, old, new, repeats=count)
    else:
        after = dict(before, gold=22, shopSlots=bench.Screen().hud()["shopSlots"])
        verify = compare_control
    assert verify(target, before, after)["status"] == "matches_proposal"
    assert verify(target, before, dict(after, gold=0))["status"] == "unknown"


def test_latency_is_nearest_rank_in_milliseconds():
    assert bench.latency_ms(iter([])) == dict(n=0, p50_ms=None, p95_ms=None)
    assert bench.latency_ms(i * 1_000_000 for i in range(20, 0, -1)) == dict(
        n=20, p50_ms=10, p95_ms=19)
