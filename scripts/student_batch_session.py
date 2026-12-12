"""Offline session for a Student purchase projection. No mouse or client access.

An issue is a proposed step only. Receipts come from the caller, never from the
changed pixels themselves. Do not start a replacement while a step is unresolved.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import runner_batch_offline as runner
from student_batch_intent import _inventory, propose_batch, to_intent


@dataclass(frozen=True)
class Observation:
    capture_ms: int
    round_id: str
    home: bool | None
    phase: str | None
    hud: dict | None
    verified: dict | None

    def frame(self):
        verified = self.verified if isinstance(self.verified, dict) else {}
        roster_ok = _inventory(verified) is not None
        free = verified.get("verifiedEmptyBenchSlots") if roster_ok else None
        return runner.Frame(self.capture_ms, self.round_id, self.phase, self.home, self.hud,
                            tuple(sorted(free)) if free is not None else None, roster_ok)

    def project(self, weights, owned=None):
        return propose_batch(weights, hud=self.hud, verified=self.verified, home=self.home,
                             phase=self.phase, owned=owned)


@dataclass(frozen=True)
class Session:
    state: runner.State
    targets: frozenset
    economy: tuple
    anchor_ms: int
    free_at_issue: tuple | None = None


def _economy(hud):
    return (hud["gold"], hud["level"], hud["xp"]["current"], hud["xp"]["needed"],
            hud.get("hp"), hud["xpPrice"], hud.get("rerollPrice"))


def start(weights, observation, *, intent_id, owned=None):
    if type(observation.capture_ms) is not int or observation.capture_ms < 0:
        raise ValueError("capture_ms")
    projection = observation.project(weights, owned)
    intent = to_intent(projection, intent_id=intent_id, round_id=observation.round_id, runner=runner)
    state = runner.new_state(intent, observation.frame())
    return Session(state, frozenset(observation.verified["rosterTargets"]),
                   _economy(observation.hud), observation.capture_ms)


def _stop(session, frame, reason):
    # Discard a speculative issue/confirmation from the pure dispatcher. Retain
    # the last actual pending step so delayed receipts cannot restart the batch.
    state = session.state
    step = state.pending.step if state.pending else None
    entry = dict(capture_ms=frame.capture_ms, status="cancel", reason=reason, action=None,
                 step=step, rx=[], executed=False)
    closed = replace(state, closed=reason, trace=state.trace + (entry,), last_ms=frame.capture_ms)
    return replace(session, state=closed), runner.Decision("cancel", None, step, reason)


def feed(session, weights, observation, *, now_ms, receipts=()):
    """Accept one fresh observation. A confirmation can never also issue the next step."""
    frame = observation.frame()
    state = session.state
    receipts = tuple(receipts)
    if type(now_ms) is not int or type(frame.capture_ms) is not int:
        raise ValueError("timestamp")
    if not state.closed and frame.capture_ms > state.last_ms:
        if not 0 <= now_ms-frame.capture_ms <= 250:
            return _stop(session, frame, "refresh_expired")
        if state.pending is None and frame.capture_ms-session.anchor_ms >= runner.RECEIPT_TIMEOUT_MS:
            return _stop(session, frame, "intent_expired")
        if any(type(r) is runner.Receipt and type(r.received_ms) is int and r.received_ms > now_ms
               for r in receipts):
            return _stop(session, frame, "future_receipt")

    candidate, event = runner.advance(state, frame, receipts)
    if event.status == "issue":
        if _economy(frame.hud) != session.economy:
            return _stop(session, frame, "economy_changed")
        if not frame.roster_verified or frozenset(observation.verified["rosterTargets"]) != session.targets:
            return _stop(session, frame, "roster_changed")
        # Re-score from current visible features, never reuse the initial forecast as permission.
        fresh = observation.project(weights)["steps"]
        step = state.intent.steps[state.next_index]
        if not fresh or (fresh[0]["action"], fresh[0]["price"], fresh[0]["unit"]) != (
                step.action, step.price, step.offer_id):
            return _stop(session, frame, "proposal_changed")
        session = replace(session, free_at_issue=frame.bench_free)
    elif event.status in ("confirmed", "done", "stop") and state.pending is not None:
        step = state.intent.steps[state.pending.step]
        if frame.hud.get("set") != 19 or not frame.roster_verified:
            return _stop(session, frame, "confirmation_unverified")
        targets = frozenset(observation.verified["rosterTargets"])
        if step.action in runner.BUY_ACTIONS:
            added = targets - session.targets
            allowed = {f"bench:{slot}" for slot in session.free_at_issue}
            if not session.targets <= targets or len(added) != 1 or not added <= allowed:
                return _stop(session, frame, "bench_landing_unverified")
            if _economy(frame.hud)[1:] != session.economy[1:]:
                return _stop(session, frame, "economy_changed")
        elif targets != session.targets:
            return _stop(session, frame, "roster_changed")
        session = replace(session, targets=targets, economy=_economy(frame.hud),
                          anchor_ms=frame.capture_ms, free_at_issue=None)
    return replace(session, state=candidate), event
