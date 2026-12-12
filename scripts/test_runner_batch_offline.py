"""Ca kiểm cho scripts/runner_batch_offline.py. Chỉ dữ liệu giả, không chạm client hay chuột."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

from runner_batch_offline import (
    Frame,
    Intent,
    Receipt,
    Step,
    advance,
    new_state,
    run,
    trace_hash,
)

SHOP = (("A", 2), ("B", 2), ("C", 3), ("D", 1), ("E", 5))
ROUND = "r1"


def world(gold, sold=(), *, xp=(2, 10), level=5, xp_price=4, shop=SHOP, detected=True):
    slots = []
    for i, (oid, price) in enumerate(shop):
        slots.append({"kind": "empty"} if i in sold else {"id": oid, "price": price})
    return {"hudDetected": detected, "set": 19, "gold": gold, "level": level,
            "xp": {"current": xp[0], "needed": xp[1]}, "shopSlots": slots,
            "xpPrice": xp_price, "rerollPrice": 2}


def fr(t, hud, *, home=True, phase="chuan_bi", bench=(0, 1, 2), roster=True, rnd=ROUND):
    return Frame(t, rnd, phase, home, hud, bench, roster)


def buy_intent(slots=(1, 2, 3), iid="i1"):
    steps = tuple(Step(f"buy_{n}", SHOP[n - 1][1], SHOP[n - 1][0]) for n in slots)
    return Intent(iid, ROUND, steps, None)


def xp_intent(n=5, cap=9, iid="x1"):
    return Intent(iid, ROUND, tuple(Step("level", 4) for _ in range(n)), cap)


def rc(step, action, received, status="ok", slot=None, intent="i1", rnd=ROUND):
    return Receipt(intent, rnd, step, action, slot, status, received)


def statuses(decisions):
    return [d.status for d in decisions]


def check_invariants(state, decisions):
    assert len(decisions) == len(state.trace), "one trace entry per frame"
    for entry in state.trace:
        assert entry["executed"] is False
        assert isinstance(entry["capture_ms"], int)
    issued = [e["step"] for e in state.trace if e["status"] == "issue"]
    assert len(issued) == len(set(issued)), "a step was issued twice"
    assert list(state.issued) == issued
    waiting = False
    for entry in state.trace:
        if entry["status"] == "issue":
            assert not waiting, "issued while a step was still waiting"
            waiting = True
        elif entry["status"] in ("confirmed", "done", "cancel", "stop"):
            waiting = False
    assert len(trace_hash(state)) == 64


TEST_RECEIPT_TIMEOUT_MS = 1500  # các ca cũ viết cho hạn 1500 ms; hạn mặc định hiện là 3000


def checked(intent, plan, frames, receipts=None, **kw):
    kw.setdefault("receipt_timeout_ms", TEST_RECEIPT_TIMEOUT_MS)
    state, decisions = run(intent, plan, frames, receipts, **kw)
    check_invariants(state, decisions)
    return state, decisions


# ---- successful chains -------------------------------------------------------------

def test_three_shop_buys_chain_succeeds():
    frames = [
        fr(200, world(10)),
        fr(300, world(8, sold=(0,))),
        fr(400, world(8, sold=(0,))),
        fr(500, world(6, sold=(0, 1))),
        fr(600, world(6, sold=(0, 1))),
        fr(700, world(3, sold=(0, 1, 2))),
    ]
    receipts = {
        1: [rc(0, "buy_1", 250, slot=1)],
        3: [rc(1, "buy_2", 450, slot=2)],
        5: [rc(2, "buy_3", 650, slot=3)],
    }
    state, decisions = checked(buy_intent((1, 2, 3)), fr(100, world(10)), frames, receipts)
    assert [d.action for d in decisions if d.status == "issue"] == ["buy_1", "buy_2", "buy_3"]
    assert state.closed == "done"
    assert state.issued == (0, 1, 2)


def test_five_xp_buys_chain_succeeds():
    frames, receipts = [], {}
    for k in range(5):
        frames.append(fr(200 + 200 * k, world(20 - 4 * k, xp=(2 + k, 10))))
        frames.append(fr(300 + 200 * k, world(20 - 4 * (k + 1), xp=(3 + k, 10))))
        receipts[len(frames) - 1] = [rc(k, "level", 250 + 200 * k, intent="x1")]
    state, decisions = checked(xp_intent(5), fr(100, world(20, xp=(2, 10))), frames, receipts)
    assert statuses(decisions).count("issue") == 5
    assert state.closed == "done"
    assert state.issued == (0, 1, 2, 3, 4)


def test_level_up_counts_as_xp_confirmation():
    frames = [fr(200, world(20, xp=(9, 10))), fr(300, world(16, xp=(0, 10), level=6))]
    state, decisions = checked(xp_intent(1), fr(100, world(20, xp=(9, 10))), frames,
                               {1: [rc(0, "level", 250, intent="x1")]})
    assert statuses(decisions) == ["issue", "done"]
    assert state.closed == "done"


# ---- blocks and cancels: one case each, with its trace entry --------------------------

BLOCK_CASES = [
    ("view_unverified", fr(200, world(10), home=False), "cancel"),
    ("phase_blocked", fr(200, world(10), phase="khong_ro"), "cancel"),
    ("round_changed", Frame(200, "r2", "chuan_bi", True, world(10), (0, 1, 2), True), "cancel"),
    ("hud_unavailable", fr(200, world(10, detected=False)), "blocked"),
    ("hud_incomplete", fr(200, {k: v for k, v in world(10).items() if k != "xp"}), "blocked"),
    ("bench_unverified", Frame(200, ROUND, "chuan_bi", True, world(10), None, True), "blocked"),
    ("bench_full", fr(200, world(10), bench=()), "cancel"),
    ("roster_unverified", fr(200, world(10), roster=None), "blocked"),
    ("gold_short", fr(200, world(1)), "cancel"),
    ("shop_changed", fr(200, world(10, sold=(0,))), "cancel"),
]


@pytest.mark.parametrize("reason, frame, kind", BLOCK_CASES, ids=[c[0] for c in BLOCK_CASES])
def test_block_or_cancel_reason_is_traced(reason, frame, kind):
    state = new_state(buy_intent((1,)), fr(100, world(10)))
    state, decision = advance(state, frame)
    assert decision.action is None
    assert decision.reason == reason
    assert decision.status == kind
    entry = state.trace[-1]
    assert entry["capture_ms"] == 200 and entry["reason"] == reason and entry["executed"] is False
    assert (state.closed == reason) if kind == "cancel" else (state.closed is None)
    check_invariants(state, [decision])


def test_xp_capped_cancels_at_issue():
    state = new_state(xp_intent(1, cap=5), fr(100, world(20, level=5)))
    state, decision = advance(state, fr(200, world(20, level=5)))
    assert decision.reason == "xp_capped"
    assert state.closed == "xp_capped"


def test_plan_frame_must_be_valid():
    with pytest.raises(ValueError):
        new_state(buy_intent((1,)), fr(100, world(10), home=False))


def test_mixed_buy_and_xp_intent_is_rejected():
    mixed = Intent("m1", ROUND, (Step("buy_1", 2, "A"), Step("level", 4)), 9)
    with pytest.raises(ValueError):
        new_state(mixed, fr(100, world(10)))


def test_same_shop_slot_twice_is_rejected():
    twice = Intent("d1", ROUND, (Step("buy_1", 2, "A"), Step("buy_1", 2, "A")), None)
    with pytest.raises(ValueError):
        new_state(twice, fr(100, world(10)))


# ---- pending steps: loss, changes, and late receipts ----------------------------------

def test_view_loss_while_pending_cancels_and_keeps_the_unresolved_step():
    frames = [fr(200, world(10)), fr(300, world(10), home=False)]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames)
    assert decisions[1].status == "cancel"
    assert decisions[1].step == 0
    assert state.pending is not None and state.pending.step == 0
    assert state.closed == "view_unverified"


def test_phase_change_while_pending_cancels():
    frames = [fr(200, world(10)), fr(300, world(10), phase="khong_ro")]
    state, _ = checked(buy_intent((1,)), fr(100, world(10)), frames)
    assert state.closed == "phase_blocked"
    assert state.pending.step == 0


def test_round_change_while_pending_cancels():
    frames = [fr(200, world(10)), Frame(300, "r2", "chuan_bi", True, world(10), (0, 1, 2), True)]
    state, _ = checked(buy_intent((1,)), fr(100, world(10)), frames)
    assert state.closed == "round_changed"
    assert state.pending.step == 0


def test_hud_lost_then_back_confirms_when_the_change_shows():
    frames = [
        fr(200, world(10)),
        fr(300, world(10, detected=False)),
        fr(400, world(8, sold=(0,))),
    ]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 250, slot=1)]})
    assert decisions[1].status == "await_hud_change"
    assert decisions[2].status == "done"
    assert state.closed == "done"


def test_target_slot_replaced_with_gold_unchanged_cancels_shop_changed():
    changed = world(10, shop=(("Z", 2),) + SHOP[1:])
    frames = [fr(200, world(10)), fr(300, changed)]
    state, _ = checked(buy_intent((1,)), fr(100, world(10)), frames,
                       {1: [rc(0, "buy_1", 250, slot=1)]})
    assert state.closed == "shop_changed"


def test_false_buy_into_other_card_cancels_shop_changed():
    changed = world(8, shop=(("Z", 2),) + SHOP[1:])
    frames = [fr(200, world(10)), fr(300, changed)]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 250, slot=1)]})
    assert state.closed == "shop_changed"
    assert "confirmed" not in statuses(decisions)


@pytest.mark.parametrize("hud", [world(7, sold=(0,)), world(8)],
                         ids=["empty_wrong_gold", "price_paid_card_kept"])
def test_buy_hud_wrong_change_cancels(hud):
    frames = [fr(200, world(10)), fr(300, hud)]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 250, slot=1)]})
    assert decisions[1].reason == "hud_wrong_change"
    assert state.closed == "hud_wrong_change"


def test_xp_gold_down_with_xp_unchanged_cancels():
    frames = [fr(200, world(20, xp=(9, 10))), fr(300, world(16, xp=(9, 10)))]
    state, decisions = checked(xp_intent(1), fr(100, world(20, xp=(9, 10))), frames,
                               {1: [rc(0, "level", 250, intent="x1")]})
    assert decisions[1].reason == "hud_wrong_change"
    assert state.closed == "hud_wrong_change"


def test_reroll_at_same_price_cancels_during_wait():
    reroll_all = world(8, shop=(("Z", 2), ("Y", 2), ("X", 3), ("W", 1), ("V", 5)))
    frames = [fr(200, world(10)), fr(300, reroll_all)]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 250, slot=1)]})
    assert state.closed == "shop_changed"
    assert "confirmed" not in statuses(decisions)


def test_shop_change_during_xp_batch_cancels():
    changed = world(16, xp=(0, 10), level=6, shop=(("Z", 2),) + SHOP[1:])
    frames = [fr(200, world(20, xp=(9, 10))), fr(300, changed)]
    state, _ = checked(xp_intent(2), fr(100, world(20, xp=(9, 10))), frames,
                       {1: [rc(0, "level", 250, intent="x1")]})
    assert state.closed == "shop_changed"


def test_shop_change_between_confirmation_and_next_issue_cancels():
    frames = [
        fr(200, world(10)),
        fr(300, world(8, sold=(0,))),
        fr(400, world(8, sold=(0,), shop=(("A", 2), ("B", 2), ("Q", 9), ("D", 1), ("E", 5)))),
    ]
    state, _ = checked(buy_intent((1, 2)), fr(100, world(10)), frames,
                       {1: [rc(0, "buy_1", 250, slot=1)]})
    assert state.issued == (0,)
    assert state.closed == "shop_changed"


def test_duplicate_receipt_during_next_step_is_ignored():
    frames = [
        fr(200, world(10)),
        fr(300, world(8, sold=(0,))),
        fr(400, world(8, sold=(0,))),
        fr(500, world(8, sold=(0,))),
    ]
    receipts = {1: [rc(0, "buy_1", 250, slot=1)], 3: [rc(0, "buy_1", 260, slot=1)]}
    state, decisions = checked(buy_intent((1, 2)), fr(100, world(10)), frames, receipts)
    assert decisions[3].status == "await_receipt"
    assert state.pending is not None and state.pending.step == 1
    assert state.closed is None
    assert state.issued == (0, 1)
    assert "duplicate" in state.trace[-1]["rx"]


def test_receipt_newer_than_confirming_frame_waits_for_a_newer_frame():
    frames = [fr(200, world(10)), fr(300, world(8, sold=(0,))), fr(400, world(8, sold=(0,)))]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 350, slot=1)]})
    assert decisions[1].status == "await_newer_hud"
    assert decisions[2].status == "done"


def test_receipt_ok_but_hud_unchanged_cancels_after_timeout():
    frames = [fr(200, world(10)), fr(300, world(10)), fr(1700, world(10))]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 250, slot=1)]})
    assert decisions[1].status == "await_hud_change"
    assert state.closed == "hud_unchanged"


def test_missing_receipt_with_spent_hud_never_resends():
    frames = [
        fr(200, world(10)),
        fr(300, world(8, sold=(0,))),
        fr(400, world(8, sold=(0,))),
        fr(1700, world(8, sold=(0,))),
    ]
    state, decisions = checked(buy_intent((1, 2)), fr(100, world(10)), frames)
    assert state.issued == (0,)
    assert statuses(decisions)[1:3] == ["await_receipt", "await_receipt"]
    assert state.closed == "receipt_missing"


@pytest.mark.parametrize("bad, reason", [
    (lambda: rc(0, "buy_2", 250, slot=1), "receipt_wrong_step"),
    (lambda: rc(0, "buy_1", 250, slot=2), "receipt_wrong_step"),
    (lambda: rc(0, "buy_1", 250, status="maybe", slot=1), "receipt_wrong_step"),
    (lambda: "not a receipt", "receipt_wrong_step"),
    (lambda: rc(0, "buy_1", 250, slot=1, rnd="r2"), "receipt_wrong_step"),
], ids=["wrong_action", "wrong_slot", "unknown_status", "non_receipt", "wrong_round"])
def test_bad_receipts_cancel_without_resend(bad, reason):
    frames = [fr(200, world(10)), fr(300, world(8, sold=(0,)))]
    state, _ = checked(buy_intent((1,)), fr(100, world(10)), frames, {1: [bad()]})
    assert state.closed == reason
    assert state.issued == (0,)


def test_receipt_dated_before_issue_cancels():
    frames = [fr(200, world(10)), fr(300, world(8, sold=(0,)))]
    state, _ = checked(buy_intent((1,)), fr(100, world(10)), frames,
                       {1: [rc(0, "buy_1", 150, slot=1)]})
    assert state.closed == "receipt_wrong_step"


def test_failed_receipt_cancels():
    frames = [fr(200, world(10)), fr(300, world(10))]
    state, _ = checked(buy_intent((1,)), fr(100, world(10)), frames,
                       {1: [rc(0, "buy_1", 250, status="failed", slot=1)]})
    assert state.closed == "receipt_failed"


def test_receipt_for_other_intent_or_step_cancels():
    frames = [fr(200, world(10)), fr(300, world(10))]
    state, _ = checked(buy_intent((1, 2)), fr(100, world(10)), frames,
                       {1: [rc(0, "buy_1", 250, slot=1, intent="other")]})
    assert state.closed == "receipt_wrong_step"
    state2, _ = checked(buy_intent((1, 2)), fr(100, world(10)), frames,
                        {1: [rc(1, "buy_2", 250, slot=2)]})
    assert state2.closed == "receipt_wrong_step"


def test_late_receipt_for_the_unresolved_step_is_traced():
    frames = [fr(200, world(10)), fr(1700, world(10)), fr(1800, world(10))]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {2: [rc(0, "buy_1", 1750, slot=1)]})
    assert state.closed == "receipt_missing"
    assert decisions[2].status == "closed"
    assert state.trace[-1]["rx"] == ["late_ok"]
    assert state.pending is not None and state.pending.step == 0
    assert state.issued == (0,)


def test_stale_frame_changes_nothing_and_drops_receipts():
    state = new_state(buy_intent((1,)), fr(100, world(10)))
    state, _ = advance(state, fr(200, world(10)))
    before = state
    state, decision = advance(state, fr(200, world(10)), [rc(0, "buy_1", 150, slot=1)])
    assert decision.status == "stale_frame"
    assert state.pending == before.pending
    assert state.issued == before.issued
    assert state.trace[-1]["rx"] == ["dropped"]


# ---- XP price, cap, and bench -----------------------------------------------------------

def test_xp_price_change_cancels():
    state = new_state(xp_intent(1), fr(100, world(20)))
    state, decision = advance(state, fr(200, world(20, xp_price=5)))
    assert decision.reason == "price_changed"


def test_xp_cap_reached_mid_chain_cancels_before_second_buy():
    frames = [
        fr(200, world(20, xp=(9, 10), level=5)),
        fr(300, world(16, xp=(0, 10), level=6)),
        fr(400, world(16, xp=(0, 10), level=6)),
    ]
    state, decisions = checked(xp_intent(3, cap=6), fr(100, world(20, xp=(9, 10), level=5)),
                               frames, {1: [rc(0, "level", 250, intent="x1")]})
    assert statuses(decisions) == ["issue", "confirmed", "cancel"]
    assert state.closed == "xp_capped"
    assert state.issued == (0,)


def test_bench_runs_out_at_third_buy():
    frames = [
        fr(200, world(10), bench=(0, 1, 2)),
        fr(300, world(8, sold=(0,)), bench=(1, 2)),
        fr(400, world(8, sold=(0,)), bench=(1, 2)),
        fr(500, world(6, sold=(0, 1)), bench=(2,)),
        fr(600, world(6, sold=(0, 1)), bench=()),
    ]
    state, decisions = checked(buy_intent((1, 2, 3)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 250, slot=1)], 3: [rc(1, "buy_2", 450, slot=2)]})
    assert state.closed == "bench_full"
    assert state.issued == (0, 1)


# ---- rà của Codex (25e13e085d, e9b669f608): XP đúng +4, phần dư, slot, hạn 3000 ms ----------

def test_xp_buy_that_gains_one_xp_instead_of_four_cancels():
    frames = [fr(200, world(20)), fr(300, world(16, xp=(3, 10)))]
    state, decisions = checked(xp_intent(1), fr(100, world(20)), frames,
                               {1: [rc(0, "level", 250, intent="x1")]})
    assert decisions[1].reason == "hud_wrong_change"
    assert state.closed == "hud_wrong_change"


def test_gold_down_eight_with_xp_up_eight_cancels():
    # Dấu hiệu gửi lặp hai lần: vàng giảm 8 trong khi một lượt mua giá 4.
    frames = [fr(200, world(20)), fr(300, world(12, xp=(10, 10)))]
    state, decisions = checked(xp_intent(1), fr(100, world(20)), frames,
                               {1: [rc(0, "level", 250, intent="x1")]})
    assert decisions[1].reason == "hud_wrong_change"


def test_xp_level_up_with_wrong_remainder_cancels():
    frames = [fr(200, world(20, xp=(9, 10))), fr(300, world(16, xp=(0, 10), level=6))]
    state, decisions = checked(xp_intent(1), fr(100, world(20, xp=(9, 10))), frames,
                               {1: [rc(0, "level", 250, intent="x1")]})
    assert decisions[1].reason == "hud_wrong_change"
    assert state.closed == "hud_wrong_change"


def test_xp_total_exactly_needed_levels_up_with_zero_remainder():
    frames = [fr(200, world(20, xp=(6, 10))), fr(300, world(16, xp=(0, 10), level=6))]
    state, decisions = checked(xp_intent(1), fr(100, world(20, xp=(6, 10))), frames,
                               {1: [rc(0, "level", 250, intent="x1")]})
    assert statuses(decisions) == ["issue", "stop"]
    assert state.closed == "level_up"
    assert state.issued == (0,)


def test_needed_changed_without_level_change_cancels():
    frames = [fr(200, world(20)), fr(300, world(16, xp=(6, 12)))]
    state, decisions = checked(xp_intent(1), fr(100, world(20)), frames,
                               {1: [rc(0, "level", 250, intent="x1")]})
    assert decisions[1].reason == "hud_wrong_change"


def test_level_up_stops_the_xp_batch_before_the_next_buy():
    frames = [
        fr(200, world(20, xp=(9, 10), level=5)),
        fr(300, world(16, xp=(3, 10), level=6)),
        fr(400, world(16, xp=(3, 10), level=6)),
    ]
    state, decisions = checked(xp_intent(3, cap=9), fr(100, world(20, xp=(9, 10), level=5)),
                               frames, {1: [rc(0, "level", 250, intent="x1")]})
    assert statuses(decisions) == ["issue", "stop", "closed"]
    assert state.closed == "level_up"
    assert state.issued == (0,)
    assert state.next_index == 1 and state.pending is None


def test_xp_step_with_offer_id_or_other_price_is_rejected():
    with pytest.raises(ValueError):
        new_state(Intent("x2", ROUND, (Step("level", 4, "Q"),), 9), fr(100, world(20)))
    with pytest.raises(ValueError):
        new_state(Intent("x3", ROUND, (Step("level", 5),), 9), fr(100, world(20)))


def test_buy_receipt_without_slot_cancels():
    frames = [fr(200, world(10)), fr(300, world(8, sold=(0,)))]
    state, _ = checked(buy_intent((1,)), fr(100, world(10)), frames, {1: [rc(0, "buy_1", 250)]})
    assert state.closed == "receipt_wrong_step"
    assert state.issued == (0,)


def test_xp_receipt_with_a_slot_cancels():
    frames = [fr(200, world(20)), fr(300, world(16, xp=(6, 10)))]
    state, _ = checked(xp_intent(1), fr(100, world(20)), frames,
                       {1: [rc(0, "level", 250, slot=1, intent="x1")]})
    assert state.closed == "receipt_wrong_step"


def test_receipt_after_deadline_does_not_confirm_even_if_hud_matches():
    frames = [fr(200, world(10)), fr(1800, world(8, sold=(0,)))]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 1750, slot=1)]})
    assert "confirmed" not in statuses(decisions)
    assert state.closed == "receipt_missing"
    assert state.trace[-1]["rx"] == ["late_ok"]
    assert state.pending is not None and state.pending.step == 0


def test_hud_change_captured_at_the_deadline_is_not_accepted():
    frames = [fr(200, world(10)), fr(1700, world(8, sold=(0,)))]
    state, decisions = checked(buy_intent((1,)), fr(100, world(10)), frames,
                               {1: [rc(0, "buy_1", 250, slot=1)]})
    assert "confirmed" not in statuses(decisions)
    assert state.closed == "hud_unchanged"


def test_default_receipt_timeout_is_3000_ms():
    frames = [fr(200, world(10)), fr(1700, world(10)), fr(3199, world(10))]
    state, decisions = run(buy_intent((1,)), fr(100, world(10)), frames)
    check_invariants(state, decisions)
    assert statuses(decisions) == ["issue", "await_receipt", "await_receipt"]
    assert state.closed is None
    state, decisions = run(buy_intent((1,)), fr(100, world(10)), frames + [fr(3200, world(10))])
    check_invariants(state, decisions)
    assert state.closed == "receipt_missing"


def test_default_timeout_accepts_a_receipt_at_2998_ms():
    frames = [fr(200, world(10)), fr(3199, world(8, sold=(0,)))]
    state, decisions = run(buy_intent((1,)), fr(100, world(10)), frames,
                           {1: [rc(0, "buy_1", 3198, slot=1)]})
    check_invariants(state, decisions)
    assert state.closed == "done"


# ---- determinism and import scan --------------------------------------------------------

def test_same_input_gives_same_trace_hash():
    frames = [fr(200, world(10)), fr(300, world(8, sold=(0,))), fr(400, world(8, sold=(0,)))]
    receipts = {1: [rc(0, "buy_1", 250, slot=1)]}
    a, _ = checked(buy_intent((1, 2)), fr(100, world(10)), frames, receipts)
    b, _ = checked(buy_intent((1, 2)), fr(100, world(10)), frames, receipts)
    assert trace_hash(a) == trace_hash(b)


def test_module_imports_only_standard_library():
    source = (Path(__file__).parent / "runner_batch_offline.py").read_text(encoding="utf-8")
    roots = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    assert roots <= set(sys.stdlib_module_names) | {"__future__"}, roots - set(sys.stdlib_module_names)
