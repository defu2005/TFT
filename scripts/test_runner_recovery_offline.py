"""Offline synthetic state-machine and recovery metric v3 regression tests (Proposal 1).

Tests ONLY synthetic data and frozen metric definitions (no dev replay, no Live,
no edits to ``scripts/window-student.py``; preserves v1 and v2 specs untouched).

Coverage:
  1. Real ``scripts/window-student.py`` recovery primitives imported read-only:
     ``PendingAugment``, ``LiveRecovery``, ``hud_recovery_key``,
     ``PlanningAnchors``, ``PlanningReferences``.
  2. Spec preservation: v1 (``99532fca...``) and v2 (``eb4ff186...``) unchanged,
     v3 pinned by LF SHA-256.
  3. All four Codex v1->v2 counterexample groups (95d716e7) preserved in v3:
     valid augment pick vs wrong buy on ``bang_loi``, pure combat round excluded
     from lost control, ``hold`` vs ``abstain``, strict ``confirmed`` & manifest.
  4. Claude's ``khong_ro`` condition (e9f1c94b item 6, reaffirmed 99aa2396).
  5. All Codex v2->v3 issues & reporting notes (e921ce18):
     (a) ``planningBlocked`` (``phase_unverified`` / ``view_unverified``) blocks
         ``runner.home_planning_t_s``, decisions, dispatches, and flags injected
         dispatches as ``forbidden_frame_dispatches``, while STILL matching prior
         dispatch receipts and preserving eye-observed ``chuan_bi`` timing.
     (b) Explicit non-negative int ``frame`` required (missing/bool/str/dup
         rejected), many-to-one label reuse rejected, and exact partition
         ``matched_events + unmatched_events == event_count`` even when
         ``eye_labels`` is empty.
     (c) Separation of ``received_receipt`` (``confirmed`` in True/False/None)
         from ``confirmed_receipt`` (``confirmed is True`` only), plus explicit
         ``all_events_have_round_id`` / ``round_control_complete`` flags.
  6. Claude's per-row ``frame`` uniqueness clarification (99aa2396):
     two distinct rows sharing the same ``frame`` number are rejected when mixed
     into ``evaluate_recovery_stream``, rejected on flat/cross-row maps, and
     cleanly separated per row via ``evaluate_recovery_rows`` without collapsing
     onto one label key.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

from PIL import Image, ImageDraw
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from runner_recovery_metrics import (  # noqa: E402
    METRICS_SPEC_V1_PATH,
    METRICS_SPEC_V2_PATH,
    METRICS_SPEC_V3_PATH,
    classify_event_blocking,
    evaluate_recovery_rows,
    evaluate_recovery_stream,
    load_metrics_spec,
    sha256_lf_file,
)

_WS_SPEC = importlib.util.spec_from_file_location("window_student_ro", ROOT / "scripts" / "window-student.py")
_WS = importlib.util.module_from_spec(_WS_SPEC)
_WS_SPEC.loader.exec_module(_WS)


def _hud(
    *,
    gold: int = 10,
    level: int = 5,
    xp_current: int = 2,
    reroll_price: int = 2,
    slots: list[dict | None] | None = None,
    detected: bool = True,
) -> dict:
    cards = slots if slots is not None else [{"id": f"unit_{i}", "price": 1} for i in range(5)]
    return {
        "hudDetected": detected,
        "gold": gold,
        "level": level,
        "xp": {"current": xp_current},
        "shopSlots": cards,
        "rerollPrice": reroll_price,
    }


# ---------------------------------------------------------------------------
# 1. Direct read-only unit tests on real scripts/window-student.py primitives
# ---------------------------------------------------------------------------


def test_real_pending_augment_requires_two_consecutive_planning_visible_frames():
    pending = _WS.PendingAugment(index=10, badge=None, deadline=100.0)
    assert pending.observe(None, False) == {"status": "waiting", "plannedAt": 10, "badgeMatched": False}
    assert pending.observe(None, True) == {"status": "waiting", "plannedAt": 10, "badgeMatched": False}
    assert pending.observe(None, False) == {"status": "waiting", "plannedAt": 10, "badgeMatched": False}
    assert pending.observe(None, True) == {"status": "waiting", "plannedAt": 10, "badgeMatched": False}
    assert pending.observe(None, True) == {"status": "panel_resolved", "plannedAt": 10, "badgeMatched": False}


def test_real_live_recovery_handles_low_gold_free_reroll_and_unreadable_flicker():
    base_hud = _hud(gold=0, level=5, xp_current=2, reroll_price=2)
    base_key = _WS.hud_recovery_key(base_hud)
    assert base_key is not None

    rec = _WS.LiveRecovery()
    rec.begin("augment_feedback_timeout", base_key)
    assert rec.observe(base_key) is False
    assert rec.observe(base_key) is False

    flicker_slots = [None] + base_hud["shopSlots"][1:]
    flicker_key = _WS.hud_recovery_key(_hud(gold=0, level=5, xp_current=2, reroll_price=2, slots=flicker_slots))
    assert rec.observe(flicker_key) is False
    assert rec.observe(flicker_key) is False
    assert rec.observe(None) is False

    free_roll_key = _WS.hud_recovery_key(_hud(gold=0, level=5, xp_current=2, reroll_price=0))
    assert rec.observe(free_roll_key) is False
    assert rec.observe(free_roll_key) is True

    rec2 = _WS.LiveRecovery()
    rec2.begin("shop_feedback_timeout", free_roll_key)
    assert rec2.observe(base_key) is False
    assert rec2.observe(base_key) is True


def test_real_planning_references_board_switch_and_view_vs_phase_priority():
    def make_arena(bg_color: tuple[int, int, int], phase_color: tuple[int, int, int]) -> Image.Image:
        img = Image.new("RGB", (64, 64), bg_color)
        draw = ImageDraw.Draw(img)
        draw.rectangle((6, 6, 16, 16), fill=(220, 220, 220))
        draw.rectangle((40, 8, 52, 16), fill=phase_color)
        return img

    arena_a = make_arena((20, 30, 50), (255, 210, 40))
    arena_b = make_arena((60, 25, 45), (255, 210, 40))
    refs = _WS.PlanningReferences([
        _WS.PlanningAnchors(arena_a, (4, 4, 20, 20), (36, 4, 56, 20)),
        _WS.PlanningAnchors(arena_b, (4, 4, 20, 20), (36, 4, 56, 20)),
    ])
    assert refs.check(arena_a) is None
    assert refs.check(arena_b) is None
    assert refs.check(make_arena((60, 25, 45), (30, 30, 30))) == "phase_unverified"
    assert refs.check(make_arena((10, 90, 20), (255, 210, 40))) == "view_unverified"
    assert refs.check(arena_a.resize((32, 32))) == "context_resolution_changed"


# ---------------------------------------------------------------------------
# 2. Spec preservation (v1 and v2 untouched, v3 verified)
# ---------------------------------------------------------------------------


def test_v1_v2_preserved_and_v3_spec_pinned():
    v1_spec, v1_sha = load_metrics_spec(METRICS_SPEC_V1_PATH)
    assert v1_spec["schema"] == "tft.runner.recovery_metrics.v1"
    assert v1_sha == "99532fca37fb52c1986bb11f48163bf61cd24eceefb0b60044b27f6470a7c3a3"

    v2_spec, v2_sha = load_metrics_spec(METRICS_SPEC_V2_PATH)
    assert v2_spec["schema"] == "tft.runner.recovery_metrics.v2"
    assert v2_sha == "eb4ff186b5bdc78c4923446d21b98e387cdda2cc79434d2093d0f11761ce1587"

    v3_spec, v3_sha = load_metrics_spec(METRICS_SPEC_V3_PATH)
    assert v3_spec["schema"] == "tft.runner.recovery_metrics.v3"
    assert v3_spec["baseline_v1_spec_sha256_lf"] == v1_sha
    assert v3_spec["supersedes_spec_sha256_lf"] == v2_sha
    assert v3_sha == "20e643cc1d5e207b9624e06ee3b0ab9563a1de98585647f642248c04a303d465"


# ---------------------------------------------------------------------------
# 3. v3 regression for Codex e921ce18 #1: planningBlocked unified blocking + prior receipt
# ---------------------------------------------------------------------------


def test_v3_planning_blocked_does_not_open_runner_or_allow_dispatch_but_receives_prior_receipt():
    # Case A: panel_resolved at 0.0, planningBlocked=phase_unverified at 0.5 (eye sees chuan_bi),
    # valid decision & dispatch at 1.0, then receipt arrives on a planningBlocked=view_unverified frame at 1.5!
    events = [
        {"frame": 0, "captureMonotonicSeconds": 0.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 0}},
        {"frame": 1, "captureMonotonicSeconds": 0.5, "roundId": "3-2", "planningBlocked": "phase_unverified"},
        {
            "frame": 2,
            "captureMonotonicSeconds": 1.0,
            "roundId": "3-2",
            "hud": _hud(gold=20),
            "decision": {"proposal": "buy_1"},
            "executed": True,
        },
        {
            "frame": 3,
            "captureMonotonicSeconds": 1.5,
            "roundId": "3-2",
            "planningBlocked": "view_unverified",
            "liveReceipt": {"actionFrame": 2, "confirmed": True},
        },
    ]
    eye = {"1": "chuan_bi", "2": "chuan_bi", "3": "chuan_bi"}
    rep = evaluate_recovery_stream(events, dataset_kind="synthetic", eye_labels=eye)
    assert rep["diagnostic_slices"]["planning_blocked_frames"] == 2
    assert rep["false_openings"]["forbidden_frame_dispatches"] == 0
    assert rep["false_openings"]["phase_false_blocks"] == 1  # frame 1

    ep = rep["episodes"][0]
    # Runner did NOT open at 0.5 (planningBlocked); opened at 1.0.
    assert ep["runner"]["home_planning_t_s"] == 1.0
    assert ep["runner"]["first_decision_t_s"] == 1.0
    assert ep["runner"]["first_dispatch_t_s"] == 1.0
    # Prior dispatch receipt STILL matched on planningBlocked frame at 1.5!
    assert ep["runner"]["first_receipt_t_s"] == 1.5
    assert ep["runner"]["first_receipt_received"] is True
    assert ep["runner"]["first_receipt_confirmed"] is True
    # Eye saw chuan_bi at 0.5 (kept separate from runner_open).
    assert ep["verified"]["home_planning_t_s"] == 0.5
    assert ep["verified"]["valid_decision_t_s"] == 1.0
    assert ep["verified"]["t_to_valid_decision_s"] == pytest.approx(0.5)
    assert ep["verified"]["first_receipt_t_s"] == 1.5
    assert ep["verified"]["first_receipt_confirmed"] is True
    assert ep["verified"]["t_to_first_receipt_s"] == pytest.approx(1.0)

    # Case B: Injected proposal + executed=True on planningBlocked frame after chuan_bi MUST be blocked & flagged!
    injected = [
        {"frame": 0, "captureMonotonicSeconds": 0.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 0}},
        {"frame": 1, "captureMonotonicSeconds": 0.5, "roundId": "3-2", "planningBlocked": "phase_unverified"},
        {
            "frame": 2,
            "captureMonotonicSeconds": 1.0,
            "roundId": "3-2",
            "planningBlocked": "view_unverified",
            "decision": {"proposal": "buy_1"},
            "executed": True,
        },
    ]
    rep_inj = evaluate_recovery_stream(injected, dataset_kind="synthetic", eye_labels={"1": "chuan_bi", "2": "chuan_bi"})
    assert rep_inj["false_openings"]["forbidden_frame_dispatches"] == 1
    assert rep_inj["diagnostic_slices"]["blocked_decision_events"] == 1
    assert rep_inj["episodes"][0]["runner"]["home_planning_t_s"] is None
    assert rep_inj["episodes"][0]["runner"]["first_decision_t_s"] is None
    assert rep_inj["episodes"][0]["verified"]["valid_decision_t_s"] is None
    assert rep_inj["episodes"][0]["verified"]["first_dispatch_t_s"] is None
    assert rep_inj["round_summary"]["rounds_lost_control"] == 1


# ---------------------------------------------------------------------------
# 4. v3 regression for Codex e921ce18 #2: explicit unique frame, no key reuse, empty labels partition
# ---------------------------------------------------------------------------


def test_v3_explicit_unique_frame_no_label_reuse_and_empty_labels_partition():
    # Missing frame -> ValueError (never falls back to event index).
    with pytest.raises(ValueError, match="missing required explicit integer 'frame'"):
        evaluate_recovery_stream(
            [{"captureMonotonicSeconds": 1.0}],
            dataset_kind="synthetic",
            eye_labels={"0": "chuan_bi"},
        )

    # Bool / str / negative frame -> ValueError.
    for bad_frame in (True, False, "0", -1, None):
        with pytest.raises(ValueError, match="'frame'"):
            evaluate_recovery_stream([{"frame": bad_frame, "captureMonotonicSeconds": 1.0}])

    # Duplicate frame in a single run -> ValueError.
    with pytest.raises(ValueError, match="Duplicate runner frame"):
        evaluate_recovery_stream([
            {"frame": 5, "captureMonotonicSeconds": 1.0},
            {"frame": 5, "captureMonotonicSeconds": 2.0},
        ])

    # Two distinct frames mapping to the same label key -> ValueError (never double-counts eye evidence).
    with pytest.raises(ValueError, match="same label key"):
        evaluate_recovery_stream(
            [
                {"frame": 1, "captureMonotonicSeconds": 1.0},
                {"frame": 2, "captureMonotonicSeconds": 2.0},
            ],
            eye_labels={"18:10": "chuan_bi"},
            frame_to_label_key={1: "18:10", 2: "18:10"},
        )
    with pytest.raises(ValueError, match="reuse label key"):
        evaluate_recovery_stream(
            [
                {"frame": 1, "frameKey": "18:10", "captureMonotonicSeconds": 1.0},
                {"frame": 2, "frameKey": "18:10", "captureMonotonicSeconds": 2.0},
            ],
            eye_labels={"18:10": "chuan_bi"},
        )

    # Empty eye_labels ({} and None): matched_events + unmatched_events MUST equal event_count (2).
    two_events = [
        {"frame": 10, "captureMonotonicSeconds": 1.0},
        {"frame": 11, "captureMonotonicSeconds": 2.0},
    ]
    for empty_labels in ({}, None):
        rep = evaluate_recovery_stream(two_events, dataset_kind="synthetic", eye_labels=empty_labels)
        ka = rep["key_alignment"]
        assert ka["event_count"] == 2
        assert ka["matched_events"] == 0
        assert ka["matched_unique_label_keys"] == 0
        assert ka["unmatched_events"] == 2
        assert ka["matched_events"] + ka["unmatched_events"] == ka["event_count"]
        assert ka["unmatched_eye_label_keys"] == 0


# ---------------------------------------------------------------------------
# 5. v3 regression for Claude 99aa2396: two distinct rows with same frame number
# ---------------------------------------------------------------------------


def test_v3_two_rows_sharing_same_frame_number_never_collapse_into_one_key():
    multi_row_events = [
        {"row": 18, "frame": 0, "captureMonotonicSeconds": 10.0, "roundId": "2-1", "decision": {"proposal": "hold"}},
        {"row": 18, "frame": 1, "captureMonotonicSeconds": 11.0, "roundId": "2-1", "missing": "phase_unverified"},
        {"row": 23, "frame": 0, "captureMonotonicSeconds": 5.0, "roundId": "2-1", "missing": "phase_unverified"},
    ]
    eye = {
        "18:10": "chuan_bi",
        "23:5": "giao_tranh",
        "25:1": "bang_loi",  # unassigned row
    }

    # (a) Mixing two rows into single-run evaluate_recovery_stream MUST be rejected.
    with pytest.raises(ValueError, match="Multi-row stream"):
        evaluate_recovery_stream(multi_row_events, dataset_kind="synthetic", eye_labels=eye)

    # (b) Cross-row mapping inside a single row MUST be rejected.
    with pytest.raises(ValueError, match="Cross-row label key"):
        evaluate_recovery_stream(
            multi_row_events[:2],
            dataset_kind="synthetic",
            row=18,
            eye_labels={"18:10": "chuan_bi"},
            frame_to_label_key={0: "23:5"},
        )

    # (c) Flat (non-per-row) frame map passed to evaluate_recovery_rows MUST be rejected.
    with pytest.raises(ValueError, match="per-row mapping"):
        evaluate_recovery_rows(
            multi_row_events,
            dataset_kind="synthetic",
            eye_labels=eye,
            frame_to_label_key_by_row={18: "18:10"},  # type: ignore[dict-item]
        )

    # (d) Properly split via evaluate_recovery_rows: row 18 frame 0 -> 18:10 (chuan_bi) and
    # row 23 frame 0 -> 23:5 (giao_tranh) stay completely independent!
    rows_rep = evaluate_recovery_rows(
        multi_row_events,
        dataset_kind="synthetic",
        eye_labels=eye,
        frame_to_label_key_by_row={
            18: {0: "18:10"},
            23: {0: "23:5"},
        },
    )
    assert rows_rep["schema"] == "tft.runner.recovery_rows_report.v3"
    assert rows_rep["row_order"] == [18, 23]
    assert rows_rep["rows_evaluated"] == 2
    assert rows_rep["unassigned_eye_label_keys"] == 1  # 25:1

    r18 = rows_rep["by_row"]["18"]
    r23 = rows_rep["by_row"]["23"]
    assert r18["row"] == 18 and r18["key_alignment"]["matched_events"] == 1 and r18["key_alignment"]["unmatched_events"] == 1
    assert r18["round_summary"]["verified_planning_rounds"] == 1 and r18["round_summary"]["rounds_lost_control"] == 0
    assert r23["row"] == 23 and r23["key_alignment"]["matched_events"] == 1 and r23["key_alignment"]["unmatched_events"] == 0
    assert r23["round_summary"]["non_planning_rounds"] == 1 and r23["round_summary"]["rounds_lost_control"] == 0


# ---------------------------------------------------------------------------
# 6. v3 regression for Codex e921ce18 reporting notes: received vs confirmed receipt & roundId coverage
# ---------------------------------------------------------------------------


def test_v3_separates_received_receipt_from_confirmed_receipt_and_flags_missing_round_id():
    events = [
        # Episode 0: receipt arrives with confirmed=False
        {"frame": 0, "captureMonotonicSeconds": 0.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 0}},
        {"frame": 1, "captureMonotonicSeconds": 1.0, "decision": {"proposal": "buy_1"}, "executed": True},
        {"frame": 2, "captureMonotonicSeconds": 2.0, "liveReceipt": {"actionFrame": 1, "confirmed": False}},
        # Episode 1: receipt arrives with confirmed absent (None)
        {"frame": 3, "captureMonotonicSeconds": 10.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 3}},
        {"frame": 4, "captureMonotonicSeconds": 11.0, "decision": {"proposal": "buy_2"}, "executed": True},
        {"frame": 5, "captureMonotonicSeconds": 12.5, "liveReceipt": {"actionFrame": 4}},
        # Episode 2: receipt arrives with confirmed=True
        {"frame": 6, "captureMonotonicSeconds": 20.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 6}},
        {"frame": 7, "captureMonotonicSeconds": 21.0, "decision": {"proposal": "buy_3"}, "executed": True},
        {"frame": 8, "captureMonotonicSeconds": 23.0, "liveReceipt": {"actionFrame": 7, "confirmed": True}},
    ]
    eye = {str(i): "chuan_bi" for i in range(9)}
    rep = evaluate_recovery_stream(events, dataset_kind="synthetic", eye_labels=eye)

    assert rep["episode_count"] == 3
    assert rep["episodes_runner_received_receipt"] == 3
    assert rep["episodes_runner_confirmed_receipt"] == 1
    assert rep["episodes_verified_received_receipt"] == 3
    assert rep["episodes_verified_confirmed_receipt"] == 1
    assert rep["max_verified_t_to_first_received_receipt_s"] == pytest.approx(2.0)
    assert rep["max_verified_t_to_first_confirmed_receipt_s"] == pytest.approx(2.0)
    assert rep["episodes"][0]["verified"]["first_receipt_received"] is True
    assert rep["episodes"][0]["verified"]["first_receipt_confirmed"] is False
    assert rep["episodes"][1]["verified"]["first_receipt_received"] is True
    assert rep["episodes"][1]["verified"]["first_receipt_confirmed"] is None
    assert rep["episodes"][2]["verified"]["first_receipt_received"] is True
    assert rep["episodes"][2]["verified"]["first_receipt_confirmed"] is True

    # Absent roundId MUST NOT look like complete round control proof.
    assert rep["round_summary"]["rounds_lost_control"] == 0
    assert rep["round_summary"]["frames_missing_round_id"] == 9
    assert rep["round_summary"]["all_events_have_round_id"] is False
    assert rep["round_summary"]["round_control_complete"] is False


# ---------------------------------------------------------------------------
# 7. Preserved v2 regressions (augment vs wrong buy, hold vs abstain, khong_ro, dev_replay contract)
# ---------------------------------------------------------------------------


def test_v3_valid_augment_dispatch_exempt_while_wrong_shop_buy_on_bang_loi_caught():
    events = [
        {
            "frame": 10,
            "captureMonotonicSeconds": 10.0,
            "missing": "augment_choice_screen",
            "decisionSource": "augment_visible_fallback",
            "augmentPlan": {"status": "planned", "gesture": {"action": "choose", "target": "augment:2"}},
            "executed": True,
        },
        {
            "frame": 11,
            "captureMonotonicSeconds": 11.0,
            "missing": "augment_choice_screen",
            "decisionSource": "checkpoint",
            "shopPlan": {"status": "planned", "gesture": {"action": "buy", "target": "shop:0"}},
            "executed": True,
        },
        {
            "frame": 12,
            "captureMonotonicSeconds": 12.0,
            "missing": "augment_choice_screen",
            "decisionSource": "augment_visible_fallback",
            "augmentPlan": {"status": "planned", "gesture": {"action": "choose", "target": "augment:9"}},
            "executed": True,
        },
    ]
    rep = evaluate_recovery_stream(
        events, dataset_kind="synthetic", eye_labels={"10": "bang_loi", "11": "bang_loi", "12": "bang_loi"}
    )
    assert rep["dispatch_counts"]["valid_augment_dispatches"] == 1
    assert rep["false_openings"]["forbidden_frame_dispatches"] == 2
    assert rep["false_openings"]["phase_false_open_dispatches"] == 2


def test_v3_hold_clears_lost_control_while_abstain_does_not_and_khong_ro_stays_unverified():
    events = [
        {"frame": 1, "captureMonotonicSeconds": 10.0, "roundId": "2-1", "missing": "phase_unverified"},
        {"frame": 2, "captureMonotonicSeconds": 11.0, "roundId": "2-1", "hud": _hud(gold=1, reroll_price=2), "decision": {"proposal": "hold"}},
        {"frame": 3, "captureMonotonicSeconds": 20.0, "roundId": "2-2", "missing": "phase_unverified"},
        {"frame": 4, "captureMonotonicSeconds": 21.0, "roundId": "2-2", "hud": _hud(gold=10, reroll_price=2), "decision": {"proposal": "abstain"}},
        {"frame": 5, "captureMonotonicSeconds": 30.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 5}},
        {"frame": 6, "captureMonotonicSeconds": 31.0, "roundId": "2-3", "missing": "phase_unverified"},
        {"frame": 7, "captureMonotonicSeconds": 32.0, "roundId": "2-3", "hud": _hud(gold=0, reroll_price=0), "decision": {"proposal": "reroll"}, "executed": True},
    ]
    eye = {
        "1": "chuan_bi",
        "2": "chuan_bi",
        "3": "chuan_bi",
        "4": "chuan_bi",
        "6": "khong_ro",
        "7": "khong_ro",
    }
    rep = evaluate_recovery_stream(events, dataset_kind="synthetic", eye_labels=eye)
    assert rep["blocking_counts"]["voluntary_hold"] == 1
    assert rep["blocking_counts"]["abstain"] == 1
    assert rep["diagnostic_slices"]["low_gold_frames"] == 1
    assert rep["diagnostic_slices"]["free_reroll_frames"] == 1
    assert rep["round_summary"]["rounds_lost_control"] == 1  # only 2-2 (abstain)
    # khong_ro (frames 6 & 7): strictly eye_unverified, NEVER false open or phase error or verified milestone!
    assert rep["eye_accounting"]["eye_unclear_khong_ro_frames"] == 2
    assert rep["eye_accounting"]["eye_unverified_total"] == 3  # frames 5 (unlabeled), 6, 7
    assert rep["false_openings"]["phase_false_open_decisions"] == 0
    assert rep["false_openings"]["phase_false_open_dispatches"] == 0
    assert rep["false_openings"]["phase_false_blocks"] == 2  # frames 1 & 3 only, NOT frame 6 (khong_ro)
    assert rep["episodes"][0]["verified"]["home_planning_t_s"] is None
    assert rep["episodes"][0]["verified"]["valid_decision_t_s"] is None
    assert rep["episodes"][0]["runner"]["first_decision_eye_status"] == "eye_unclear_khong_ro"


def test_v3_strict_confirmed_manifest_sha_clock_and_privacy(tmp_path):
    for bad_val in ("false", "true", 0, 1):
        with pytest.raises(ValueError, match="confirmed"):
            evaluate_recovery_stream([
                {"frame": 0, "captureMonotonicSeconds": 1.0, "liveReceipt": {"actionFrame": 0, "confirmed": bad_val}}
            ])

    manifest_file = tmp_path / "synthetic-dev-manifest.json"
    manifest_file.write_text('{"synthetic_test": true}\n', encoding="utf-8")
    real_sha = sha256_lf_file(manifest_file)

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        evaluate_recovery_stream(
            [],
            dataset_kind="dev_replay",
            manifest_path=manifest_file,
            expected_manifest_sha256="0" * 64,
            frame_to_label_key={},
        )

    dev_rep = evaluate_recovery_stream(
        [
            {"row": 18, "frame": 100, "captureMonotonicSeconds": 10.0, "roundId": "2-1", "decision": {"proposal": "hold"}},
            {"row": 18, "frame": 101, "captureMonotonicSeconds": 11.0, "roundId": "2-1", "missing": "phase_unverified"},
        ],
        dataset_kind="dev_replay",
        manifest_path=manifest_file,
        expected_manifest_sha256=real_sha,
        eye_labels={"18:42": "chuan_bi", "18:99": "giao_tranh"},
        frame_to_label_key={100: "18:42"},
    )
    assert dev_rep["manifest_sha256"] == real_sha
    assert dev_rep["key_alignment"] == {
        "row": 18,
        "event_count": 2,
        "matched_events": 1,
        "matched_unique_label_keys": 1,
        "unmatched_events": 1,
        "unmatched_eye_label_keys": 1,
    }

    with pytest.raises(ValueError, match="went backwards"):
        evaluate_recovery_stream([
            {"frame": 0, "captureMonotonicSeconds": 10.0},
            {"frame": 1, "captureMonotonicSeconds": 9.5},
        ])
    with pytest.raises(ValueError, match="Invalid eye label"):
        evaluate_recovery_stream([{"frame": 0, "captureMonotonicSeconds": 1.0}], eye_labels={"0": "bad"})

    dumped = json.dumps(dev_rep)
    assert "C:\\\\" not in dumped and "/home/" not in dumped and "Users" not in dumped
    assert classify_event_blocking({"frame": 0, "planningBlocked": "custom_block"}) == "other_planning_blocked"


@pytest.fixture
def fake_replay(tmp_path):
    manifest = tmp_path / "synthetic.json"
    manifest.write_bytes(b'{"synthetic":true}\n')
    return dict(dataset_kind="dev_replay", manifest_path=manifest,
                expected_manifest_sha256=sha256_lf_file(manifest))


def _input_event(frame=1, **more):
    return dict(frame=frame, captureMonotonicSeconds=float(frame), **more)


def test_source_row_required_even_with_consistent_label_keys(fake_replay):
    options = dict(**fake_replay, eye_labels={"900:0": "khong_ro"}, frame_to_label_key={1: "900:0"})
    with pytest.raises(ValueError, match="source row"):
        evaluate_recovery_stream([_input_event()], **options)
    with pytest.raises(ValueError, match="Mixed events"):
        evaluate_recovery_stream([_input_event(row=900), _input_event(2)], row=900, **options)
    with pytest.raises(ValueError, match="disagrees"):
        evaluate_recovery_stream([_input_event(row=901)], row=900, **options)
    for row, event in ((900, _input_event()), (None, _input_event(row=900, frameKey="900:0"))):
        report = evaluate_recovery_stream([event], row=row, **options)
        assert report["row"] == 900
        assert report["key_alignment"]["matched_events"] == 1
        assert report["eye_accounting"]["eye_unverified_total"] == 1
        assert report["eye_accounting"]["eye_verified_frames"] == 0


@pytest.mark.parametrize("key", ["900:01", "0900:1", "0:1", "900:١", "900:1\n", " 900:1", "900:1 "])
@pytest.mark.parametrize("source", ["label", "map", "event", "event_with_map", "wrapper", "unused_row"])
def test_reject_noncanonical_key_at_every_source(fake_replay, key, source):
    if source in ("wrapper", "unused_row"):
        with pytest.raises(ValueError, match="row|padded"):
            evaluate_recovery_rows(
                [], eye_labels={key: "chuan_bi"} if source == "wrapper" else {},
                frame_to_label_key_by_row={900: {1: key}} if source == "unused_row" else {},
                **fake_replay,
            )
        return
    event = _input_event(row=900)
    if source.startswith("event"):
        event["frameKey"] = key
    options = dict(**fake_replay, frame_to_label_key={1: key if source == "map" else "900:1"})
    if source == "event":
        options = {}  # synthetic path without a map
    with pytest.raises(ValueError, match="row|padded"):
        evaluate_recovery_stream(
            [event], eye_labels={key if source == "label" else "900:1": "chuan_bi"}, **options,
        )


@pytest.mark.parametrize("key", ["901:1", "900:2"])
def test_frame_key_cannot_be_hidden_by_map(fake_replay, key):
    with pytest.raises(ValueError, match="row|conflicts"):
        evaluate_recovery_stream([_input_event(frameKey=key)], row=900,
                                 frame_to_label_key={1: "900:1"}, **fake_replay)


def test_implicit_row_cannot_mix_sources():
    with pytest.raises(ValueError, match="Cross-row"):
        evaluate_recovery_stream([_input_event()], eye_labels={"901:1": "chuan_bi"},
                                 frame_to_label_key={1: "900:1"})
    with pytest.raises(ValueError, match="Cross-row"):
        evaluate_recovery_stream([_input_event(frameKey="901:1")], eye_labels={"900:1": "chuan_bi"})


@pytest.mark.parametrize("field", ["liveReceipt", "pbeReceipt"])
@pytest.mark.parametrize("bad", [True, False, 1.0, "1", -1])
def test_reject_bad_action_even_without_dispatch(field, bad):
    with pytest.raises(ValueError, match="actionFrame"):
        evaluate_recovery_stream([_input_event(**{field: {"confirmed": True, "actionFrame": bad}})])


def test_input_hash_per_row_and_null_action(fake_replay):
    events = [_input_event(row=900, liveReceipt={"actionFrame": None}, pbeReceipt={}),
              _input_event(row=901, pbeReceipt={"actionFrame": 0})]
    report = evaluate_recovery_rows(events, frame_to_label_key_by_row={
        900: {1: "900:0"}, 901: {1: "901:0"}}, **fake_replay)
    assert report["rows_evaluated"] == 2
    for item in [report, *report["by_row"].values()]:
        assert item["input_contract_sha256"] == "86fd4ce6a965e8ca37fe99c409988d0b726b12598263e0c4abf670d97af9e8f4"
        assert item["metrics_spec_sha256"] == sha256_lf_file(METRICS_SPEC_V3_PATH)


def test_unmapped_valid_key_does_not_supply_a_match(fake_replay):
    result = evaluate_recovery_stream([_input_event(row=900, frameKey="900:0")],
                                      eye_labels={"900:0": "chuan_bi"}, frame_to_label_key={}, **fake_replay)
    assert result["key_alignment"]["unmatched_events"] == 1
    assert result["eye_accounting"]["eye_verified_frames"] == 0
