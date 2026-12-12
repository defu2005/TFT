"""Integration lane for an independently supplied runner_batch_offline checkout."""
from copy import deepcopy

import pytest

from test_student_batch_intent import EMPTY, Screen, model, propose_batch, start


def assert_runner_contract(model, runner, *, level):
    """Shared by the bridge test and a separate checkout of the offline dispatcher."""
    from student_batch_intent import to_intent
    args = (start(model, Screen(gold=32, level=5, offers=EMPTY), xp=(4, 24))
            if level else start(model))
    args["verified"]["verifiedEmptyBenchSlots"] = list(range(2, 9))
    projection = propose_batch(model, **args, owned={})
    intent = to_intent(projection, intent_id="xp" if level else "shop", round_id="2-1", runner=runner)
    assert len(intent.steps) == (5 if level else 3)
    hud = deepcopy(args["hud"])
    vacant = tuple(args["verified"]["verifiedEmptyBenchSlots"])

    def frame(ms, slots):
        return runner.Frame(capture_ms=ms, round_id="2-1", phase="chuan_bi", home=True,
                            hud=deepcopy(hud), bench_free=slots, roster_verified=True)

    initial = frame(0, vacant)
    frames, receipts = [], {}
    for i, step in enumerate(intent.steps):
        now = 100 + 100*i
        frames.append(frame(now, vacant))
        if level:
            slot = None
            assert step.action == "level" and step.offer_id is None and step.price == 4
            hud["gold"] -= 4
            hud["xp"]["current"] += 4
            if hud["xp"]["current"] == 24:
                hud.update(level=6, xp={"current": 0, "needed": 36})
        else:
            slot = i + 1
            assert (step.action, step.offer_id, step.price) == (f"buy_{slot}", "abc"[i], 1)
            hud["gold"] -= 1
            hud["shopSlots"][i] = {"kind": "empty"}
            vacant = vacant[1:]
        # Changed HUD alone is insufficient. Receipt plus a newer frame closes the step.
        frames.append(frame(now+10, vacant))
        receipts[len(frames)] = [runner.Receipt(intent.intent_id, intent.round_id, i, step.action,
                                               slot, "ok", now+20)]
        frames.append(frame(now+30, vacant))
    state, decisions = runner.run(intent, initial, frames, receipts, receipt_timeout_ms=3000)
    assert state.closed == "done" and state.pending is None
    assert state.issued == tuple(range(len(intent.steps)))
    assert [d.status for d in decisions[1::3]] == ["await_receipt"] * len(intent.steps)
    assert all(e["executed"] is False for e in state.trace)
    missing, _ = runner.run(intent, initial, frames[:3], {}, receipt_timeout_ms=3000)
    assert missing.issued == (0,) and missing.pending is not None
    if not level:
        from dataclasses import replace
        blocked, trace = runner.run(intent, initial, [replace(frames[0], bench_free=None)])
        assert blocked.issued == () and trace[0].reason == "bench_unverified"
        switched = deepcopy(frames[2])
        switched.hud["shopSlots"][4]["id"] = "different"
        stopped, _ = runner.run(intent, initial, [*frames[:2], switched], receipts)
        assert stopped.issued == (0,) and stopped.closed == "shop_changed"


@pytest.mark.parametrize("level", [False, True])
def test_dispatch_contract_when_runner_present(model, level):
    runner = pytest.importorskip("runner_batch_offline", reason="requires separate runner checkout")
    assert_runner_contract(model, runner, level=level)
