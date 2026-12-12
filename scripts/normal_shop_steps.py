"""Adapt individually verified shop gestures to the pure Student/runner session.

This adapter never dispatches. The window loop owns focus, sampling, action
limits, the mouse and the independent observer of economic transitions.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import time

import numpy as np

import runner_batch_offline as runner
from student_batch_session import Observation, feed, start
from student_batch_intent import _shop


def receipt_can_score(hud):
    """A partial economy read must not enter frame_proposal or authorize a follow-up."""
    return (hud.get("hudDetected") is True and hud.get("set") == 19
            and isinstance(hud.get("xp"), dict) and _shop(hud.get("shopSlots")) is not None)


def _policy_changed(before, after):
    keys = ("set", "resolution", "hudDetected", "gold", "hp", "level", "xp",
            "xpPrice", "rerollPrice", "shopSlots")
    return any(before.get(key) != after.get(key) for key in keys)


def round_token(crop):
    """Require two tall glyphs separated by a short dash before comparing stage pixels."""
    mask = np.asarray(crop.convert("L")) >= 185
    boundaries = np.flatnonzero(np.diff(np.r_[False, mask.any(axis=0), False]))
    intervals = boundaries.reshape(-1, 2)
    height = max(5, crop.height//4)
    for start, end in intervals[1:-1]:
        rows = np.flatnonzero(mask[:, start:end].any(axis=1))
        if rows[-1]-rows[0]+1 > max(2, height//2):
            continue
        left = np.flatnonzero(mask[:, :start].any(axis=1))
        right = np.flatnonzero(mask[:, end:].any(axis=1))
        if (min(left[-1]-left[0]+1, right[-1]-right[0]+1) >= height
                and max(left[0], right[0]) < rows[0] <= rows[-1] < min(left[-1], right[-1])):
            return hashlib.sha256(mask.tobytes()).hexdigest()
    return None


def _ms(seconds):
    return int(seconds*1000)


@dataclass(frozen=True)
class Continuation:
    sequence: str
    step: int
    frame: int
    observation: Observation
    action: str


class NormalShopSteps:
    def __init__(self, model):
        self.model = model
        self.resume = None
        self.session = self.receipt = self.issued = None

    def reset(self):
        self.resume = self.session = self.receipt = self.issued = None

    @staticmethod
    def _reject(observer, plan, reason):
        observer.pending = observer.pending_baseline = observer.previous = None
        observer.last_plan = None
        plan.pop("gesture", None)
        plan.update(status="replan", reason=reason)

    def prepare(self, record, observer, captured, checked, stage, refreshed_stage):
        """Bound every Normal gesture to one physical transaction, even on legacy weights."""
        plan = record["shopPlan"]
        gesture = plan["gesture"]
        continuation, self.resume = self.resume, None
        if gesture["action"] not in ("buy", "buy-xp"):
            return
        if self.session is not None:
            self._reject(observer, plan, "unresolved_shop_step")
            return
        requested = gesture.pop("repeats", 1)
        observer.pending_repeats = 1
        if gesture["action"] == "buy-xp":
            plan["xpClicksRequested"] = requested
        if stage != refreshed_stage:
            self._reject(observer, plan, "round_changed")
            return
        decision, hud, index = record["decision"], record["hud"], record["frame"]
        current = Observation(_ms(captured), stage, True, runner.PHASE_OK, hud, decision)
        sequence, ordinal = f"shop-{index}", 1
        if continuation is not None and index == continuation.frame+1:
            previous = continuation.observation
            if (continuation.action != decision.get("proposal") or previous.round_id != stage
                    or _policy_changed(previous.hud, hud) or previous.verified != decision):
                self._reject(observer, plan, "sequence_context_changed")
                return
            sequence, ordinal, current = continuation.sequence, continuation.step+1, previous
        if (not stage or checked is None or self.model["w"].shape[0] != 14
                or (gesture["action"] == "buy" and "verifiedEmptyBenchSlots" not in decision)):
            # The normal two-frame observer still gates this isolated step.
            if ordinal > 1:
                self._reject(observer, plan, "sequence_observation_missing")
            else:
                plan["sequenceDisabled"] = "unverified_stage_or_inputs"
            return
        refreshed = Observation(_ms(checked), stage, True, runner.PHASE_OK, hud, decision)
        projection = current.project(self.model)
        if not projection["steps"]:
            if ordinal > 1:
                self._reject(observer, plan, projection["reason"])
            else:
                plan["sequenceDisabled"] = projection["reason"]
            return
        # One-step intents for buys when ownership is unknown. Continue only
        # from the post-purchase inventory, never an invented copy count.
        session = start(self.model, current, intent_id=f"{sequence}-{ordinal}")
        session, event = feed(session, self.model, refreshed, now_ms=_ms(time.perf_counter()))
        if event.status != "issue" or event.action != decision["proposal"]:
            self._reject(observer, plan, event.reason)
            return
        expected = "control:xp" if event.action == "level" else "shop:"+event.action[4:]
        if gesture.get("target") != expected or (event.action == "level" and requested != len(projection["steps"])):
            self._reject(observer, plan, "sequence_target_changed")
            return
        self.session = session
        self.issued = dict(id=sequence, step=ordinal, action=event.action, frame=index)
        record["shopSequence"] = dict(self.issued, status="planned", projected=len(projection["steps"]))

    def dispatched(self, record, now):
        if self.session is None:
            return
        info = self.issued
        gesture = record["shopPlan"]["gesture"]
        if not gesture.get("executed"):
            self.reset()
            record["shopSequence"].update(status="unverified", reason="dispatch_unverified")
            return
        intent = self.session.state.intent
        # The pure dispatcher proposes a step at the verification timestamp.
        # Windows spends time settling and releasing the button. Start the
        # outcome budget at dispatch completion, as the window loop does.
        sent_ms = _ms(now)
        state = self.session.state
        pending = replace(state.pending, issued_ms=sent_ms)
        self.session = replace(self.session, state=replace(state, pending=pending, last_ms=sent_ms))
        slot = int(info["action"][4:]) if info["action"].startswith("buy_") else None
        self.receipt = runner.Receipt(intent.intent_id, intent.round_id, 0, info["action"], slot, "ok", sent_ms)
        record["shopSequence"]["status"] = "sent"

    def observe(self, record, observer, outcome, stage, captured, decision):
        """The economic receipt and the follow-up authorization are separate evidence."""
        # ShopObserver.feed stores even a receipt-only observation as its previous
        # decision. Do not let that implicit cache bypass a failed continuation.
        observer.previous = None
        if self.session is None:
            return
        info, session, receipt = self.issued, self.session, self.receipt
        self.reset()
        result = record["shopSequence"] = dict(info, status="stopped", hudVerified=False)
        if outcome.get("plannedAt") != info["frame"] or outcome.get("status") != "matches_proposal":
            result["reason"] = outcome.get("reason") or outcome.get("status")
            return
        if stage != session.state.intent.round_id:
            result["reason"] = "round_changed"
            return
        if receipt is None or not decision or record.get("planningBlocked"):
            result["reason"] = "confirmation_unverified"
            return
        seen = Observation(_ms(captured), stage, True, runner.PHASE_OK, record["hud"], decision)
        updated, event = feed(session, self.model, seen, receipts=[receipt], now_ms=_ms(time.perf_counter()))
        if event.status not in ("confirmed", "done", "stop"):
            result["reason"] = event.reason
            return
        result.update(status="confirmed", hudVerified=True)
        after = decision.get("proposal", "")
        if info["action"] == "level":
            if (updated.state.closed is not None or after != "level"
                    or decision.get("xpClicks") != len(updated.state.intent.steps)-updated.state.next_index):
                return
        elif (not after.startswith("buy_") or not decision.get("verifiedEmptyBenchSlots")
              or info["step"] >= runner.SHOP_SLOTS):
            return
        # The receipt may be the first of two agreeing observations. The next
        # tick still requires the ordinary final refresh, policy and HUD checks.
        self.resume = Continuation(info["id"], info["step"], record["frame"], seen, after)
        observer.previous = (record["frame"], seen.hud, decision)
        result["nextProposal"] = after
