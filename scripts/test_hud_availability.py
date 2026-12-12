"""Synthetic clocks only. Check that late data never reaches the policy or planner."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

import benchmark_hud_timing as bench
from teacher_replay_offline import (AVAILABILITY_SHA256, HudTimes, Observation, Response,
                                    compare, summarize)

BASE = Observation(10, "chuan_bi", True, tuple("abcde"), ("buy_1", "hold"), 20, 4)


def at(t, **changes):
    return replace(BASE, captureMonotonicSeconds=t, **changes)


def decide(history):
    return Response("buy_1", 0.1)


def check(history, future, times, *, checkpoint=decide, teacher=decide):
    return compare(history, future, decision_s=10, ttl_s=1, checkpoint=checkpoint,
                   teacher=teacher, hud_times=times)


def test_contract_pinned():
    path = Path(__file__).parents[1] / "docs/teacher-hud-availability-v1.json"
    assert sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == AVAILABILITY_SHA256


@pytest.mark.parametrize("field", ["phase", "home_view", "gold", "level", "shop", "legal", "auxiliary"])
def test_one_late_field_even_on_older_history_blocks_both_calls(field):
    seen = []

    def spy(history):
        seen.append(history)
        return decide(history)

    times = [replace(HudTimes.instant(9), **{field: 10.000001}), HudTimes.instant(10)]
    with pytest.raises(ValueError, match="decision cut"):
        check([at(9), BASE], [], times, checkpoint=spy, teacher=spy)
    assert not seen


@pytest.mark.parametrize("bad", [9.999999, float("nan"), float("inf"), True, "10", None])
def test_bad_receipt_clock(bad):
    with pytest.raises(ValueError):
        replace(HudTimes.instant(10), shop=bad)


@pytest.mark.parametrize("times", [[], [None], [HudTimes.instant(9)],
                                    [HudTimes.instant(10), HudTimes.instant(10.1)]])
def test_missing_extra_or_wrong_frame_metadata_fails_before_policies(times):
    def fail(history):
        pytest.fail("must validate timestamps before inference")

    with pytest.raises(ValueError, match="HUD"):
        check([BASE], [], times, checkpoint=fail, teacher=fail)


def test_same_history_and_capture_eligibility_despite_read_delay():
    seen = []

    def policy(history):
        seen.append(history)
        return Response("buy_1", 0.1 if len(seen) == 1 else 0.3)

    times = [replace(HudTimes.instant(9.8), gold=10), replace(HudTimes.instant(10.05), shop=10.11),
             replace(HudTimes.instant(10.2), level=10.24), HudTimes.instant(10.3)]
    pair = check([at(9.8)], [at(10.05), at(10.2), at(10.3)], times, checkpoint=policy, teacher=policy)
    assert seen[0] is seen[1] and seen[0] == (at(9.8),)
    assert pair.checkpoint.checked_at_s == 10.2
    assert pair.checkpoint.hud_ready_s == 10.24
    assert pair.teacher.checked_at_s == pair.teacher.hud_ready_s == 10.3
    assert pair.teacher.reason == pair.checkpoint.reason == "would_execute"


@pytest.mark.parametrize("time,reason", [(10.199999, "shop_changed"), (10.2, "hud_superseded"),
                                         (10.25, "hud_superseded")])
def test_delayed_transient_change_cannot_be_skipped_or_backdated(time, reason):
    times = [HudTimes.instant(10), replace(HudTimes.instant(10.1), shop=time), HudTimes.instant(10.2)]
    pair = check([BASE], [at(10.1, shop=tuple("fghij")), at(10.2)], times,
                 teacher=lambda history: Response("buy_1", 0.2))
    assert pair.teacher.reason == pair.checkpoint.reason == reason
    assert summarize([pair])["teacher"]["cancellations"] == {reason: 1}


def test_expiry_is_exclusive_and_later_reads_do_not_cancel_an_early_plan():
    times = [HudTimes.instant(10), HudTimes.instant(10.1), replace(HudTimes.instant(10.5), legal=11)]
    pair = check([BASE], [at(10.1), at(10.5, legal=())], times,
                 teacher=lambda history: Response("buy_1", 0.3))
    assert pair.checkpoint.reason == "would_execute"
    assert pair.teacher.reason == "hud_expired" and pair.teacher.hud_ready_s is None


@pytest.mark.parametrize("ready,delay,expected", [
    (0.45, 49, "planned"), (0.45, 50, "recheck_superseded"), (0.50, 1, "hud_superseded"),
    (0.75, 200, "planned"), (0.95, 50, "recheck_expired"), (1.00, 1, "hud_expired"),
])
def test_real_checkpoint_and_dry_plan_respect_total_elapsed_time(ready, delay, expected):
    if not os.environ.get("TFT_HUD_CHECKPOINT"):
        pytest.skip("requires the pinned synthetic checkpoint")
    weights = bench.load_and_verify_checkpoint(Path(os.environ["TFT_HUD_CHECKPOINT"]),
                                               expected_sha256=bench.SHA)[0]
    boxes = json.loads(bench.PROFILE.read_text(encoding="utf-8"))["shop"]
    last = ready >= 0.75
    ticks = iter(t * 1_000_000 for t in (0, 650 if last else 50, 2000, 2000 + delay))
    times = [HudTimes.instant(i / 4) for i in range(5)]
    index = 3 if last else 1
    times[index] = replace(times[index], auxiliary=ready)
    _, plan = bench.trial(bench.scenarios()["buy"], weights, boxes,
                          clock=ticks.__next__, hud_times=times)
    assert plan["status"] == expected
    assert ("target" in plan) == (expected == "planned")

def test_late_initial_gold_blocks_inference_in_benchmark_bridge():
    times = [HudTimes.instant(i / 4) for i in range(5)]
    times[0] = replace(times[0], gold=0.000001)

    def fail(*args, **kwargs):
        pytest.fail("policy was given data from the future")

    with pytest.raises(ValueError, match="decision cut"):
        bench.trial(bench.scenarios()["buy"], None, None, infer=fail, hud_times=times)


def test_read_latency_only_cancels_the_affected_plan():
    def fake_buy(*args, **kwargs):
        return dict(proposal="buy_1", boardCandidates=4, benchCandidates=2)

    def run(arrival):
        clocks = [HudTimes.instant(i / 4) for i in range(5)]
        clocks[1] = replace(clocks[1], shop=arrival)
        ns = iter((0, 50_000_000, 500_000_000, 550_000_000))
        boxes = json.loads(bench.PROFILE.read_text(encoding="utf-8"))["shop"]
        return bench.trial(bench.scenarios()["buy"], None, boxes, infer=fake_buy,
                           clock=ns.__next__, hud_times=clocks)

    fast, planned = run(0.25)
    late, cancelled = run(0.45)
    assert fast.teacher == late.teacher
    assert fast.checkpoint.response == late.checkpoint.response
    assert planned["status"] == "planned"
    assert cancelled["status"] == "recheck_superseded" and "target" not in cancelled
