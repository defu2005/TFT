"""Replay one Student decision window on synthetic HUDs. Never sends input."""
from __future__ import annotations

from dataclasses import dataclass
import json
from time import perf_counter_ns

from benchmark_hud_timing import PROFILE, Screen, frame_proposal
from replay_hud_purchase import prepare_shop_action


@dataclass(frozen=True, slots=True)
class Tick:
    """Synthetic capture and last required field availability, in integer milliseconds."""
    capture_ms: int
    ready_ms: int | None
    round_id: str
    screen: Screen


def _validate(ticks, deadline):
    if not ticks or type(deadline) is not int or deadline <= 0:
        raise ValueError("expected frames and a positive deadline")
    previous = -1
    for t in ticks:
        if (type(t) is not Tick or type(t.screen) is not Screen
                or type(t.capture_ms) is not int or t.capture_ms <= previous
                or not isinstance(t.round_id, str) or not t.round_id.strip()
                or (t.ready_ms is not None and
                    (type(t.ready_ms) is not int or t.ready_ms < t.capture_ms))):
            raise ValueError("invalid synthetic tick")
        previous = t.capture_ms


def _blocked(t):
    s = t.screen
    if s.home is not True:
        return "view_unverified"
    if s.phase != "chuan_bi":
        return "phase_blocked"
    if not s.detected or t.ready_ms is None:
        return "hud_unavailable"
    return None


def replan(ticks, weights, *, deadline_ms, infer=frame_proposal, clock_ns=perf_counter_ns):
    """Return the trace up to one dry plan. Each rejection invalidates the old intent.

    Only the next capture time is used to discard a superseded result. The policy sees
    this tick alone. The original round and absolute deadline never change on retry.
    """
    ticks = tuple(ticks)
    _validate(ticks, deadline_ms)
    boxes = json.loads(PROFILE.read_text(encoding="utf-8"))["shop"]
    trace = []
    pending = None
    for i, tick in enumerate(ticks):
        screen = tick.screen
        log = {"capture_ms": tick.capture_ms, "ready_ms": tick.ready_ms, "executed": False}
        trace.append(log)
        if tick.round_id != ticks[0].round_id:
            log["status"] = "round_changed"
            break
        if tick.capture_ms >= deadline_ms:
            log["status"] = "expired"
            break
        next_ms = ticks[i + 1].capture_ms if i + 1 < len(ticks) else deadline_ms
        limit = min(deadline_ms, next_ms)
        stale = "expired" if limit == deadline_ms else "superseded"
        blocked = _blocked(tick)
        if blocked or tick.ready_ms >= limit:
            log["status"] = blocked or stale
            pending = None
            continue

        image, hud = screen.render(), screen.hud()
        start = clock_ns()
        proposal = infer(image, hud, weights, plan_xp_batch=True)
        action = proposal.get("proposal")
        observation = screen.observation(tick.capture_ms / 1000)
        plan = None
        if not action or action not in observation.legal or action == "hold":
            status = "abstain" if not action else ("hold" if action == "hold" else "illegal")
            pending = None
        elif any(proposal.get(key) is None for key in
                 ("rosterTargets", "benchCandidates", "boardCandidates")):
            status = "roster_unverified"
            pending = None
        else:
            status = "proposed"
            if pending is not None:
                source, prior, before = pending
                if before["shopSlots"] != hud["shopSlots"]:
                    status = "shop_changed"
                else:
                    plan = prepare_shop_action(prior, proposal, before, hud, boxes,
                                               independent_capture=True)
                    status = plan.get("reason", plan["status"])
            # A changed screen can seed a new intent, never validate the previous one.
            pending = tick.capture_ms, proposal, hud

        elapsed = clock_ns() - start
        if elapsed < 0:
            raise ValueError("nonmonotonic inference clock")
        if tick.ready_ms * 1_000_000 + elapsed >= limit * 1_000_000:
            log["status"] = stale
            pending = None
            continue
        log.update(status=status, action=action)
        if plan and plan["status"] == "planned":
            gesture = plan["gesture"]
            if gesture["executed"] is not False:
                raise RuntimeError("expected dry plan")
            log.update(source_ms=source, target=gesture["target"], repeats=gesture.get("repeats", 1))
            if action.startswith("buy_"):
                log["offer"] = hud["shopSlots"][int(action[4:]) - 1]["id"]
            break
    return trace
