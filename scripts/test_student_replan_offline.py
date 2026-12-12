"""Synthetic frames, pinned checkpoint, no capture or dispatch."""
from dataclasses import replace
import os
from pathlib import Path

import pytest

from benchmark_hud_timing import Screen, SHA, load_and_verify_checkpoint
from student_replan_offline import Tick, replan
from propose_hud_image import robin_inspection_layout

BASE = Screen()
SWAP = replace(BASE, offers=(("z", 1), *BASE.offers[1:]))


def tick(n, screen=BASE):
    return Tick(n * 250, n * 250 + 10, "2-1", screen)


def buy(image, hud, weights, **options):
    seen = sorted(robin_inspection_layout(image)["targets"])
    return dict(proposal="buy_1", boardCandidates=4, benchCandidates=2, rosterTargets=seen)


def run(*ticks, infer=buy, deadline=1500, clock=lambda: 0):
    return replan(ticks, None, deadline_ms=deadline, infer=infer, clock_ns=clock)


def test_changed_slot_restarts_even_if_the_action_name_is_identical():
    trace = run(tick(0), tick(1, SWAP), tick(2, SWAP), tick(3))
    assert [x["status"] for x in trace] == ["proposed", "shop_changed", "planned"]
    assert trace[-1]["source_ms"] == 250 and trace[-1]["target"] == "shop:1"
    assert trace[-1]["offer"] == "z" and trace[-1]["executed"] is False
    assert all("target" not in x for x in trace[:-1])


def test_aba_cannot_resurrect_a_stale_offer():
    trace = run(tick(0), tick(1, SWAP), tick(2), tick(3))
    assert [x["status"] for x in trace].count("shop_changed") == 2
    assert trace[-1]["source_ms"] == 500 and trace[-1]["capture_ms"] == 750


@pytest.mark.parametrize("change", [dict(home=None), dict(home=False), dict(phase="khong_ro"),
                                     dict(detected=False), dict(phase="giao_tranh")])
def test_never_calls_model_with_unverified_context(change):
    calls = []

    def spy(*a, **kw):
        calls.append(1)
        return buy(*a, **kw)

    trace = run(tick(0), tick(1, replace(BASE, **change)), tick(2), tick(3), infer=spy)
    assert len(calls) == 3 and trace[2]["status"] == "proposed"
    assert trace[-1]["source_ms"] == 500 and trace[-1]["status"] == "planned"


@pytest.mark.parametrize("change", [dict(gold=3), dict(bench=(0, 2)),
                                    dict(offers=(("a", 2), *BASE.offers[1:]))])
def test_restarts_on_other_state_changes(change):
    fresh = replace(BASE, **change)
    trace = run(tick(0), tick(1, fresh), tick(2, fresh))
    assert trace[-1]["source_ms"] == 250 and trace[-1]["status"] == "planned"
    assert "target" not in trace[1]


def test_unknown_or_late_hud_and_late_recheck_discard_pending():
    for ready in (None, 500):
        trace = run(tick(0), replace(tick(1), ready_ms=ready), tick(2))
        assert all("target" not in t for t in trace)
        assert trace[-1]["status"] == "proposed"
    ticks = iter((0, 0, 0, 240_000_000, 0, 0))
    late = run(tick(0), tick(1), tick(2), clock=ticks.__next__)
    assert late[1]["status"] == "superseded" and all("target" not in t for t in late)


def test_round_boundary_or_deadline_cannot_be_extended_by_retry():
    trace = run(tick(0), replace(tick(1), round_id="2-2"), tick(2), tick(3))
    assert trace[-1]["status"] == "round_changed"
    assert run(tick(0), tick(1), deadline=260)[-1]["status"] == "expired"
    assert run(tick(0), tick(1, SWAP), tick(2, SWAP), deadline=500)[-1]["status"] == "expired"


def test_duplicate_invalid_or_reversed_clocks_fail_before_inference():
    for bad in (tick(0), replace(tick(1), capture_ms=-1), replace(tick(1), ready_ms=249),
                replace(tick(1), round_id=""), replace(tick(1), ready_ms=True)):
        with pytest.raises(ValueError):
            run(tick(0), bad, infer=lambda *a, **kw: pytest.fail("inference before validation"))


@pytest.mark.parametrize("name", ["buy_0", "buy_6", "hold", None, "roll", "buy_1"])
def test_no_illegal_or_unnecessary_action(name):
    poor = replace(BASE, gold=0)
    trace = run(tick(0, poor), tick(1, poor), infer=lambda *a, **kw: {"proposal": name})
    assert all("target" not in row for row in trace)


def test_model_must_agree_on_fresh_capture():
    choices = iter(("buy_1", "buy_2", "buy_2"))
    trace = run(tick(0), tick(1), tick(2),
                infer=lambda *a, **kw: buy(*a, **kw) | {"proposal": next(choices)})
    assert trace[-1]["source_ms"] == 250 and trace[-1]["target"] == "shop:2"


@pytest.mark.parametrize("screens,source", [
    ([BASE, SWAP, SWAP], 250),
    ([BASE, replace(BASE, home=None), BASE, BASE], 500),
    ([BASE, SWAP, BASE, BASE], 500),
    ([BASE, replace(BASE, bench=(0, 2)), replace(BASE, bench=(0, 2))], 250),
])
def test_pinned_model_replans_from_fresh_frames(screens, source):
    if not os.environ.get("TFT_HUD_CHECKPOINT"):
        pytest.skip("requires the pinned synthetic HUD checkpoint")
    weights, _ = load_and_verify_checkpoint(Path(os.environ["TFT_HUD_CHECKPOINT"]), expected_sha256=SHA)
    trace = replan([tick(n, frame) for n, frame in enumerate(screens)], weights,
                   deadline_ms=1500, clock_ns=lambda: 0)
    assert trace[-1]["status"] == "planned" and trace[-1]["source_ms"] == source
    assert sum("target" in row for row in trace) == 1
    assert all(not row["executed"] for row in trace)


def test_missing_roster_evidence_cannot_confirm_a_purchase():
    trace = run(tick(0), tick(1), infer=lambda *a, **kw: dict(
        proposal="buy_1", boardCandidates=4, benchCandidates=2))
    assert all(row["status"] == "roster_unverified" for row in trace)
