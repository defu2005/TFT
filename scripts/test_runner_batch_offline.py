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


def world(gold, sold=(), *, xp=(2, 10), level=5, xp_price=4, shop=SHOP, detected=True):
    slots = []
    for i, (oid, price) in enumerate(shop):
        slots.append({"kind": "empty"} if i in sold else {"id": oid, "price": price})
    return {"hudDetected": detected, "set": 19, "gold": gold, "level": level,
            "xp": {"current": xp[0], "needed": xp[1]}, "shopSlots": slots,
            "xpPrice": xp_price, "rerollPrice": 2}


def fr(t, hud, *, home=True, phase="chuan_bi", bench=(0, 1, 2), roster=True, rnd="r1"):
    return Frame(t, rnd, phase, home, hud, bench, roster)


def buy_intent(slots=(1, 2, 3), iid="i1"):
    steps = tuple(Step(f"buy_{n}", SHOP[n - 1][1], SHOP[n - 1][0]) for n in slots)
    return Intent(iid, "r1", steps, None)


def xp_intent(n=5, cap=9):
    return Intent("x1", "r1", tuple(Step("level", 4) for _ in range(n)), cap)


def rc(step, action, received, status="ok", slot=None, intent="i1"):
    return Receipt(intent, step, action, slot, status, received)


def statuses(decisions):
    return [d.status for d in decisions]


def check_invariants(state, decisions):
    issued = [e for e in state.trace if e["status"] == "issue"]
    indices = [e["step"] for e in issued]
    assert len(indices) == len(set(indices)), "a step was issued twice"
    assert list(state.issued) == indices
    assert len(decisions) == len(state.trace)
    waiting = False
    for entry in state.trace:
        if entry["status"] == "issue":
            assert not waiting, "issued while a step was still waiting"
            waiting = True
        elif entry["status"] in ("confirmed", "done", "cancel"):
            waiting = False
    assert len(trace_hash(state)) == 64


# ---- successful chains -------------------------------------------------------------

def test_three_shop_buys_chain_succeeds():
    intent = buy_intent((1, 2, 3))
    plan = fr(100, world(10))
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
    state, decisions = run(intent, plan, frames, receipts)
    assert [d.action for d in decisions if d.status == "issue"] == ["buy_1", "buy_2", "buy_3"]
    assert state.closed == "done"
    assert state.issued == (0, 1, 2)
    check_invariants(state, decisions)


def test_five_xp_buys_chain_succeeds():
    intent = xp_intent(5)
    plan = fr(100, world(20, xp=(2, 10)))
    frames, receipts = [], {}
    for k in range(5):
        frames.append(fr(200 + 200 * k, world(20 - 4 * k, xp=(2 + k, 10))))
        frames.append(fr(300 + 200 * k, world(20 - 4 * (k + 1), xp=(3 + k, 10))))
        receipts[len(frames) - 1] = [rc(k, "level", 250 + 200 * k, intent="x1")]
    state, decisions = run(intent, plan, frames, receipts)
    assert statuses(decisions).count("issue") == 5
    assert state.closed == "done"
    assert state.issued == (0, 1, 2, 3, 4)
    check_invariants(state, decisions)


def test_level_up_counts_as_xp_confirmation():
    intent = xp_intent(1)
    plan = fr(100, world(20, xp=(9, 10)))
    frames = [fr(200, world(20, xp=(9, 10))), fr(300, world(16, xp=(0, 10), level=6))]
    state, decisions = run(intent, plan, frames, {1: [rc(0, "level", 250, intent="x1")]})
    assert statuses(decisions) == ["issue", "done"]
    assert state.closed == "done"


# ---- blocks and cancels, one case each ---------------------------------------------

