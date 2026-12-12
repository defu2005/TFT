"""Offline runner recovery metrics & state-machine audit evaluator (read-only).

Implements the preregistered offline recovery metrics for Proposal 1 (720f968f,
e3f1e41e, e4319ac2, 565dde70) without modifying ``scripts/window-student.py`` or
touching Live client/dev replay data:
  - Strict monotonic clock checks on ``captureMonotonicSeconds``.
  - Disjoint blocking taxonomy separating voluntary holds, lost view, phase
    blocks, capture blocks, recovery waits, augment choice screens, and
    observation-only frames.
  - Post-augment recovery episode timing from ``panel_resolved`` /
    ``matches_proposal`` -> first home-board planning -> first valid decision ->
    first executed command -> first matching receipt.
  - Eye-label-gated phase-read error accounting: only frames with explicit eye
    labels from the 7 V5 labels are scored for phase errors; unlabeled frames
    are reported strictly as ``eye_unverified`` (never defaulted to right/wrong).
  - Runner-contract false-opening check (``forbidden_frame_dispatch``) and
    diagnostic slices for low gold, free rerolls, board switches, and forbidden
    frames.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
METRICS_SPEC_PATH = REPO_ROOT / "docs" / "handoffs" / "runner-recovery-metrics-v1.json"

V5_EYE_LABELS = frozenset({
    "chuan_bi",
    "bang_loi",
    "giao_tranh",
    "vong_chon_chung",
    "da_loai",
    "man_khac",
    "khong_ro",
})
NON_PLANNING_EYE_LABELS = frozenset({
    "bang_loi",
    "giao_tranh",
    "vong_chon_chung",
    "da_loai",
    "man_khac",
})
CAPTURE_BLOCK_REASONS = frozenset({
    "foreground_unavailable",
    "capture_timeout",
    "capture_unavailable",
    "window_lost",
})
VIEW_BLOCK_REASONS = frozenset({
    "view_unverified",
    "context_resolution_changed",
})
NON_ACTIONABLE_PROPOSALS = frozenset({"", "hold", "abstain"})
AUGMENT_RESOLVED_STATUSES = frozenset({"panel_resolved", "matches_proposal"})


def load_metrics_spec(path: Path | str | None = None) -> tuple[dict[str, Any], str]:
    """Load the frozen metrics specification JSON and return (dict, sha256_lf)."""
    target = Path(path) if path is not None else METRICS_SPEC_PATH
    raw_bytes = target.read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(raw_bytes).hexdigest()
    spec = json.loads(raw_bytes.decode("utf-8"))
    if spec.get("schema") != "tft.runner.recovery_metrics.v1":
        raise ValueError(f"Unexpected metrics spec schema: {spec.get('schema')!r}")
    return spec, digest


def _validate_monotonic_time(event: Mapping[str, Any], index: int, prev_t: float | None) -> float:
    raw = event.get("captureMonotonicSeconds")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw) or raw < 0:
        raise ValueError(f"Event[{index}] has invalid captureMonotonicSeconds: {raw!r}")
    t = float(raw)
    if prev_t is not None and t < prev_t:
        raise ValueError(
            f"Event[{index}] captureMonotonicSeconds went backwards: {t} < {prev_t}"
        )
    return t


def _frame_key(event: Mapping[str, Any], index: int) -> str:
    if "frameKey" in event and event["frameKey"] is not None:
        return str(event["frameKey"])
    if "frame" in event and event["frame"] is not None:
        return str(event["frame"])
    return str(index)


def _is_actionable_decision(decision: Any) -> bool:
    if not isinstance(decision, Mapping):
        return False
    if decision.get("missing"):
        return False
    proposal = str(decision.get("proposal") or "").strip().casefold()
    return proposal not in NON_ACTIONABLE_PROPOSALS


def _is_valid_decision(decision: Any) -> bool:
    if not isinstance(decision, Mapping) or decision.get("missing"):
        return False
    proposal = str(decision.get("proposal") or "").strip().casefold()
    return bool(proposal)


def _is_voluntary_hold(event: Mapping[str, Any]) -> bool:
    if event.get("missing"):
        return False
    recovery = event.get("recovery")
    if isinstance(recovery, Mapping) and recovery.get("status") == "waiting":
        return False
    decision = event.get("decision")
    if not isinstance(decision, Mapping) or decision.get("missing"):
        return False
    proposal = str(decision.get("proposal") or "").strip().casefold()
    return proposal in ("hold", "abstain")


def classify_event_blocking(event: Mapping[str, Any]) -> str:
    """Assign each runner event to exactly one disjoint blocking/status category."""
    missing = event.get("missing")
    planning_blocked = event.get("planningBlocked")
    recovery = event.get("recovery")
    recovery_waiting = isinstance(recovery, Mapping) and recovery.get("status") == "waiting"

    if missing == "observation_only":
        return "observation_only"
    if missing == "augment_choice_screen":
        return "augment_choice_screen"
    if missing == "recovery_waiting" or recovery_waiting:
        return "recovery_waiting"
    if missing in CAPTURE_BLOCK_REASONS:
        return "capture_blocked"
    if missing in VIEW_BLOCK_REASONS or planning_blocked in VIEW_BLOCK_REASONS:
        return "view_unverified"
    if missing == "phase_unverified" or planning_blocked == "phase_unverified":
        return "phase_unverified"
    if missing:
        return "other_missing"
    if _is_voluntary_hold(event):
        return "voluntary_hold"
    return "open_planning"


def _is_forbidden_for_dispatch(event: Mapping[str, Any]) -> bool:
    if event.get("missing"):
        return True
    recovery = event.get("recovery")
    if isinstance(recovery, Mapping) and recovery.get("status") == "waiting":
        return True
    return False


def _matching_receipt(event: Mapping[str, Any], dispatched_frame: Any) -> Mapping[str, Any] | None:
    for key in ("liveReceipt", "pbeReceipt"):
        rec = event.get(key)
        if isinstance(rec, Mapping) and rec.get("actionFrame") == dispatched_frame:
            return rec
    return None


@dataclass
class RecoveryEpisode:
    """One post-augment recovery episode tracked on the monotonic capture clock."""

    episode_index: int
    anchor_frame: Any
    anchor_status: str
    anchor_t_s: float
    first_home_planning_t_s: float | None = None
    first_home_planning_source: str | None = None
    first_valid_decision_t_s: float | None = None
    first_valid_decision_proposal: str | None = None
    first_dispatch_frame: Any = None
    first_dispatch_t_s: float | None = None
    first_receipt_t_s: float | None = None
    first_receipt_confirmed: bool | None = None
    first_receipt_outcome: str | None = None
    voluntary_hold_frames: int = 0
    blocked_frames_before_decision: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        def _delta(end: float | None, start: float | None) -> float | None:
            if end is None or start is None:
                return None
            return round(end - start, 6)

        return {
            "episode_index": self.episode_index,
            "anchor_frame": self.anchor_frame,
            "anchor_status": self.anchor_status,
            "anchor_t_s": self.anchor_t_s,
            "first_home_planning_t_s": self.first_home_planning_t_s,
            "first_home_planning_source": self.first_home_planning_source,
            "first_valid_decision_t_s": self.first_valid_decision_t_s,
            "first_valid_decision_proposal": self.first_valid_decision_proposal,
            "first_dispatch_frame": self.first_dispatch_frame,
            "first_dispatch_t_s": self.first_dispatch_t_s,
            "first_receipt_t_s": self.first_receipt_t_s,
            "first_receipt_confirmed": self.first_receipt_confirmed,
            "first_receipt_outcome": self.first_receipt_outcome,
            "t_from_anchor_to_home_planning_s": _delta(
                self.first_home_planning_t_s, self.anchor_t_s
            ),
            "t_to_valid_decision_s": _delta(
                self.first_valid_decision_t_s, self.first_home_planning_t_s
            ),
            "t_to_first_dispatch_s": _delta(
                self.first_dispatch_t_s, self.first_home_planning_t_s
            ),
            "t_to_first_receipt_s": _delta(
                self.first_receipt_t_s, self.first_home_planning_t_s
            ),
            "voluntary_hold_frames": self.voluntary_hold_frames,
            "blocked_frames_before_decision": dict(sorted(self.blocked_frames_before_decision.items())),
        }


def evaluate_recovery_stream(
    events: Sequence[Mapping[str, Any]],
    *,
    dataset_kind: str = "synthetic",
    eye_labels: Mapping[str, str] | None = None,
    manifest_sha256: str | None = None,
    spec_path: Path | str | None = None,
) -> dict[str, Any]:
    """Compute offline recovery, blocking, and false-opening metrics for one stream."""
    if dataset_kind not in ("synthetic", "dev_replay"):
        raise ValueError(f"Unsupported dataset_kind: {dataset_kind!r}")
    if dataset_kind == "dev_replay" and not manifest_sha256:
        raise ValueError("dev_replay evaluation requires a locked manifest_sha256")

    _, spec_sha256 = load_metrics_spec(spec_path)
    labels: dict[str, str] = {}
    if eye_labels is not None:
        for k, v in eye_labels.items():
            if v not in V5_EYE_LABELS:
                raise ValueError(f"Invalid eye label {v!r} for frame {k!r}; allowed={sorted(V5_EYE_LABELS)}")
            labels[str(k)] = v

    blocking_counts: dict[str, int] = {
        "open_planning": 0,
        "voluntary_hold": 0,
        "view_unverified": 0,
        "phase_unverified": 0,
        "capture_blocked": 0,
        "recovery_waiting": 0,
        "augment_choice_screen": 0,
        "observation_only": 0,
        "other_missing": 0,
    }
    diagnostic_slices = {
        "low_gold_frames": 0,
        "free_reroll_frames": 0,
        "board_switch_frames": 0,
        "forbidden_frames": 0,
    }
    eye_accounting = {
        "eye_labeled_frames": 0,
        "eye_unverified_frames": 0,
        "eye_unverified_phase_blocks": 0,
        "eye_unverified_decisions": 0,
        "eye_unclear_frames": 0,
        "phase_false_blocks": 0,
        "phase_false_open_decisions": 0,
        "phase_false_open_dispatches": 0,
    }
    forbidden_frame_dispatches = 0

    episodes: list[RecoveryEpisode] = []
    active_ep: RecoveryEpisode | None = None
    prev_t: float | None = None

    # Track per-round control state: round_id -> {"saw_block": bool, "saw_valid_decision": bool}
    round_control: dict[str, dict[str, bool]] = {}

    for idx, event in enumerate(events):
        t = _validate_monotonic_time(event, idx, prev_t)
        prev_t = t
        fkey = _frame_key(event, idx)
        frame_id = event.get("frame", idx)
        category = classify_event_blocking(event)
        blocking_counts[category] += 1

        # Diagnostic slices.
        hud = event.get("hud")
        if isinstance(hud, Mapping) and hud.get("hudDetected") is True:
            gold = hud.get("gold")
            reroll_price = hud.get("rerollPrice")
            if reroll_price == 0:
                diagnostic_slices["free_reroll_frames"] += 1
            if type(gold) is int and gold < 2 and reroll_price != 0:
                diagnostic_slices["low_gold_frames"] += 1
        if category == "view_unverified":
            diagnostic_slices["board_switch_frames"] += 1
        if _is_forbidden_for_dispatch(event):
            diagnostic_slices["forbidden_frames"] += 1

        # Runner-contract forbidden dispatch check (independent of eye labels).
        executed = event.get("executed") is True
        if executed and _is_forbidden_for_dispatch(event):
            forbidden_frame_dispatches += 1

        # Eye-label-gated phase error & false-opening accounting.
        decision = event.get("decision")
        has_valid_decision = (not event.get("missing")) and _is_valid_decision(decision)
        has_actionable_decision = (not event.get("missing")) and _is_actionable_decision(decision)
        eye = labels.get(fkey)
        if eye is None:
            eye_accounting["eye_unverified_frames"] += 1
            if category == "phase_unverified":
                eye_accounting["eye_unverified_phase_blocks"] += 1
            if has_valid_decision:
                eye_accounting["eye_unverified_decisions"] += 1
        else:
            eye_accounting["eye_labeled_frames"] += 1
            if eye == "khong_ro":
                eye_accounting["eye_unclear_frames"] += 1
            elif eye == "chuan_bi":
                if category == "phase_unverified":
                    eye_accounting["phase_false_blocks"] += 1
            elif eye in NON_PLANNING_EYE_LABELS:
                if has_actionable_decision:
                    eye_accounting["phase_false_open_decisions"] += 1
                if executed:
                    eye_accounting["phase_false_open_dispatches"] += 1

        # Round-level lost-control tracking (excludes voluntary holds).
        round_key = (
            f"round:{event['roundId']}"
            if event.get("roundId") is not None
            else (f"episode:{active_ep.episode_index}" if active_ep is not None else None)
        )
        if round_key is not None:
            rstate = round_control.setdefault(
                round_key, {"saw_block": False, "saw_valid_decision": False}
            )
            if category in ("phase_unverified", "view_unverified", "recovery_waiting", "capture_blocked"):
                rstate["saw_block"] = True
            if has_valid_decision:
                rstate["saw_valid_decision"] = True

        # Start a new post-augment recovery episode when augmentOutcome resolves.
        aug_outcome = event.get("augmentOutcome")
        if (
            isinstance(aug_outcome, Mapping)
            and aug_outcome.get("status") in AUGMENT_RESOLVED_STATUSES
        ):
            active_ep = RecoveryEpisode(
                episode_index=len(episodes),
                anchor_frame=frame_id,
                anchor_status=str(aug_outcome["status"]),
                anchor_t_s=t,
            )
            episodes.append(active_ep)
            # Ensure episode key exists if no explicit roundId is attached.
            if event.get("roundId") is None:
                round_control.setdefault(
                    f"episode:{active_ep.episode_index}",
                    {"saw_block": False, "saw_valid_decision": False},
                )
            continue

        if active_ep is None:
            continue

        # 1. Detect first home-board planning frame after augment panel resolves.
        if active_ep.first_home_planning_t_s is None:
            runner_home_planning = category in ("open_planning", "voluntary_hold")
            eye_home_planning = (
                eye == "chuan_bi"
                and category not in ("view_unverified", "capture_blocked", "augment_choice_screen")
            )
            if runner_home_planning:
                active_ep.first_home_planning_t_s = t
                active_ep.first_home_planning_source = "runner_verified"
            elif eye_home_planning:
                active_ep.first_home_planning_t_s = t
                active_ep.first_home_planning_source = "eye_labeled_chuan_bi"

        # 2. Record blocking categories before the first valid decision.
        if active_ep.first_valid_decision_t_s is None:
            if has_valid_decision and active_ep.first_home_planning_t_s is not None:
                active_ep.first_valid_decision_t_s = t
                active_ep.first_valid_decision_proposal = str(decision.get("proposal"))
                if category == "voluntary_hold":
                    active_ep.voluntary_hold_frames += 1
            elif category not in ("open_planning", "voluntary_hold"):
                active_ep.blocked_frames_before_decision[category] = (
                    active_ep.blocked_frames_before_decision.get(category, 0) + 1
                )
        elif category == "voluntary_hold":
            active_ep.voluntary_hold_frames += 1

        # 3. Record first executed command after home planning.
        if (
            active_ep.first_home_planning_t_s is not None
            and active_ep.first_dispatch_t_s is None
            and executed
            and not _is_forbidden_for_dispatch(event)
        ):
            active_ep.first_dispatch_frame = frame_id
            active_ep.first_dispatch_t_s = t

        # 4. Record first matching receipt for that dispatched command.
        if (
            active_ep.first_dispatch_t_s is not None
            and active_ep.first_receipt_t_s is None
        ):
            rec = _matching_receipt(event, active_ep.first_dispatch_frame)
            if rec is not None:
                active_ep.first_receipt_t_s = t
                active_ep.first_receipt_confirmed = bool(rec.get("confirmed"))
                active_ep.first_receipt_outcome = (
                    str(rec["outcome"]) if rec.get("outcome") is not None else None
                )

    rounds_lost_control = sum(
        1
        for rstate in round_control.values()
        if rstate["saw_block"] and not rstate["saw_valid_decision"]
    )
    ep_dicts = [ep.to_dict() for ep in episodes]
    decision_latencies = [
        d["t_to_valid_decision_s"]
        for d in ep_dicts
        if d["t_to_valid_decision_s"] is not None
    ]
    receipt_latencies = [
        d["t_to_first_receipt_s"]
        for d in ep_dicts
        if d["t_to_first_receipt_s"] is not None
    ]

    return {
        "schema": "tft.runner.recovery_report.v1",
        "metrics_spec_sha256": spec_sha256,
        "dataset_kind": dataset_kind,
        "manifest_sha256": manifest_sha256,
        "event_count": len(events),
        "blocking_counts": blocking_counts,
        "diagnostic_slices": diagnostic_slices,
        "eye_accounting": eye_accounting,
        "false_openings": {
            "forbidden_frame_dispatches": forbidden_frame_dispatches,
            "phase_false_open_decisions": eye_accounting["phase_false_open_decisions"],
            "phase_false_open_dispatches": eye_accounting["phase_false_open_dispatches"],
            "phase_false_blocks": eye_accounting["phase_false_blocks"],
        },
        "rounds_lost_control": rounds_lost_control,
        "episode_count": len(ep_dicts),
        "episodes_recovered_decision": len(decision_latencies),
        "episodes_recovered_receipt": len(receipt_latencies),
        "max_t_to_valid_decision_s": max(decision_latencies) if decision_latencies else None,
        "max_t_to_first_receipt_s": max(receipt_latencies) if receipt_latencies else None,
        "episodes": ep_dicts,
    }
