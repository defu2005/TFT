"""Offline runner recovery metrics & state-machine audit evaluator (v3, read-only).

Implements Proposal 1 offline recovery metrics v3 (565dde70, 95d716e7, e9f1c94b,
e921ce18, ae9a9f0a, 99aa2396, ed921166) while preserving both frozen baseline
specs ``docs/handoffs/runner-recovery-metrics-v1.json`` (99532fca...) and
``docs/handoffs/runner-recovery-metrics-v2.json`` (eb4ff186...) untouched.
Does NOT modify ``scripts/window-student.py`` or touch Live / dev replay data.

Key v3 guarantees (building on v2 and addressing Codex e921ce18 + Claude 99aa2396):
  1. Unified blocking predicate including ``planningBlocked``: frames with
     ``planningBlocked`` (e.g. receipt-only frames in ``window-student.py:1232-1238``)
     NEVER open ``runner.home_planning_t_s``, NEVER satisfy ``runner`` or
     ``verified`` decisions/dispatches, and flag any injected ``executed=True``
     as ``forbidden_frame_dispatches`` — while still matching receipts for prior
     dispatched actions and keeping eye-observed ``chuan_bi`` timing separate.
  2. Strict explicit-frame and per-row uniqueness contract:
     - Every event MUST supply an explicit non-negative integer ``frame`` (never
       ``bool``, never inferred from list index) and frames MUST be unique within
       a single run/row.
     - Single-stream ``evaluate_recovery_stream`` rejects multi-row mixing and
       cross-row ``<row>:<line>`` label keys.
     - Multi-row ``evaluate_recovery_rows`` splits strictly by explicit positive
       integer ``row`` with per-row mappings so two rows sharing the same
       ``frame`` number can NEVER merge onto a single label key.
     - Mapping multiple distinct frames onto one label key raises ``ValueError``
       (never double-counts eye evidence).
     - ``key_alignment`` always partitions all events:
       ``matched_events + unmatched_events == event_count`` (even when
       ``eye_labels`` is empty) and separates ``matched_events`` from
       ``matched_unique_label_keys``.
  3. Receipt separation & round-coverage clarity:
     - Separates ``received_receipt`` (first matching receipt regardless of
       ``confirmed in {True, False, None}``) from ``confirmed_receipt``
       (``confirmed is True`` only) at both runner and eye-verified layers.
     - Explicitly flags ``all_events_have_round_id`` and ``round_control_complete``
       so absent ``roundId`` is never mistaken for proof of zero lost rounds.
  4. Preserves Claude's ``khong_ro`` condition (e9f1c94b item 6, reaffirmed in
     99aa2396): ``khong_ro`` stays strictly in ``eye_unverified_total`` and NEVER
     counts as false open, forbidden phase error, or verified planning.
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
METRICS_SPEC_V3_PATH = REPO_ROOT / "docs" / "handoffs" / "runner-recovery-metrics-v3.json"
METRICS_SPEC_PATH = METRICS_SPEC_V3_PATH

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
VALID_AUGMENT_SOURCES = frozenset({
    "augment_teacher_cache",
    "augment_visible_fallback",
})
AUGMENT_TARGET_RE = re.compile(r"^augment:[123]$")
INPUT_CONTRACT = METRICS_SPEC_V3_PATH.with_name("runner-recovery-input-contract-v1.json")
INPUT_CONTRACT_SHA256 = "86fd4ce6a965e8ca37fe99c409988d0b726b12598263e0c4abf670d97af9e8f4"
FORMULA_SUPPLEMENT = METRICS_SPEC_V3_PATH.with_name("runner-recovery-formula-supplement-v1.json")
FORMULA_SHA256 = "5e53bb057731c9b58c3492c92db65e464a0387b8b2027912583c33494ba147cb"
DEV_LABEL_KEY_RE = re.compile(r"([1-9][0-9]*):(0|[1-9][0-9]*)", re.ASCII)
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
AUGMENT_RESOLVED_STATUSES = frozenset({"panel_resolved", "matches_proposal"})


def sha256_lf_file(path: Path | str) -> str:
    """Return lowercase hex SHA-256 of a file after CRLF -> LF normalization."""
    raw = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def _input_contract_hash() -> str:
    raw = INPUT_CONTRACT.read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != INPUT_CONTRACT_SHA256:
        raise ValueError("Recovery input contract SHA-256 mismatch")
    if json.loads(raw)["keys"]["row_line_fullmatch_ascii"] != DEV_LABEL_KEY_RE.pattern:
        raise ValueError("Input contract and label key parser disagree")
    return digest


def _formula_hash(spec: Mapping[str, Any], spec_digest: str) -> str | None:
    """Bind the two corrections only to the frozen v3 specification."""
    if spec["schema"] != "tft.runner.recovery_metrics.v3":
        return None
    raw = FORMULA_SUPPLEMENT.read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != FORMULA_SHA256:
        raise ValueError("Recovery formula supplement SHA-256 mismatch")
    frozen = json.loads(raw)["frozen_sha256_lf"]
    if frozen["docs/handoffs/runner-recovery-metrics-v3.json"] != spec_digest:
        raise ValueError("Recovery formula supplement requires frozen v3")
    return digest


def load_metrics_spec(path: Path | str | None = None) -> tuple[dict[str, Any], str]:
    """Load the frozen v3 (or explicit v1/v2) metrics specification JSON and return (dict, sha256_lf)."""
    target = Path(path) if path is not None else METRICS_SPEC_V3_PATH
    raw_bytes = target.read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(raw_bytes).hexdigest()
    spec = json.loads(raw_bytes.decode("utf-8"))
    if spec.get("schema") not in (
        "tft.runner.recovery_metrics.v1",
        "tft.runner.recovery_metrics.v2",
        "tft.runner.recovery_metrics.v3",
    ):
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


def _validate_explicit_frame(event: Mapping[str, Any], index: int) -> int:
    if "frame" not in event:
        raise ValueError(f"Event[{index}] is missing required explicit integer 'frame'")
    raw = event["frame"]
    if type(raw) is not int or raw < 0:
        raise ValueError(
            f"Event[{index}] 'frame' must be a non-negative int (not bool/str/None), got {type(raw).__name__}: {raw!r}"
        )
    return raw


def _validate_positive_row(value: Any, *, context: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{context} must be a positive int (not bool), got {type(value).__name__}: {value!r}")
    return value


def _validate_confirmed(receipt: Mapping[str, Any], index: int) -> bool | None:
    action = receipt.get("actionFrame")
    if action is not None and (type(action) is not int or action < 0):
        raise ValueError(f"Event[{index}] receipt actionFrame must be a nonnegative integer or null")
    if "confirmed" not in receipt or receipt["confirmed"] is None:
        return None
    val = receipt["confirmed"]
    if type(val) is not bool:
        raise ValueError(
            f"Event[{index}] receipt 'confirmed' must be bool or None, got {type(val).__name__}: {val!r}"
        )
    return val


def _planning_blocked_reason(event: Mapping[str, Any]) -> str | None:
    raw = event.get("planningBlocked")
    if raw is None:
        return None
    if type(raw) is not str:
        raise ValueError(f"planningBlocked must be str or None, got {type(raw).__name__}: {raw!r}")
    cleaned = raw.strip()
    return cleaned if cleaned else None


def _is_recovery_waiting(event: Mapping[str, Any]) -> bool:
    if event.get("missing") == "recovery_waiting":
        return True
    recovery = event.get("recovery")
    return isinstance(recovery, Mapping) and recovery.get("status") == "waiting"


def _runner_allows_planning_decision(event: Mapping[str, Any]) -> bool:
    """Shared runner-open predicate across milestones, round counts, and forbidden dispatch."""
    return (
        (not event.get("missing"))
        and (not _is_recovery_waiting(event))
        and (_planning_blocked_reason(event) is None)
    )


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
    if (
        event.get("missing") != "augment_choice_screen"
        or _is_recovery_waiting(event)
        or _planning_blocked_reason(event) is not None
    ):
        return False
    if event.get("decisionSource") not in VALID_AUGMENT_SOURCES:
        return False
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
    if eye_label is not None and eye_label != "khong_ro" and eye_label != "bang_loi":
        return False
    return True


def classify_event_blocking(event: Mapping[str, Any]) -> str:
    """Assign each runner event to exactly one disjoint blocking/status category."""
    missing = event.get("missing")
    planning_blocked = _planning_blocked_reason(event)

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
    if planning_blocked is not None:
        return "other_planning_blocked"

    proposal = _decision_proposal(event)
    if proposal == "hold":
        return "voluntary_hold"
    if proposal == "abstain" or (
        isinstance(event.get("decision"), Mapping) and not event["decision"].get("missing") and proposal is None
    ):
        return "abstain"
    return "open_planning"


def _matching_receipt(event: Mapping[str, Any], dispatched_frame: int | None) -> Mapping[str, Any] | None:
    if dispatched_frame is None:
        return None
    for key in ("liveReceipt", "pbeReceipt"):
        rec = event.get(key)
        if (isinstance(rec, Mapping) and type(rec.get("actionFrame")) is int
                and rec["actionFrame"] == dispatched_frame):
            return rec
    return None


@dataclass
class RecoveryEpisode:
    """One post-augment recovery episode with separated runner vs eye-verified milestones."""

    episode_index: int
    anchor_frame: int
    anchor_status: str
    anchor_t_s: float
    # Runner-self milestones (require runner_open == True).
    runner_home_planning_t_s: float | None = None
    runner_first_decision_t_s: float | None = None
    runner_first_decision_proposal: str | None = None
    runner_first_decision_eye_status: str | None = None
    runner_first_dispatch_frame: int | None = None
    runner_first_dispatch_t_s: float | None = None
    runner_first_receipt_t_s: float | None = None
    runner_first_receipt_confirmed: bool | None = None
    runner_first_receipt_outcome: str | None = None
    # Eye-verified milestones (require eye_label == "chuan_bi").
    eye_verified_home_planning_t_s: float | None = None
    verified_valid_decision_t_s: float | None = None
    verified_valid_decision_proposal: str | None = None
    verified_first_dispatch_frame: int | None = None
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
                "first_receipt_received": self.runner_first_receipt_t_s is not None,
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
                "first_receipt_received": self.verified_first_receipt_t_s is not None,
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


def _parse_frame_key_int(raw_key: int | str) -> int:
    if type(raw_key) is int and raw_key >= 0:
        return raw_key
    if type(raw_key) is str and raw_key.isdigit():
        return int(raw_key)
    raise ValueError(
        f"frame_to_label_key keys must be non-negative int frames, got {type(raw_key).__name__}: {raw_key!r}"
    )


def _check_label_key_row_match(label_key: str, stream_row: int | None, *, require_row_line: bool) -> None:
    if not isinstance(label_key, str) or not label_key or label_key.strip() != label_key:
        raise ValueError("Invalid or padded label key")
    m = DEV_LABEL_KEY_RE.fullmatch(label_key)
    if (require_row_line or ":" in label_key) and not m:
        raise ValueError(f"Label key must match '<row>:<line>', got {label_key!r}")
    if m and stream_row is not None and int(m.group(1)) != stream_row:
        raise ValueError(
            f"Cross-row label key {label_key!r} does not match stream row {stream_row}"
        )


def _normalize_frame_to_label_map(
    frame_to_label_key: Mapping[int | str, str],
    *,
    stream_row: int | None,
    require_row_line: bool,
) -> dict[int, str]:
    normalized: dict[int, str] = {}
    seen_targets: dict[str, int] = {}
    for rk, lk in frame_to_label_key.items():
        frame_int = _parse_frame_key_int(rk)
        if type(lk) is not str or not lk.strip():
            raise ValueError(f"Invalid label key target for frame {frame_int}: {lk!r}")
        lk_str = lk
        _check_label_key_row_match(lk_str, stream_row, require_row_line=require_row_line)
        if frame_int in normalized:
            raise ValueError(f"Duplicate frame key {frame_int} in frame_to_label_key")
        if lk_str in seen_targets:
            raise ValueError(
                f"Multiple frames ({seen_targets[lk_str]}, {frame_int}) map to the same label key {lk_str!r}"
            )
        normalized[frame_int] = lk_str
        seen_targets[lk_str] = frame_int
    return normalized


def _resolve_stream_row(
    events: Sequence[Mapping[str, Any]], explicit_row: int | None, *,
    require_row: bool, labels: Mapping[str, str] | None,
    frame_map: Mapping[int | str, str] | None,
) -> int | None:
    validated_explicit = (
        _validate_positive_row(explicit_row, context="row")
        if explicit_row is not None
        else None
    )
    event_rows: set[int] = set()
    missing_row_in_events = False
    for idx, event in enumerate(events):
        if "row" in event and event["row"] is not None:
            event_rows.add(_validate_positive_row(event["row"], context=f"Event[{idx}].row"))
        else:
            missing_row_in_events = True

    if len(event_rows) > 1:
        raise ValueError(
            f"Multi-row stream detected in evaluate_recovery_stream (rows={sorted(event_rows)}); "
            "split per row using evaluate_recovery_rows before mapping"
        )
    if event_rows and missing_row_in_events:
        raise ValueError("Mixed events with and without 'row' in a single stream")
    if event_rows:
        single_event_row = next(iter(event_rows))
        if validated_explicit is not None and validated_explicit != single_event_row:
            raise ValueError(
                f"Explicit row={validated_explicit} disagrees with event row={single_event_row}"
            )
        return single_event_row
    if validated_explicit is not None:
        return validated_explicit
    if require_row:
        raise ValueError("dev_replay requires an explicit positive source row")
    # A synthetic single-row fixture can omit its row, but all structured
    # keys across the three input channels must refer to one row.
    inferred = None
    for keys in (labels or {}, (frame_map or {}).values(), (e.get("frameKey") for e in events)):
        for key in keys:
            match = DEV_LABEL_KEY_RE.fullmatch(key) if isinstance(key, str) else None
            if match:
                prefix = int(match.group(1))
                if inferred is not None and inferred != prefix:
                    raise ValueError("Cross-row label key in a synthetic stream")
                inferred = prefix
    return inferred


def _eye_status_for_decision(eye: str | None) -> str:
    if eye is None:
        return "eye_unverified"
    if eye == "khong_ro":
        return "eye_unclear_khong_ro"
    if eye == "chuan_bi":
        return "eye_verified_chuan_bi"
    return "eye_contradicted_non_planning"


def _verify_manifest_if_dev(
    dataset_kind: str,
    manifest_path: Path | str | None,
    expected_manifest_sha256: str | None,
) -> str | None:
    if dataset_kind != "dev_replay":
        return None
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
    return actual_sha


def evaluate_recovery_stream(
    events: Sequence[Mapping[str, Any]],
    *,
    dataset_kind: str = "synthetic",
    row: int | None = None,
    eye_labels: Mapping[str, str] | None = None,
    frame_to_label_key: Mapping[int | str, str] | None = None,
    manifest_path: Path | str | None = None,
    expected_manifest_sha256: str | None = None,
    spec_path: Path | str | None = None,
) -> dict[str, Any]:
    """Compute v3 offline recovery, blocking, coverage, and false-opening metrics for one run/row."""
    if dataset_kind not in ("synthetic", "dev_replay"):
        raise ValueError(f"Unsupported dataset_kind: {dataset_kind!r}")

    verified_manifest_sha = _verify_manifest_if_dev(
        dataset_kind, manifest_path, expected_manifest_sha256
    )
    if dataset_kind == "dev_replay" and frame_to_label_key is None:
        raise ValueError(
            "dev_replay requires explicit frame_to_label_key separating runner frame from row:line label key"
        )

    stream_row = _resolve_stream_row(
        events, row, require_row=dataset_kind == "dev_replay",
        labels=eye_labels, frame_map=frame_to_label_key,
    )
    spec, spec_sha256 = load_metrics_spec(spec_path)
    input_contract_sha256 = _input_contract_hash()
    supplement = _formula_hash(spec, spec_sha256)
    require_row_line = dataset_kind == "dev_replay"

    labels: dict[str, str] = {}
    if eye_labels is not None:
        for k, v in eye_labels.items():
            key_str = str(k)
            _check_label_key_row_match(key_str, stream_row, require_row_line=require_row_line)
            if v not in V5_EYE_LABELS:
                raise ValueError(
                    f"Invalid eye label {v!r} for key {key_str!r}; allowed={sorted(V5_EYE_LABELS)}"
                )
            labels[key_str] = v

    normalized_frame_map: dict[int, str] | None = None
    if frame_to_label_key is not None:
        normalized_frame_map = _normalize_frame_to_label_map(
            frame_to_label_key,
            stream_row=stream_row,
            require_row_line=require_row_line,
        )

    blocking_counts: dict[str, int] = {
        "open_planning": 0,
        "voluntary_hold": 0,
        "abstain": 0,
        "view_unverified": 0,
        "phase_unverified": 0,
        "other_planning_blocked": 0,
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
        "planning_blocked_frames": 0,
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

    seen_runner_frames: set[int] = set()
    used_label_keys: dict[str, int] = {}
    matched_label_keys: set[str] = set()
    matched_events = 0
    unmatched_events = 0
    frames_missing_round_id = 0
    legacy_board_switches = 0
    verified_observation_only_frames = 0

    episodes: list[RecoveryEpisode] = []
    active_ep: RecoveryEpisode | None = None
    prev_t: float | None = None

    # Explicit roundId tracking ONLY (never conflated with episodes).
    rounds: dict[str, dict[str, Any]] = {}

    for idx, event in enumerate(events):
        t = _validate_monotonic_time(event, idx, prev_t)
        prev_t = t

        frame_id = _validate_explicit_frame(event, idx)
        if frame_id in seen_runner_frames:
            raise ValueError(
                f"Duplicate runner frame {frame_id} at Event[{idx}] in single-run stream"
            )
        seen_runner_frames.add(frame_id)

        # Resolve explicit label key (no index fallback, no many-to-one key reuse).
        raw_fk = event.get("frameKey")
        if raw_fk is not None:
            _check_label_key_row_match(raw_fk, stream_row, require_row_line=require_row_line)
        if normalized_frame_map is not None:
            lkey = normalized_frame_map.get(frame_id)
            if raw_fk is not None and lkey is not None and raw_fk != lkey:
                raise ValueError(f"Event[{idx}] frameKey conflicts with explicit map")
        else:
            lkey = raw_fk if raw_fk is not None else str(frame_id)

        if lkey is not None:
            if lkey in used_label_keys:
                raise ValueError(
                    f"Multiple runner frames ({used_label_keys[lkey]}, {frame_id}) reuse label key {lkey!r}"
                )
            used_label_keys[lkey] = frame_id

        eye: str | None = None
        if lkey is not None and lkey in labels:
            eye = labels[lkey]
            matched_label_keys.add(lkey)
            matched_events += 1
        else:
            unmatched_events += 1

        category = classify_event_blocking(event)
        blocking_counts[category] += 1

        planning_blocked = _planning_blocked_reason(event)
        if planning_blocked is not None:
            diagnostic_slices["planning_blocked_frames"] += 1

        runner_open = _runner_allows_planning_decision(event)
        proposal = _decision_proposal(event)
        has_any_runner_decision = runner_open and (proposal is not None)
        has_valid_runner_decision = has_any_runner_decision and (proposal != "abstain")
        has_actionable_decision = has_valid_runner_decision and (proposal != "hold")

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
        # A dropped capture or recovery wait can mask the view reason in the
        # primary category. The diagnostic is a union, not a second category.
        if category == "view_unverified":
            legacy_board_switches += 1
        if event.get("missing") in VIEW_BLOCK_REASONS or planning_blocked in VIEW_BLOCK_REASONS:
            diagnostic_slices["board_switch_frames"] += 1
        if not runner_open:
            diagnostic_slices["forbidden_frames"] += 1

        # Dispatch classification (gesture + source + context aware, unified runner_open).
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

        # Eye-label accounting (Claude's condition: khong_ro stays strictly eye_unverified).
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

        # Strict receipt confirmed type check on ANY present receipt.
        for rec_key in ("liveReceipt", "pbeReceipt"):
            rec_obj = event.get(rec_key)
            if isinstance(rec_obj, Mapping):
                _validate_confirmed(rec_obj, idx)

        # Round-level tracking (explicit roundId ONLY, unified runner_open).
        observing = event.get("missing") == "observation_only"
        if eye == "chuan_bi" and observing:
            verified_observation_only_frames += 1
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
                    "legacy_block_or_abstain": False,
                    "verified_block_or_abstain": False,
                    "eligible_planning": False,
                    "eligible_block_or_abstain": False,
                    "saw_verified_valid_decision": False,
                    "saw_runner_valid_decision": False,
                },
            )
            if eye == "chuan_bi":
                rstate["saw_eye_chuan_bi"] = True
                blocked = not runner_open or category == "abstain"
                rstate["verified_block_or_abstain"] |= blocked
                if not observing:
                    rstate["eligible_planning"] = True
                    rstate["eligible_block_or_abstain"] |= blocked
            elif eye in NON_PLANNING_EYE_LABELS:
                rstate["saw_eye_non_planning"] = True
            if runner_open:
                rstate["saw_runner_open"] = True
            if category in (
                "phase_unverified",
                "view_unverified",
                "other_planning_blocked",
                "recovery_waiting",
                "capture_blocked",
                "abstain",
            ):
                # Preserve the old six-category, any-phase rule for comparison.
                rstate["legacy_block_or_abstain"] = True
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

        # 1a. Runner home-planning opening (requires runner_open -> blocked by planningBlocked).
        if active_ep.runner_home_planning_t_s is None and runner_open:
            active_ep.runner_home_planning_t_s = t

        # 1b. Eye-verified home-planning opening (kept separate from runner_open / phase blocks).
        if (
            active_ep.eye_verified_home_planning_t_s is None
            and eye == "chuan_bi"
            and category not in ("view_unverified", "capture_blocked", "augment_choice_screen")
        ):
            active_ep.eye_verified_home_planning_t_s = t

        # 2a. Runner first decision (requires runner_open & non-abstain).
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

        # 3a. Runner first planning dispatch (requires runner_open, excludes forbidden & augment).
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

        # 3b. Eye-verified first planning dispatch (requires runner_open AND eye == chuan_bi).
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

        # 4a. Runner receipt matching runner_first_dispatch_frame (allowed on planningBlocked frames!).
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

        # 4b. Eye-verified receipt matching verified_first_dispatch_frame (allowed on planningBlocked frames!).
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

    # Round-level summaries (explicit denominator & coverage flags).
    verified_planning_rounds = 0
    rounds_lost_control = 0
    legacy_rounds_lost = 0
    control_eligible_rounds = 0
    control_eligible_rounds_lost = 0
    non_planning_rounds = 0
    rounds_eye_unverified_open = 0
    rounds_eye_unverified_blocked_only = 0

    for rstate in rounds.values():
        if rstate["saw_eye_chuan_bi"]:
            verified_planning_rounds += 1
            control_eligible_rounds += int(rstate["eligible_planning"])
            if not rstate["saw_verified_valid_decision"]:
                legacy_rounds_lost += int(rstate["legacy_block_or_abstain"])
                rounds_lost_control += int(rstate["verified_block_or_abstain"])
                control_eligible_rounds_lost += int(rstate["eligible_block_or_abstain"])
        elif rstate["saw_eye_non_planning"] and not rstate["saw_runner_open"]:
            non_planning_rounds += 1
        elif rstate["saw_runner_open"]:
            rounds_eye_unverified_open += 1
        else:
            rounds_eye_unverified_blocked_only += 1

    extra_round_counts = {}
    formula_metadata = {}
    if supplement:
        extra_round_counts = {
            "verified_observation_only_frames": verified_observation_only_frames,
            "observation_only_rounds": verified_planning_rounds - control_eligible_rounds,
            "control_eligible_rounds": control_eligible_rounds,
            "control_eligible_rounds_lost": control_eligible_rounds_lost,
        }
        formula_metadata = {
            "formula_supplement_sha256": supplement,
            "legacy_v3": {"rounds_lost_control": legacy_rounds_lost,
                          "board_switch_frames": legacy_board_switches},
        }
    else:
        # Explicit historical v1/v2 inputs keep the pre-supplement report.
        diagnostic_slices["board_switch_frames"] = legacy_board_switches
        rounds_lost_control = legacy_rounds_lost

    unmatched_eye_label_keys = len(set(labels) - matched_label_keys)
    ep_dicts = [ep.to_dict() for ep in episodes]

    runner_decision_latencies = [
        d["runner"]["t_to_first_decision_s"]
        for d in ep_dicts
        if d["runner"]["t_to_first_decision_s"] is not None
    ]
    runner_received_receipt_latencies = [
        d["runner"]["t_to_first_receipt_s"]
        for d in ep_dicts
        if d["runner"]["first_receipt_received"] and d["runner"]["t_to_first_receipt_s"] is not None
    ]
    runner_confirmed_receipt_latencies = [
        d["runner"]["t_to_first_receipt_s"]
        for d in ep_dicts
        if d["runner"]["first_receipt_confirmed"] is True and d["runner"]["t_to_first_receipt_s"] is not None
    ]

    verified_decision_latencies = [
        d["verified"]["t_to_valid_decision_s"]
        for d in ep_dicts
        if d["verified"]["t_to_valid_decision_s"] is not None
    ]
    verified_received_receipt_latencies = [
        d["verified"]["t_to_first_receipt_s"]
        for d in ep_dicts
        if d["verified"]["first_receipt_received"] and d["verified"]["t_to_first_receipt_s"] is not None
    ]
    verified_confirmed_receipt_latencies = [
        d["verified"]["t_to_first_receipt_s"]
        for d in ep_dicts
        if d["verified"]["first_receipt_confirmed"] is True and d["verified"]["t_to_first_receipt_s"] is not None
    ]

    all_events_have_round_id = frames_missing_round_id == 0
    round_control_complete = (
        all_events_have_round_id
        and rounds_eye_unverified_open == 0
        and rounds_eye_unverified_blocked_only == 0
    )

    return {
        "schema": "tft.runner.recovery_report.v3",
        **formula_metadata,
        "metrics_spec_sha256": spec_sha256,
        "input_contract_sha256": input_contract_sha256,
        "dataset_kind": dataset_kind,
        "row": stream_row,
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
            **extra_round_counts,
            "rounds_lost_control": rounds_lost_control,
            "non_planning_rounds": non_planning_rounds,
            "rounds_eye_unverified_open": rounds_eye_unverified_open,
            "rounds_eye_unverified_blocked_only": rounds_eye_unverified_blocked_only,
            "frames_missing_round_id": frames_missing_round_id,
            "all_events_have_round_id": all_events_have_round_id,
            "round_control_complete": round_control_complete,
        },
        "key_alignment": {
            "row": stream_row,
            "event_count": len(events),
            "matched_events": matched_events,
            "matched_unique_label_keys": len(matched_label_keys),
            "unmatched_events": unmatched_events,
            "unmatched_eye_label_keys": unmatched_eye_label_keys,
        },
        "rounds_lost_control": rounds_lost_control,
        "episode_count": len(ep_dicts),
        "episodes_runner_decided": len(runner_decision_latencies),
        "episodes_runner_received_receipt": len(runner_received_receipt_latencies),
        "episodes_runner_confirmed_receipt": len(runner_confirmed_receipt_latencies),
        "episodes_verified_recovered_decision": len(verified_decision_latencies),
        "episodes_verified_received_receipt": len(verified_received_receipt_latencies),
        "episodes_verified_confirmed_receipt": len(verified_confirmed_receipt_latencies),
        "max_verified_t_to_valid_decision_s": (
            max(verified_decision_latencies) if verified_decision_latencies else None
        ),
        "max_verified_t_to_first_received_receipt_s": (
            max(verified_received_receipt_latencies) if verified_received_receipt_latencies else None
        ),
        "max_verified_t_to_first_confirmed_receipt_s": (
            max(verified_confirmed_receipt_latencies) if verified_confirmed_receipt_latencies else None
        ),
        "episodes": ep_dicts,
    }


def evaluate_recovery_rows(
    events: Sequence[Mapping[str, Any]],
    *,
    dataset_kind: str = "synthetic",
    eye_labels: Mapping[str, str] | None = None,
    frame_to_label_key_by_row: Mapping[int, Mapping[int | str, str]] | None = None,
    manifest_path: Path | str | None = None,
    expected_manifest_sha256: str | None = None,
    spec_path: Path | str | None = None,
) -> dict[str, Any]:
    """Split a multi-row event sequence strictly by explicit positive int ``row`` before mapping.

    Guarantees Claude's clarification (99aa2396): two distinct rows sharing the same
    runner ``frame`` number are evaluated independently per row and can never collapse
    onto one label key. Flat (non-per-row) frame mappings are rejected.
    """
    if dataset_kind not in ("synthetic", "dev_replay"):
        raise ValueError(f"Unsupported dataset_kind: {dataset_kind!r}")

    verified_manifest_sha = _verify_manifest_if_dev(
        dataset_kind, manifest_path, expected_manifest_sha256
    )
    spec, spec_sha256 = load_metrics_spec(spec_path)
    input_contract_sha256 = _input_contract_hash()
    supplement = _formula_hash(spec, spec_sha256)

    # Group events strictly by explicit positive int row (preserving order within each row).
    grouped_events: dict[int, list[Mapping[str, Any]]] = {}
    row_order: list[int] = []
    for idx, event in enumerate(events):
        if "row" not in event or event["row"] is None:
            raise ValueError(f"Event[{idx}] is missing explicit positive integer 'row' for multi-row evaluation")
        r_id = _validate_positive_row(event["row"], context=f"Event[{idx}].row")
        if r_id not in grouped_events:
            grouped_events[r_id] = []
            row_order.append(r_id)
        grouped_events[r_id].append(event)

    # Validate per-row mapping structure (reject flat {frame: label_key} dicts).
    per_row_maps: dict[int, Mapping[int | str, str]] = {}
    if frame_to_label_key_by_row is not None:
        if not isinstance(frame_to_label_key_by_row, Mapping):
            raise ValueError("frame_to_label_key_by_row must be a mapping of row -> {frame: label_key}")
        for raw_row, inner in frame_to_label_key_by_row.items():
            r_id = _validate_positive_row(raw_row, context="frame_to_label_key_by_row key")
            if not isinstance(inner, Mapping):
                raise ValueError(
                    f"frame_to_label_key_by_row[{r_id}] must be a per-row mapping, not flat {type(inner).__name__}"
                )
            per_row_maps[r_id] = _normalize_frame_to_label_map(
                inner, stream_row=r_id, require_row_line=True,
            )
    elif dataset_kind == "dev_replay":
        raise ValueError("dev_replay requires explicit per-row frame_to_label_key_by_row")

    # Partition eye_labels strictly by <row>:<line> prefix.
    labels_by_row: dict[int, dict[str, str]] = {}
    if eye_labels is not None:
        for k, v in eye_labels.items():
            key_str = str(k)
            m = DEV_LABEL_KEY_RE.fullmatch(key_str)
            if not m:
                raise ValueError(
                    f"Multi-row eye_labels key must match '<row>:<line>', got {key_str!r}"
                )
            r_id = int(m.group(1))
            if r_id <= 0:
                raise ValueError(f"Multi-row eye_labels row prefix must be positive, got {key_str!r}")
            if v not in V5_EYE_LABELS:
                raise ValueError(f"Invalid eye label {v!r} for key {key_str!r}")
            labels_by_row.setdefault(r_id, {})[key_str] = v

    # Reject any global collision across rows (cannot occur with valid <row>:<line>, defense in depth).
    by_row: dict[str, dict[str, Any]] = {}
    for r_id in row_order:
        row_map = per_row_maps.get(r_id)
        if frame_to_label_key_by_row is not None and row_map is None:
            row_map = {}
        by_row[str(r_id)] = evaluate_recovery_stream(
            grouped_events[r_id],
            dataset_kind=dataset_kind,
            row=r_id,
            eye_labels=labels_by_row.get(r_id, {}),
            frame_to_label_key=row_map,
            manifest_path=manifest_path,
            expected_manifest_sha256=expected_manifest_sha256,
            spec_path=spec_path,
        )

    unassigned_eye_label_keys = sum(
        len(lbls) for r_id, lbls in labels_by_row.items() if r_id not in grouped_events
    )

    return {
        "schema": "tft.runner.recovery_rows_report.v3",
        **({"formula_supplement_sha256": supplement} if supplement else {}),
        "metrics_spec_sha256": spec_sha256,
        "input_contract_sha256": input_contract_sha256,
        "dataset_kind": dataset_kind,
        "manifest_sha256": verified_manifest_sha,
        "row_order": row_order,
        "rows_evaluated": len(row_order),
        "unassigned_eye_label_keys": unassigned_eye_label_keys,
        "by_row": by_row,
    }