BLOCK_CASES = [
    ("view_unverified", fr(200, world(10), home=False), "cancel"),
    ("phase_blocked", fr(200, world(10), phase="khong_ro"), "cancel"),
    ("round_changed", Frame(200, "r2", "chuan_bi", True, world(10), (0, 1, 2), True), "cancel"),
    ("hud_unavailable", fr(200, world(10, detected=False)), "blocked"),
    ("hud_incomplete", fr(200, {k: v for k, v in world(10).items() if k != "xp"}), "blocked"),
    ("bench_unverified", Frame(200, "r1", "chuan_bi", True, world(10), None, True), "blocked"),
    ("bench_full", fr(200, world(10), bench=()), "cancel"),
    ("roster_unverified", fr(200, world(10), roster=None), "blocked"),
    ("gold_short", fr(200, world(1)), "cancel"),
    ("shop_changed", fr(200, world(10, sold=(0,))), "cancel"),
]


@pytest.mark.parametrize("reason, frame, kind", BLOCK_CASES, ids=[c[0] for c in BLOCK_CASES])
def test_block_or_cancel_reason(reason, frame, kind):
    plan = fr(100, world(10))
    state = new_state(buy_intent((1,)), plan)
    state, decision = advance(state, frame)
    assert decision.action is None
    assert decision.reason == reason
    assert decision.status == kind
    if kind == "cancel":
        assert state.closed == reason
    else:
        assert state.closed is None


def test_xp_capped_cancels_at_issue():
    intent = xp_intent(1, cap=5)
    state = new_state(intent, fr(100, world(20, level=5)))
    state, decision = advance(state, fr(200, world(20, level=5)))
    assert decision.reason == "xp_capped"
    assert state.closed == "xp_capped"


def test_plan_frame_must_be_valid():
    with pytest.raises(ValueError):
        new_state(buy_intent((1,)), fr(100, world(10), home=False))


# ---- waiting, receipts, and the same-price reroll ----------------------------------

def test_reroll_at_same_price_cancels_during_wait():
    intent = buy_intent((1,))
    reroll_all = world(8, shop=(("Z", 2), ("Y", 2), ("X", 3), ("W", 1), ("V", 5)))
    frames = [fr(200, world(10)), fr(300, reroll_all)]
    state, decisions = run(intent, fr(100, world(10)), frames, {1: [rc(0, "buy_1", 250, slot=1)]})
    assert state.closed == "shop_changed"
    assert "confirmed" not in statuses(decisions)


def test_false_buy_with_one_slot_changed_cancels_as_wrong_change():
    intent = buy_intent((1,))
    changed = world(8, shop=(("Z", 2),) + SHOP[1:])
    frames = [fr(200, world(10)), fr(300, changed)]
    state, decisions = run(intent, fr(100, world(10)), frames, {1: [rc(0, "buy_1", 250, slot=1)]})
    assert state.closed == "hud_wrong_change"
    assert "confirmed" not in statuses(decisions)


def test_duplicate_receipt_during_next_step_is_ignored():
    intent = buy_intent((1, 2))
    frames = [
        fr(200, world(10)),
        fr(300, world(8, sold=(0,))),
        fr(400, world(8, sold=(0,))),
        fr(500, world(8, sold=(0,))),
    ]
    receipts = {1: [rc(0, "buy_1", 250, slot=1)], 3: [rc(0, "buy_1", 260, slot=1)]}
    state, decisions = run(intent, fr(100, world(10)), frames, receipts)
    assert decisions[3].status == "await_receipt"
    assert state.pending is not None and state.pending.step == 1
    assert state.closed is None
    assert state.issued == (0, 1)
    assert "duplicate" in state.trace[-1]["rx"]
    check_invariants(state, decisions)


def test_receipt_ok_but_hud_unchanged_cancels_after_timeout():
    intent = buy_intent((1,))
    frames = [fr(200, world(10)), fr(300, world(10)), fr(1700, world(10))]
    state, decisions = run(intent, fr(100, world(10)), frames, {1: [rc(0, "buy_1", 250, slot=1)]})
    assert decisions[1].status == "await_hud_change"
    assert state.closed == "hud_unchanged"


