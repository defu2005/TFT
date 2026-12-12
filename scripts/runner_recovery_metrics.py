"""Offline runner recovery metrics & state-machine audit evaluator (v2, read-only).

Implements Proposal 1 offline recovery metrics v2 (565dde70, aa892c90, 95d716e7,
13725896, e9f1c94b, 32078842, 7d8329f2) while preserving the frozen v1 spec
``docs/handoffs/runner-recovery-metrics-v1.json`` untouched as a baseline.
Does NOT modify ``scripts/window-student.py`` or touch Live / dev replay data.

Key v2 guarantees addressing Codex's four counterexample groups (95d716e7) and
Claude's ``khong_ro`` condition (e9f1c94b):
  1. Gesture- and context-aware dispatch classification: valid augment picks on
     ``augment_choice_screen`` (``augmentPlan`` choose ``augment:[123]`` from
     ``augment_teacher_cache`` or ``augment_visible_fallback`` with no
     conflicting shop/field/loot plan and compatible eye label) are separated as
     ``valid_augment_dispatches`` instead of false openings, while wrong buys or
     dispatches on ``augment_choice_screen`` / ``bang_loi`` remain flagged.
  2. Strict separation between runner self-opened milestones and eye-verified
     recovery milestones; decisions under ``recovery.status == "waiting"``,
     ``missing``, ``abstain``, or non-planning eye labels NEVER count as
     verified recovery; ``rounds_lost_control`` counts only distinct explicit
     ``roundId`` values with verified planning opportunity (``chuan_bi``) and
     zero verified valid decisions, never conflating episodes with rounds and
     reporting missing ``roundId`` / unverified rounds separately in coverage.
  3. Strict separation of ``hold`` (``voluntary_hold``, preserves round control)
     from ``abstain`` (``abstain``, does not clear lost control).
  4. Strict data contracts: ``confirmed`` must be ``bool`` or ``None`` (missing
     stays ``None``, strings like ``"false"`` raise ``ValueError``);
     ``dev_replay`` requires a real manifest file whose LF SHA-256 matches
     ``expected_manifest_sha256`` and an explicit ``frame_to_label_key`` map
     separating runner ``frame`` IDs from video ``row:line`` eye-label keys,
     reporting unmatched frames and label keys explicitly.
  5. Claude's ``khong_ro`` condition: frames labeled ``khong_ro`` belong strictly
     to the eye-unverified group (alongside unlabeled frames) and are NEVER
     counted as false openings, forbidden phase errors, or verified planning.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
METRICS_SPEC_V1_PATH = REPO_ROOT / "docs" / "handoffs" / "runner-recovery-metrics-v1.json"
METRICS_SPEC_V2_PATH = REPO_ROOT / "docs" / "handoffs" / "runner-recovery-metrics-v2.json"
METRICS_SPEC_PATH = METRICS_SPEC_V2_PATH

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
NON_AUGMENT_NON_PLANNING_EYE_LABELS = frozenset({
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
VALID_AUGMENT_SOURCES = frozenset({
    "augment_teacher_cache",
    "augment_visible_fallback",
})
AUGMENT_TARGET_RE = re.compile(r"^augment:[123]$")
DEV_LABEL_KEY_RE = re.compile(r"^\d+:\d+$")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
AUGMENT_RESOLVED_STATUSES = frozenset({"panel_resolved", "matches_proposal"})


def sha256_lf_file(path: Path | str) -> str:
    """Return lowercase hex SHA-256 of a file after CRLF -> LF normalization."""
    raw = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def load_metrics_spec(path: Path | str | None = None) -> tuple[dict[str, Any], str]:
    """Load the frozen v2 (or explicit) metrics specification JSON and return (dict, sha256_lf)."""
    target = Path(path) if path is not None else METRICS_SPEC_V2_PATH
    raw_bytes = target.read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(raw_bytes).hexdigest()
    spec = json.loads(raw_bytes.decode("utf-8"))
    if spec.get("schema") not in ("tft.runner.recovery_metrics.v1", "tft.runner.recovery_metrics.v2"):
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


def _validate_confirmed(receipt: Mapping[str, Any], index: int) -> bool | None:
    if "confirmed" not in receipt or receipt["confirmed"] is None:
        return None
    val = receipt["confirmed"]
    if type(val) is not bool:
        raise ValueError(
            f"Event[{index}] receipt 'confirmed' must be bool or None, got {type(val).__name__}: {val!r}"
        )
    return val


def _is_recovery_waiting(event: Mapping[str, Any]) -> bool:
    if event.get("missing") == "recovery_waiting":
        return True
    recovery = event.get("recovery")
    return isinstance(recovery, Mapping) and recovery.get("status") == "waiting"


def _runner_allows_planning_decision(event: Mapping[str, Any]) -> bool:
    return (not event.get("missing")) and (not _is_recovery_waiting(event))


def _decision_proposal(event: Mapping[str, Any]) -> str | None:
    decision = event.get("decision")
    if not isinstance(decision, Mapping) or decision.get("missing"):
        return None
    raw = decision.get("proposal")
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError(f"decision.proposal must be str or None, got {type(raw).__name__}")
    cleaned = raw.strip().casefold()
    return cleaned if cleaned else None


def _is_valid_augment_dispatch(event: Mapping[str, Any], eye_label: str | None) -> bool:
    """Return True iff executed dispatch is a verified augment-menu pick matching window-student.py."""
    if event.get("executed") is not True:
        return False
    if event.get("missing") != "augment_choice_screen" or _is_recovery_waiting(event):
        return False
    if event.get("decisionSource") not in VALID_AUGMENT_SOURCES:
        return False
    # Conflicting non-augment planned actions disqualify augment exemption.
    for other_key in ("shopPlan", "fieldPlan", "lootPlan"):
        other = event.get(other_key)
        if isinstance(other, Mapping) and other.get("status") == "planned":
            return False
    aug_plan = event.get("augmentPlan")
    if not isinstance(aug_plan, Mapping) or aug_plan.get("status") != "planned":
        return False
    gesture = aug_plan.get("gesture")
    if not isinstance(gesture, Mapping):
        return False
    if gesture.get("action") != "choose":
        return False
    target = gesture.get("target")
    if not isinstance(target, str) or not AUGMENT_TARGET_RE.match(target):
        return False
    # Eye label, if verified, must be bang_loi (never chuan_bi or non-augment combat/carousel/etc.).
    if eye_label is not None and eye_label != "khong_ro" and eye_label != "bang_loi":
        return False
    return True


def classify_event_blocking(event: Mapping[str, Any]) -> str:
    """Assign each runner event to exactly one disjoint blocking/status category."""
    missing = event.get("missing")
    planning_blocked = event.get("planningBlocked")

    if missing == "observation_only":
        return "observation_only"
    if _is_recovery_waiting(event):
        return "recovery_waiting"
    if missing == "augment_choice_screen":
        return "augment_choice_screen"
    if missing in CAPTURE_BLOCK_REASONS:
        return "capture_blocked"
    if missing in VIEW_BLOCK_REASONS or planning_blocked in VIEW_BLOCK_REASONS:
        return "view_unverified"
    if missing == "phase_unverified" or planning_blocked == "phase_unverified":
        return "phase_unverified"
    if missing:
        return "other_missing"

    proposal = _decision_proposal(event)
    if proposal == "hold":
        return "voluntary_hold"
    if proposal == "abstain" or (
        isinstance(event.get("decision"), Mapping) and not event["decision"].get("missing") and proposal is None
    ):
        return "abstain"
    return "open_planning"


def _matching_receipt(event: Mapping[str, Any], dispatched_frame: Any) -> Mapping[str, Any] | None:
    if dispatched_frame is None:
        return None
    for key in ("liveReceipt", "pbeReceipt"):
        rec = event.get(key)
        if isinstance(rec, Mapping) and rec.get("actionFrame") == dispatched_frame:
            return rec
    return None


@dataclass
class RecoveryEpisode:
    """One post-augment recovery episode with separated runner vs eye-verified milestones."""

    episode_index: int
    anchor_frame: Any
    anchor_status: str
    anchor_t_s: float
    # Runner-self milestones (no missing & not recovery_waiting, independent of eye confirmation).
    runner_home_planning_t_s: float | None = None
    runner_first_decision_t_s: float | None = None
    runner_first_decision_proposal: str | None = None
    runner_first_decision_eye_status: str | None = None
    runner_first_dispatch_frame: Any = None
    runner_first_dispatch_t_s: float | None = None
    runner_first_receipt_t_s: float | None = None
    runner_first_receipt_confirmed: bool | None = None
    runner_first_receipt_outcome: str | None = None
    # Eye-verified milestones (require eye_label == "chuan_bi").
    eye_verified_home_planning_t_s: float | None = None
    verified_valid_decision_t_s: float | None = None
    verified_valid_decision_proposal: str | None = None
    verified_first_dispatch_frame: Any = None
    verified_first_dispatch_t_s: float | None = None
    verified_first_receipt_t_s: float | None = None
    verified_first_receipt_confirmed: bool | None = None
    verified_first_receipt_outcome: str | None = None
    # Diagnostics
    voluntary_hold_frames: int = 0
    abstain_frames: int = 0
    blocked_frames_before_runner_decision: dict[str, int] = field(default_factory=dict)
    blocked_frames_before_verified_decision: dict[str, int] = field(default_factory=dict)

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
            "runner": {
                "home_planning_t_s": self.runner_home_planning_t_s,
                "first_decision_t_s": self.runner_first_decision_t_s,
                "first_decision_proposal": self.runner_first_decision_proposal,
                "first_decision_eye_status": self.runner_first_decision_eye_status,
                "first_dispatch_frame": self.runner_first_dispatch_frame,
                "first_dispatch_t_s": self.runner_first_dispatch_t_s,
                "first_receipt_t_s": self.runner_first_receipt_t_s,
                "first_receipt_confirmed": self.runner_first_receipt_confirmed,
                "first_receipt_outcome": self.runner_first_receipt_outcome,
                "t_from_anchor_to_home_planning_s": _delta(
                    self.runner_home_planning_t_s, self.anchor_t_s
                ),
                "t_to_first_decision_s": _delta(
                    self.runner_first_decision_t_s, self.runner_home_planning_t_s
                ),
                "t_to_first_dispatch_s": _delta(
                    self.runner_first_dispatch_t_s, self.runner_home_planning_t_s
                ),
                "t_to_first_receipt_s": _delta(
                    self.runner_first_receipt_t_s, self.runner_home_planning_t_s
                ),
                "blocked_frames_before_decision": dict(
                    sorted(self.blocked_frames_before_runner_decision.items())
                ),
            },
            "verified": {
                "home_planning_t_s": self.eye_verified_home_planning_t_s,
                "valid_decision_t_s": self.verified_valid_decision_t_s,
                "valid_decision_proposal": self.verified_valid_decision_proposal,
                "first_dispatch_frame": self.verified_first_dispatch_frame,
                "first_dispatch_t_s": self.verified_first_dispatch_t_s,
                "first_receipt_t_s": self.verified_first_receipt_t_s,
                "first_receipt_confirmed": self.verified_first_receipt_confirmed,
                "first_receipt_outcome": self.verified_first_receipt_outcome,
                "t_from_anchor_to_home_planning_s": _delta(
                    self.eye_verified_home_planning_t_s, self.anchor_t_s
                ),
                "t_to_valid_decision_s": _delta(
                    self.verified_valid_decision_t_s, self.eye_verified_home_planning_t_s
                ),
                "t_to_first_dispatch_s": _delta(
                    self.verified_first_dispatch_t_s, self.eye_verified_home_planning_t_s
                ),
                "t_to_first_receipt_s": _delta(
                    self.verified_first_receipt_t_s, self.eye_verified_home_planning_t_s
                ),
                "blocked_frames_before_decision": dict(
                    sorted(self.blocked_frames_before_verified_decision.items())
                ),
            },
            "voluntary_hold_frames": self.voluntary_hold_frames,
            "abstain_frames": self.abstain_frames,
        }


def _resolve_label_key(
    event: Mapping[str, Any],
    index: int,
    *,
    dataset_kind: str,
    frame_to_label_key: Mapping[str, str] | None,
) -> str | None:
    if frame_to_label_key is not None:
        raw_frame = event.get("frame", index)
        return frame_to_label_key.get(str(raw_frame))
    if dataset_kind == "dev_replay":
        raise ValueError("dev_replay requires explicit frame_to_label_key mapping")
    if "frameKey" in event and event["frameKey"] is not None:
        return str(event["frameKey"])
    if "frame" in event and event["frame"] is not None:
        return str(event["frame"])
    return str(index)


def _eye_status_for_decision(eye: str | None) -> str:
    if eye is None:
        return "eye_unverified"
    if eye == "khong_ro":
        return "eye_unclear_khong_ro"
    if eye == "chuan_bi":
        return "eye_verified_chuan_bi"
    return "eye_contradicted_non_planning"


def evaluate_recovery_stream(
    events: Sequence[Mapping[str, Any]],
    *,
    dataset_kind: str = "synthetic",
    eye_labels: Mapping[str, str] | None = None,
    frame_to_label_key: Mapping[int | str, str] | None = None,
    manifest_path: Path | str | None = None,
    expected_manifest_sha256: str | None = None,
    spec_path: Path | str | None = None,
) -> dict[str, Any]:
    """Compute v2 offline recovery, blocking, coverage, and false-opening metrics."""
    if dataset_kind not in ("synthetic", "dev_replay"):
        raise ValueError(f"Unsupported dataset_kind: {dataset_kind!r}")

    verified_manifest_sha: str | None = None
    if dataset_kind == "dev_replay":
        if manifest_path is None or expected_manifest_sha256 is None:
            raise ValueError(
                "dev_replay requires both manifest_path and expected_manifest_sha256"
            )
        if not isinstance(expected_manifest_sha256, str) or not SHA256_HEX_RE.match(
            expected_manifest_sha256
        ):
            raise ValueError(
                f"expected_manifest_sha256 must be 64 lowercase hex chars, got {expected_manifest_sha256!r}"
            )
        actual_sha = sha256_lf_file(manifest_path)
        if actual_sha != expected_manifest_sha256:
            raise ValueError(
                f"Manifest SHA-256 mismatch: expected={expected_manifest_sha256} actual={actual_sha}"
            )
        verified_manifest_sha = actual_sha
        if frame_to_label_key is None:
            raise ValueError(
                "dev_replay requires explicit frame_to_label_key separating runner frame from row:line label key"
            )

    _, spec_sha256 = load_metrics_spec(spec_path)

    labels: dict[str, str] = {}
    if eye_labels is not None:
        for k, v in eye_labels.items():
            key_str = str(k)
            if dataset_kind == "dev_replay" and not DEV_LABEL_KEY_RE.match(key_str):
                raise ValueError(
                    f"dev_replay eye_labels key must match '<row>:<line>', got {key_str!r}"
                )
            if v not in V5_EYE_LABELS:
                raise ValueError(
                    f"Invalid eye label {v!r} for key {key_str!r}; allowed={sorted(V5_EYE_LABELS)}"
                )
            labels[key_str] = v

    normalized_frame_map: dict[str, str] | None = None
    if frame_to_label_key is not None:
        normalized_frame_map = {}
        for rk, lk in frame_to_label_key.items():
            lk_str = str(lk)
            if dataset_kind == "dev_replay" and not DEV_LABEL_KEY_RE.match(lk_str):
                raise ValueError(
                    f"dev_replay frame_to_label_key target must match '<row>:<line>', got {lk_str!r}"
                )
            normalized_frame_map[str(rk)] = lk_str

    blocking_counts: dict[str, int] = {
        "open_planning": 0,
        "voluntary_hold": 0,
        "abstain": 0,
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
        "blocked_decision_events": 0,
    }
    eye_accounting = {
        "eye_verified_frames": 0,       # labeled and != khong_ro
        "eye_unverified_total": 0,      # unlabeled + khong_ro
        "eye_unlabeled_frames": 0,
        "eye_unclear_khong_ro_frames": 0,
        "eye_unverified_phase_blocks": 0,
        "eye_unverified_decisions": 0,
        "phase_false_blocks": 0,
        "phase_false_open_decisions": 0,
        "phase_false_open_dispatches": 0,
    }
    dispatch_counts = {
        "total_executed": 0,
        "valid_augment_dispatches": 0,
        "forbidden_frame_dispatches": 0,
        "planning_dispatches_runner": 0,
        "planning_dispatches_eye_verified": 0,
    }

    matched_label_keys: set[str] = set()
    unmatched_runner_frames = 0
    seen_runner_frame_ids: set[str] = set()
    duplicate_runner_frame_ids = 0
    frames_missing_round_id = 0

    episodes: list[RecoveryEpisode] = []
    active_ep: RecoveryEpisode | None = None
    prev_t: float | None = None

    # Explicit roundId tracking ONLY (never conflated with episodes).
    rounds: dict[str, dict[str, Any]] = {}

    for idx, event in enumerate(events):
        t = _validate_monotonic_time(event, idx, prev_t)
        prev_t = t

        frame_id = event.get("frame", idx)
        frame_id_str = str(frame_id)
        if frame_id_str in seen_runner_frame_ids:
            duplicate_runner_frame_ids += 1
        seen_runner_frame_ids.add(frame_id_str)

        lkey = _resolve_label_key(
            event, idx, dataset_kind=dataset_kind, frame_to_label_key=normalized_frame_map
        )
        eye: str | None = None
        if lkey is not None and lkey in labels:
            eye = labels[lkey]
            matched_label_keys.add(lkey)
        elif labels:
            unmatched_runner_frames += 1

        category = classify_event_blocking(event)
        blocking_counts[category] += 1

        runner_open = _runner_allows_planning_decision(event)
        proposal = _decision_proposal(event)
        has_any_runner_decision = runner_open and (proposal is not None)
        has_valid_runner_decision = has_any_runner_decision and (proposal != "abstain")
        has_actionable_decision = has_valid_runner_decision and (proposal != "hold")

        # Detect stray non-advisory decision payload inside blocked/recovery_waiting frame.
        if (not runner_open) and (proposal is not None):
            diagnostic_slices["blocked_decision_events"] += 1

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
        if not runner_open:
            diagnostic_slices["forbidden_frames"] += 1

        # Dispatch classification (gesture + source + context aware).
        executed = event.get("executed") is True
        valid_aug_dispatch = _is_valid_augment_dispatch(event, eye)
        forbidden_dispatch = False
        if executed:
            dispatch_counts["total_executed"] += 1
            if valid_aug_dispatch:
                dispatch_counts["valid_augment_dispatches"] += 1
            elif not runner_open:
                forbidden_dispatch = True
                dispatch_counts["forbidden_frame_dispatches"] += 1
            else:
                dispatch_counts["planning_dispatches_runner"] += 1
                if eye == "chuan_bi":
                    dispatch_counts["planning_dispatches_eye_verified"] += 1

        # Eye-label accounting (Claude's condition: khong_ro is strictly unverified!).
        eye_is_unverified = (eye is None) or (eye == "khong_ro")
        if eye_is_unverified:
            eye_accounting["eye_unverified_total"] += 1
            if eye is None:
                eye_accounting["eye_unlabeled_frames"] += 1
            else:
                eye_accounting["eye_unclear_khong_ro_frames"] += 1
            if category == "phase_unverified":
                eye_accounting["eye_unverified_phase_blocks"] += 1
            if has_valid_runner_decision:
                eye_accounting["eye_unverified_decisions"] += 1
        else:
            eye_accounting["eye_verified_frames"] += 1
            if eye == "chuan_bi":
                if category == "phase_unverified":
                    eye_accounting["phase_false_blocks"] += 1
            elif eye in NON_PLANNING_EYE_LABELS:
                if has_actionable_decision:
                    eye_accounting["phase_false_open_decisions"] += 1
                if executed and not (valid_aug_dispatch and eye == "bang_loi"):
                    eye_accounting["phase_false_open_dispatches"] += 1

        # Validate receipt confirmed type on ANY matching/present receipt (strict contract).
        for rec_key in ("liveReceipt", "pbeReceipt"):
            rec_obj = event.get(rec_key)
            if isinstance(rec_obj, Mapping):
                _validate_confirmed(rec_obj, idx)

        # Round-level tracking (explicit roundId ONLY).
        raw_round_id = event.get("roundId")
        if raw_round_id is None or (isinstance(raw_round_id, str) and not raw_round_id.strip()):
            frames_missing_round_id += 1
        else:
            rid = str(raw_round_id)
            rstate = rounds.setdefault(
                rid,
                {
                    "saw_eye_chuan_bi": False,
                    "saw_eye_non_planning": False,
                    "saw_runner_open": False,
                    "saw_block_or_abstain": False,
                    "saw_verified_valid_decision": False,
                    "saw_runner_valid_decision": False,
                },
            )
            if eye == "chuan_bi":
                rstate["saw_eye_chuan_bi"] = True
            elif eye in NON_PLANNING_EYE_LABELS:
                rstate["saw_eye_non_planning"] = True
            if runner_open:
                rstate["saw_runner_open"] = True
            if category in (
                "phase_unverified",
                "view_unverified",
                "recovery_waiting",
                "capture_blocked",
                "abstain",
            ):
                rstate["saw_block_or_abstain"] = True
            if has_valid_runner_decision:
                rstate["saw_runner_valid_decision"] = True
                if eye == "chuan_bi":
                    rstate["saw_verified_valid_decision"] = True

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
            continue

        if active_ep is None:
            continue

        # --- Episode tracking: Runner-self vs Eye-verified milestones ---
        if category == "voluntary_hold":
            active_ep.voluntary_hold_frames += 1
        elif category == "abstain":
            active_ep.abstain_frames += 1

        # 1a. Runner home-planning opening.
        if active_ep.runner_home_planning_t_s is None and runner_open:
            active_ep.runner_home_planning_t_s = t

        # 1b. Eye-verified home-planning opening (requires chuan_bi, never khong_ro/unlabeled).
        if (
            active_ep.eye_verified_home_planning_t_s is None
            and eye == "chuan_bi"
            and category not in ("view_unverified", "capture_blocked", "augment_choice_screen")
        ):
            active_ep.eye_verified_home_planning_t_s = t

        # 2a. Runner first decision (requires runner_open & proposal not abstain; never during waiting).
        if active_ep.runner_first_decision_t_s is None:
            if has_valid_runner_decision and active_ep.runner_home_planning_t_s is not None:
                active_ep.runner_first_decision_t_s = t
                active_ep.runner_first_decision_proposal = proposal
                active_ep.runner_first_decision_eye_status = _eye_status_for_decision(eye)
            elif category not in ("open_planning", "voluntary_hold"):
                active_ep.blocked_frames_before_runner_decision[category] = (
                    active_ep.blocked_frames_before_runner_decision.get(category, 0) + 1
                )

        # 2b. Eye-verified valid decision (requires runner_open, non-abstain, AND eye == chuan_bi).
        if active_ep.verified_valid_decision_t_s is None:
            if (
                has_valid_runner_decision
                and eye == "chuan_bi"
                and active_ep.eye_verified_home_planning_t_s is not None
            ):
                active_ep.verified_valid_decision_t_s = t
                active_ep.verified_valid_decision_proposal = proposal
            elif category not in ("open_planning", "voluntary_hold"):
                active_ep.blocked_frames_before_verified_decision[category] = (
                    active_ep.blocked_frames_before_verified_decision.get(category, 0) + 1
                )

        # 3a. Runner first planning dispatch (excludes forbidden & augment dispatches).
        if (
            active_ep.runner_home_planning_t_s is not None
            and active_ep.runner_first_dispatch_t_s is None
            and executed
            and runner_open
            and (not valid_aug_dispatch)
            and (not forbidden_dispatch)
        ):
            active_ep.runner_first_dispatch_frame = frame_id
            active_ep.runner_first_dispatch_t_s = t

        # 3b. Eye-verified first planning dispatch (requires eye == chuan_bi).
        if (
            active_ep.eye_verified_home_planning_t_s is not None
            and active_ep.verified_first_dispatch_t_s is None
            and executed
            and runner_open
            and eye == "chuan_bi"
            and (not valid_aug_dispatch)
            and (not forbidden_dispatch)
        ):
            active_ep.verified_first_dispatch_frame = frame_id
            active_ep.verified_first_dispatch_t_s = t

        # 4a. Runner receipt matching runner_first_dispatch_frame.
        if (
            active_ep.runner_first_dispatch_t_s is not None
            and active_ep.runner_first_receipt_t_s is None
        ):
            rec = _matching_receipt(event, active_ep.runner_first_dispatch_frame)
            if rec is not None:
                active_ep.runner_first_receipt_t_s = t
                active_ep.runner_first_receipt_confirmed = _validate_confirmed(rec, idx)
                active_ep.runner_first_receipt_outcome = (
                    str(rec["outcome"]) if rec.get("outcome") is not None else None
                )

        # 4b. Eye-verified receipt matching verified_first_dispatch_frame.
        if (
            active_ep.verified_first_dispatch_t_s is not None
            and active_ep.verified_first_receipt_t_s is None
        ):
            rec = _matching_receipt(event, active_ep.verified_first_dispatch_frame)
            if rec is not None:
                active_ep.verified_first_receipt_t_s = t
                active_ep.verified_first_receipt_confirmed = _validate_confirmed(rec, idx)
                active_ep.verified_first_receipt_outcome = (
                    str(rec["outcome"]) if rec.get("outcome") is not None else None
                )

    # Round-level summaries (explicit denominator & coverage separation).
    verified_planning_rounds = 0
    rounds_lost_control = 0
    non_planning_rounds = 0
    rounds_eye_unverified_open = 0
    rounds_eye_unverified_blocked_only = 0

    for rstate in rounds.values():
        if rstate["saw_eye_chuan_bi"]:
            verified_planning_rounds += 1
            if rstate["saw_block_or_abstain"] and not rstate["saw_verified_valid_decision"]:
                rounds_lost_control += 1
        elif rstate["saw_eye_non_planning"] and not rstate["saw_runner_open"]:
            non_planning_rounds += 1
        elif rstate["saw_runner_open"]:
            rounds_eye_unverified_open += 1
        else:
            rounds_eye_unverified_blocked_only += 1

    unmatched_eye_label_keys = len(set(labels) - matched_label_keys)
    ep_dicts = [ep.to_dict() for ep in episodes]
    verified_decision_latencies = [
        d["verified"]["t_to_valid_decision_s"]
        for d in ep_dicts
        if d["verified"]["t_to_valid_decision_s"] is not None
    ]
    verified_receipt_latencies = [
        d["verified"]["t_to_first_receipt_s"]
        for d in ep_dicts
        if d["verified"]["t_to_first_receipt_s"] is not None
    ]
    runner_decision_latencies = [
        d["runner"]["t_to_first_decision_s"]
        for d in ep_dicts
        if d["runner"]["t_to_first_decision_s"] is not None
    ]

    return {
        "schema": "tft.runner.recovery_report.v2",
        "metrics_spec_sha256": spec_sha256,
        "dataset_kind": dataset_kind,
        "manifest_sha256": verified_manifest_sha,
        "event_count": len(events),
        "blocking_counts": blocking_counts,
        "dispatch_counts": dispatch_counts,
        "diagnostic_slices": diagnostic_slices,
        "eye_accounting": eye_accounting,
        "false_openings": {
            "forbidden_frame_dispatches": dispatch_counts["forbidden_frame_dispatches"],
            "phase_false_open_decisions": eye_accounting["phase_false_open_decisions"],
            "phase_false_open_dispatches": eye_accounting["phase_false_open_dispatches"],
            "phase_false_blocks": eye_accounting["phase_false_blocks"],
        },
        "round_summary": {
            "distinct_rounds": len(rounds),
            "verified_planning_rounds": verified_planning_rounds,
            "rounds_lost_control": rounds_lost_control,
            "non_planning_rounds": non_planning_rounds,
            "rounds_eye_unverified_open": rounds_eye_unverified_open,
            "rounds_eye_unverified_blocked_only": rounds_eye_unverified_blocked_only,
            "frames_missing_round_id": frames_missing_round_id,
        },
        "key_alignment": {
            "matched_frames": len(matched_label_keys),
            "unmatched_runner_frames": unmatched_runner_frames,
            "unmatched_eye_label_keys": unmatched_eye_label_keys,
            "duplicate_runner_frame_ids": duplicate_runner_frame_ids,
        },
        "rounds_lost_control": rounds_lost_control,
        "episode_count": len(ep_dicts),
        "episodes_runner_decided": len(runner_decision_latencies),
        "episodes_verified_recovered_decision": len(verified_decision_latencies),
        "episodes_verified_recovered_receipt": len(verified_receipt_latencies),
        "max_verified_t_to_valid_decision_s": (
            max(verified_decision_latencies) if verified_decision_latencies else None
        ),
        "max_verified_t_to_first_receipt_s": (
            max(verified_receipt_latencies) if verified_receipt_latencies else None
        ),
        "episodes": ep_dicts,
    }
