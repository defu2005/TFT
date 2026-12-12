"""End-to-end synthetic HUD, checkpoint, offline batch and receipt checks."""
from dataclasses import replace
import os
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tft-sim/scripts"))
from propose_hud_image import frame_proposal
from repro_hud_student import render_synthetic_robin_frame
from tft_local_vision.inspection_layout import BenchVacancy

import runner_batch_offline as runner
from student_batch_session import Observation, start, feed


@pytest.fixture(scope="module")
def bench():
    return BenchVacancy(render_synthetic_robin_frame(0, []))


def model(xp=False):
    w, v = np.zeros((14, 32)), np.zeros((32, 26))
    w[0, 0] = v[0, 2 if xp else 3] = 1
    return dict(w=w, v=v)


def see(bench, at, bought=0, xp=None, roster=None, weights=None):
    level = 4 if xp is None else (5 if xp < 5 else 6)
    slots = list(range(2+bought)) if roster is None else roster
    image = render_synthetic_robin_frame(level if xp != 5 else 5, slots)
    cards = [dict(kind="empty") if xp is not None or i < bought else dict(id=c, price=(1, 1, 1, 2, 3)[i])
             for i, c in enumerate("abcde")]
    hud = dict(set=19, hudDetected=True, gold=3-bought if xp is None else 32-4*xp,
               level=level, hp=80, rerollPrice=2, xpPrice=4, shopSlots=cards,
               xp=dict(current=2, needed=10) if xp is None else
                  dict(current=0, needed=36) if xp == 5 else dict(current=4+4*xp, needed=24))
    verified = frame_proposal(image, hud, weights or model(xp is not None),
                              bench_vacancy=bench, plan_xp_batch=True)
    return Observation(at, "2-1", True, "chuan_bi", hud, verified)


@pytest.mark.parametrize("pinned", [False, True])
@pytest.mark.parametrize("xp,n", [(False, 3), (True, 5)])
def test_fresh_student_reconfirms_each_step(bench, xp, n, pinned):
    weights = model(xp)
    if pinned:
        from repro_hud_student import load_and_verify_checkpoint
        if not os.getenv("TFT_HUD_CHECKPOINT"):
            pytest.skip("set TFT_HUD_CHECKPOINT for the pinned project checkpoint")
        weights = load_and_verify_checkpoint(
            Path(os.environ["TFT_HUD_CHECKPOINT"]),
            expected_sha256="b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa")[0]

    def view(t, i):
        return see(bench, t, xp=i, weights=weights) if xp else see(bench, t, i, weights=weights)

    session = start(weights, view(0, 0), intent_id="t", owned={})
    assert len(session.state.intent.steps) == n
    for i in range(n):
        t = 100*(i+1)
        session, event = feed(session, weights, view(t, i), now_ms=t+1)
        action = "level" if xp else f"buy_{i+1}"
        assert (event.status, event.action, event.step) == ("issue", action, i)
        session, event = feed(session, weights, view(t+10, i+1), now_ms=t+11)
        assert event.status == "await_receipt" and event.action is None
        receipt = runner.Receipt("t", "2-1", i, action, None if xp else i+1, "ok", t+20)
        session, event = feed(session, weights, view(t+30, i+1), now_ms=t+31, receipts=[receipt])
        assert event.status == ("done" if i == n-1 else "confirmed") and event.action is None
    assert session.state.closed == "done" and session.state.issued == tuple(range(n))
    assert all(not entry["executed"] for entry in session.state.trace)


@pytest.mark.parametrize("bad,reason", [
    ("shop", "shop_changed"), ("bench", "roster_changed"), ("lost", "view_unverified"),
    ("round", "round_changed"), ("gold", "economy_changed"), ("stale", "refresh_expired"),
    ("policy", "proposal_changed"), ("phase", "phase_blocked"), ("lag", "intent_expired"),
])
def test_interruption_never_replays_remaining_steps(bench, bad, reason):
    weights = model()
    session = start(weights, see(bench, 0), intent_id="t", owned={})
    session, _ = feed(session, weights, see(bench, 50), now_ms=51)
    rx = runner.Receipt("t", "2-1", 0, "buy_1", 1, "ok", 60)
    session, event = feed(session, weights, see(bench, 70, 1), receipts=[rx], now_ms=71)
    assert event.status == "confirmed"
    update = see(bench, 4000 if bad == "lag" else 100, 1,
                 roster=[0, 1, 4] if bad == "bench" else None)
    if bad == "shop":
        update.hud["shopSlots"][1]["id"] = "other"
    if bad == "gold":
        update.hud["gold"] += 2
    if bad == "lost":
        update = replace(update, home=None)
    if bad == "phase":
        update = replace(update, phase="combat")
    if bad == "round":
        update = replace(update, round_id="2-2")
    if bad == "policy":
        update.verified["proposal"] = "hold"
    now = update.capture_ms + (251 if bad == "stale" else 1)
    session, event = feed(session, weights, update, now_ms=now)
    assert event.reason == reason and event.action is None
    session, event = feed(session, weights, see(bench, 5000, 1), now_ms=5001)
    assert event.status == "closed" and session.state.issued == (0,)


def test_missing_reliable_slot_receipt_or_roster_stops_continuation(bench):
    weights = model()
    first = see(bench, 0)
    assert len(start(weights, first, intent_id="t").state.intent.steps) == 1
    session = start(weights, first, intent_id="t", owned={})
    blocked = see(bench, 30)
    del blocked.verified["verifiedEmptyBenchSlots"]
    paused, event = feed(session, weights, blocked, now_ms=31)
    assert event.reason == "bench_unverified" and not paused.state.issued
    pending, _ = feed(session, weights, see(bench, 50), now_ms=51)
    rx = runner.Receipt("t", "2-1", 0, "buy_1", 1, "ok", 60)
    for t, slots, receipts, why in [
            (70, [0, 1], [rx], "bench_landing_unverified"),
            (70, [0, 3, 4], [rx], "bench_landing_unverified"),
            (70, [0, 1, 2], [replace(rx, received_ms=100)], "future_receipt"),
            (3050, [0, 1, 2], [], "receipt_missing")]:
        final, event = feed(pending, weights, see(bench, t, 1, roster=slots), receipts=receipts, now_ms=t+1)
        assert final.state.closed == why and event.action is None
        assert final.state.issued == (0,) and final.state.pending is not None


def test_raw_xp_receipt_is_not_a_newer_hud_and_a_price_change_aborts(bench):
    weights = model(True)
    session = start(weights, see(bench, 0, xp=0), intent_id="x")
    pending, action = feed(session, weights, see(bench, 50, xp=0), now_ms=51)
    assert action.action == "level"
    receipt = runner.Receipt("x", "2-1", 0, "level", None, "ok", 60)
    waiting, result = feed(pending, weights, see(bench, 60, xp=1), receipts=[receipt], now_ms=61)
    assert result.status == "await_newer_hud" and result.action is None
    confirmed, result = feed(waiting, weights, see(bench, 70, xp=1), now_ms=71)
    assert result.status == "confirmed"
    changed = see(bench, 100, xp=1)
    changed.hud["xpPrice"] = 2
    final, result = feed(confirmed, weights, changed, now_ms=101)
    assert result.reason == "price_changed" and final.state.issued == (0,)


def test_a_changed_policy_cannot_be_overridden_by_old_proposal(bench):
    session = start(model(), see(bench, 0), intent_id="t", owned={})
    hold = model()
    hold["v"][:] = 0
    final, event = feed(session, hold, see(bench, 100), now_ms=101)
    assert event.reason == "proposal_changed"
    assert not final.state.issued and final.state.pending is None