def test_missing_receipt_with_spent_hud_never_resends():
    intent = buy_intent((1, 2))
    frames = [
        fr(200, world(10)),
        fr(300, world(8, sold=(0,))),
        fr(400, world(8, sold=(0,))),
        fr(1700, world(8, sold=(0,))),
    ]
    state, decisions = run(intent, fr(100, world(10)), frames)
    assert state.issued == (0,)
    assert statuses(decisions)[1:3] == ["await_receipt", "await_receipt"]
    assert state.closed == "receipt_missing"
    check_invariants(state, decisions)


def test_receipt_dated_before_issue_cancels():
    intent = buy_intent((1,))
    frames = [fr(200, world(10)), fr(300, world(8, sold=(0,)))]
    state, _ = run(intent, fr(100, world(10)), frames, {1: [rc(0, "buy_1", 150, slot=1)]})
    assert state.closed == "receipt_wrong_step"


def test_failed_receipt_cancels():
    intent = buy_intent((1,))
    frames = [fr(200, world(10)), fr(300, world(10))]
    state, _ = run(intent, fr(100, world(10)), frames,
                   {1: [rc(0, "buy_1", 250, status="failed", slot=1)]})
    assert state.closed == "receipt_failed"


def test_receipt_for_other_intent_or_step_cancels():
    intent = buy_intent((1, 2))
    frames = [fr(200, world(10)), fr(300, world(10))]
    state, _ = run(intent, fr(100, world(10)), frames,
                   {1: [rc(0, "buy_1", 250, slot=1, intent="other")]})
    assert state.closed == "receipt_wrong_step"
    state2, _ = run(intent, fr(100, world(10)), frames,
                    {1: [rc(1, "buy_2", 250, slot=2)]})
    assert state2.closed == "receipt_wrong_step"


def test_late_receipt_after_cancel_is_ignored():
    intent = buy_intent((1,))
    frames = [fr(200, world(10)), fr(1700, world(10)), fr(1800, world(10))]
    state, decisions = run(intent, fr(100, world(10)), frames,
                           {2: [rc(0, "buy_1", 1750, slot=1)]})
    assert state.closed == "receipt_missing"
    assert decisions[2].status == "closed"
    assert "ignored" in state.trace[-1]["rx"]
    assert state.issued == (0,)


def test_stale_frame_changes_nothing():
    intent = buy_intent((1,))
    state = new_state(intent, fr(100, world(10)))
    state, _ = advance(state, fr(200, world(10)))
    before = state
    state, decision = advance(state, fr(200, world(10)))
    assert decision.status == "stale_frame"
    assert state.pending == before.pending
    assert state.issued == before.issued


def test_gold_short_at_third_buy_reports_confirmed_steps():
    intent = buy_intent((1, 2, 3))
    frames = [
        fr(200, world(6)),
        fr(300, world(4, sold=(0,))),
        fr(400, world(4, sold=(0,))),
        fr(500, world(2, sold=(0, 1))),
        fr(600, world(2, sold=(0, 1))),
    ]
    receipts = {1: [rc(0, "buy_1", 250, slot=1)], 3: [rc(1, "buy_2", 450, slot=2)]}
    state, _ = run(intent, fr(100, world(6)), frames, receipts)
    assert state.closed == "gold_short"
    assert state.next_index == 2
    assert state.issued == (0, 1)


# ---- invariants, determinism, and import scan --------------------------------------

def test_same_input_gives_same_trace_hash():
    intent = buy_intent((1, 2))
    frames = [fr(200, world(10)), fr(300, world(8, sold=(0,))), fr(400, world(8, sold=(0,)))]
    receipts = {1: [rc(0, "buy_1", 250, slot=1)]}
    a, _ = run(intent, fr(100, world(10)), frames, receipts)
    b, _ = run(intent, fr(100, world(10)), frames, receipts)
    assert trace_hash(a) == trace_hash(b)
    assert len(trace_hash(a)) == 64


def test_module_imports_only_standard_library():
    source = (Path(__file__).parent / "runner_batch_offline.py").read_text(encoding="utf-8")
    roots = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    assert roots <= set(sys.stdlib_module_names) | {"__future__"}, roots - set(sys.stdlib_module_names)
