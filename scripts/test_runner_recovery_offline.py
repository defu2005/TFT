"""Offline synthetic state-machine and recovery metric tests for runner recovery (Proposal 1).

Tests ONLY synthetic data and frozen metric definitions (no dev replay, no Live,
no edits to ``scripts/window-student.py``). Verifies:
  1. Real ``scripts/window-student.py`` recovery state-machine primitives imported
     read-only: ``PendingAugment``, ``LiveRecovery``, ``hud_recovery_key``,
     ``PlanningAnchors``, ``PlanningReferences`` (covering post-augment resolution,
     low gold, free reroll ``rerollPrice: 2 <-> 0``, board switch, and anchor blocks).
  2. Offline recovery metrics in ``scripts/runner_recovery_metrics.py`` and frozen
     specification ``docs/handoffs/runner-recovery-metrics-v1.json``:
       - Monotonic ``captureMonotonicSeconds`` enforcement.
       - Post-augment recovery timings to home planning, valid decision, dispatch,
         and confirmed receipt.
       - Separation of voluntary hold (low gold) vs lost control.
       - Free reroll recovery and dispatch.
       - Board-switch / lost-view blocking without false openings.
       - Forbidden-frame negative controls and false-opening detection.
       - Strict eye-label gating (phase errors counted ONLY on eye-labeled frames;
         unlabeled frames strictly reported as ``eye_unverified``).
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
    METRICS_SPEC_PATH,
    classify_event_blocking,
    evaluate_recovery_stream,
    load_metrics_spec,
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
    # Interrupted by augment overlay/non-planning frame -> counter resets.
    assert pending.observe(None, False) == {"status": "waiting", "plannedAt": 10, "badgeMatched": False}
    assert pending.observe(None, True) == {"status": "waiting", "plannedAt": 10, "badgeMatched": False}
    # Second consecutive planning_visible frame resolves the panel.
    assert pending.observe(None, True) == {"status": "panel_resolved", "plannedAt": 10, "badgeMatched": False}


def test_real_live_recovery_handles_low_gold_free_reroll_and_unreadable_flicker():
    # Case A: Low gold (gold=0, rerollPrice=2) unchanged stays waiting; free reroll (rerollPrice=0) resumes after 2 stable frames.
    base_hud = _hud(gold=0, level=5, xp_current=2, reroll_price=2)
    base_key = _WS.hud_recovery_key(base_hud)
    assert base_key is not None

    rec = _WS.LiveRecovery()
    rec.begin("augment_feedback_timeout", base_key)

    # Identical low-gold HUD never resumes.
    assert rec.observe(base_key) is False
    assert rec.observe(base_key) is False

    # Unreadable single slot flicker alone must NOT count as a real game-state change.
    flicker_slots = [None] + base_hud["shopSlots"][1:]
    flicker_key = _WS.hud_recovery_key(_hud(gold=0, level=5, xp_current=2, reroll_price=2, slots=flicker_slots))
    assert rec.observe(flicker_key) is False
    assert rec.observe(flicker_key) is False

    # Anchor failure / non-screen capture passes key=None -> stays waiting.
    assert rec.observe(None) is False

    # Free reroll appears (rerollPrice 2 -> 0) even with gold == 0: needs 2 stable observations.
    free_roll_key = _WS.hud_recovery_key(_hud(gold=0, level=5, xp_current=2, reroll_price=0))
    assert rec.observe(free_roll_key) is False  # first sighting
    assert rec.observe(free_roll_key) is True   # stable second sighting -> resumed!

    # Case B: Free reroll consumed (rerollPrice 0 -> 2) with gold still 0 also resumes after 2 stable frames.
    rec2 = _WS.LiveRecovery()
    rec2.begin("shop_feedback_timeout", free_roll_key)
    assert rec2.observe(base_key) is False
    assert rec2.observe(base_key) is True


def test_real_planning_references_board_switch_and_view_vs_phase_priority():
    def make_arena(bg_color: tuple[int, int, int], phase_color: tuple[int, int, int]) -> Image.Image:
        img = Image.new("RGB", (64, 64), bg_color)
        draw = ImageDraw.Draw(img)
        # View anchor box (4, 4, 20, 20): distinct non-uniform pattern per arena
        draw.rectangle((6, 6, 16, 16), fill=(220, 220, 220))
        # Phase anchor box (36, 4, 56, 20): planning phase icon pattern
        draw.rectangle((40, 8, 52, 16), fill=phase_color)
        return img

    arena_a = make_arena((20, 30, 50), (255, 210, 40))
    arena_b = make_arena((60, 25, 45), (255, 210, 40))

    ref_a = _WS.PlanningAnchors(arena_a, (4, 4, 20, 20), (36, 4, 56, 20))
    ref_b = _WS.PlanningAnchors(arena_b, (4, 4, 20, 20), (36, 4, 56, 20))
    refs = _WS.PlanningReferences([ref_a, ref_b])

    # Both arenas pass when planning phase indicator matches.
    assert refs.check(arena_a) is None
    assert refs.check(arena_b) is None

    # Board switch to arena B during combat (phase indicator changed) -> reports phase_unverified (not view_unverified).
    arena_b_combat = make_arena((60, 25, 45), (30, 30, 30))
    assert refs.check(arena_b_combat) == "phase_unverified"

    # Scouting opponent board (unknown arena floor) -> fails closed with view_unverified.
    enemy_board = make_arena((10, 90, 20), (255, 210, 40))
    assert refs.check(enemy_board) == "view_unverified"

    # Resolution change -> fails closed with context_resolution_changed.
    resized = arena_a.resize((32, 32))
    assert refs.check(resized) == "context_resolution_changed"


# ---------------------------------------------------------------------------
# 2. Offline recovery metrics & frozen spec verification (synthetic streams)
# ---------------------------------------------------------------------------


def test_metrics_spec_loads_and_dev_replay_requires_manifest_hash():
    spec, sha = load_metrics_spec(METRICS_SPEC_PATH)
    assert spec["schema"] == "tft.runner.recovery_metrics.v1"
    assert sha == "99532fca37fb52c1986bb11f48163bf61cd24eceefb0b60044b27f6470a7c3a3"
    assert len(spec["eye_labels"]["allowed_labels"]) == 7

    with pytest.raises(ValueError, match="manifest_sha256"):
        evaluate_recovery_stream([], dataset_kind="dev_replay")


def test_post_augment_standard_recovery_timings_and_receipt():
    events = [
        {"frame": 100, "captureMonotonicSeconds": 50.0, "missing": "augment_choice_screen"},
        {"frame": 101, "captureMonotonicSeconds": 51.0, "augmentOutcome": {"status": "waiting", "plannedAt": 100}},
        {"frame": 102, "captureMonotonicSeconds": 52.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 100}},
        # One phase block frame after panel_resolved before home planning opens.
        {"frame": 103, "captureMonotonicSeconds": 53.5, "missing": "phase_unverified", "roundId": "3-2"},
        # Home planning opens & runner makes valid decision + dispatches buy_1.
        {
            "frame": 104,
            "captureMonotonicSeconds": 55.0,
            "roundId": "3-2",
            "hud": _hud(gold=18, reroll_price=2),
            "decision": {"proposal": "buy_1"},
            "executed": True,
        },
        # Receipt confirmed on next frame.
        {
            "frame": 105,
            "captureMonotonicSeconds": 56.25,
            "roundId": "3-2",
            "hud": _hud(gold=17, reroll_price=2),
            "liveReceipt": {"actionFrame": 104, "confirmed": True},
        },
    ]
    eye_labels = {
        "100": "bang_loi",
        "103": "chuan_bi",  # Eye sees planning already started -> runner phase_false_block = 1!
        "104": "chuan_bi",
        "105": "chuan_bi",
    }
    report = evaluate_recovery_stream(events, dataset_kind="synthetic", eye_labels=eye_labels)
    assert report["episode_count"] == 1
    assert report["rounds_lost_control"] == 0
    assert report["false_openings"]["forbidden_frame_dispatches"] == 0
    assert report["false_openings"]["phase_false_open_decisions"] == 0
    assert report["false_openings"]["phase_false_blocks"] == 1
    assert report["eye_accounting"]["eye_unverified_frames"] == 2  # frames 101, 102 unlabeled

    ep = report["episodes"][0]
    assert ep["anchor_t_s"] == 52.0
    # First home planning started at 53.5 via eye-labeled chuan_bi!
    assert ep["first_home_planning_t_s"] == 53.5
    assert ep["first_home_planning_source"] == "eye_labeled_chuan_bi"
    assert ep["t_from_anchor_to_home_planning_s"] == pytest.approx(1.5)
    assert ep["t_to_valid_decision_s"] == pytest.approx(1.5)
    assert ep["t_to_first_dispatch_s"] == pytest.approx(1.5)
    assert ep["t_to_first_receipt_s"] == pytest.approx(2.75)
    assert ep["first_receipt_confirmed"] is True
    assert ep["blocked_frames_before_decision"] == {"phase_unverified": 1}


def test_low_gold_voluntary_hold_vs_lost_control_and_free_reroll_slice():
    events = [
        {"frame": 10, "captureMonotonicSeconds": 100.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 9}},
        # Round 2-1: low gold (gold=1, rerollPrice=2) -> voluntary hold, NOT lost control.
        {
            "frame": 11,
            "captureMonotonicSeconds": 101.0,
            "roundId": "2-1",
            "hud": _hud(gold=1, reroll_price=2),
            "decision": {"proposal": "hold"},
            "executed": False,
        },
        # Round 2-2: free reroll (gold=0, rerollPrice=0) -> valid reroll executed & confirmed.
        {
            "frame": 12,
            "captureMonotonicSeconds": 120.0,
            "roundId": "2-2",
            "hud": _hud(gold=0, reroll_price=0),
            "decision": {"proposal": "reroll"},
            "executed": True,
        },
        {
            "frame": 13,
            "captureMonotonicSeconds": 121.0,
            "roundId": "2-2",
            "hud": _hud(gold=0, reroll_price=2),
            "liveReceipt": {"actionFrame": 12, "confirmed": True},
        },
        # Round 2-3: stuck in recovery_waiting + phase_unverified with zero valid decisions -> 1 round lost control.
        {
            "frame": 14,
            "captureMonotonicSeconds": 150.0,
            "roundId": "2-3",
            "missing": "recovery_waiting",
            "recovery": {"status": "waiting", "reason": "shop_feedback_timeout"},
        },
        {
            "frame": 15,
            "captureMonotonicSeconds": 155.0,
            "roundId": "2-3",
            "missing": "phase_unverified",
        },
    ]
    report = evaluate_recovery_stream(events, dataset_kind="synthetic")
    assert report["blocking_counts"]["voluntary_hold"] == 1
    assert report["blocking_counts"]["recovery_waiting"] == 1
    assert report["blocking_counts"]["phase_unverified"] == 1
    # Frames 11 (gold=1, rerollPrice=2) and 13 (gold=0, rerollPrice=2) are both low_gold; frame 12 has rerollPrice=0 (free_reroll).
    assert report["diagnostic_slices"]["low_gold_frames"] == 2
    assert report["diagnostic_slices"]["free_reroll_frames"] == 1
    assert report["rounds_lost_control"] == 1  # ONLY round 2-3, NOT round 2-1 (voluntary hold)
    assert report["episodes"][0]["voluntary_hold_frames"] == 1
    assert report["episodes"][0]["first_valid_decision_proposal"] == "hold"
    assert report["episodes"][0]["first_dispatch_frame"] == 12
    assert report["episodes"][0]["first_receipt_confirmed"] is True
    # Without eye labels, phase_unverified is strictly eye_unverified, NEVER a phase error.
    assert report["eye_accounting"]["eye_unverified_frames"] == len(events)
    assert report["eye_accounting"]["eye_unverified_phase_blocks"] == 1
    assert report["false_openings"]["phase_false_blocks"] == 0


def test_board_switch_forbidden_frames_and_false_opening_detection():
    # Clean negative control: forbidden frames do not dispatch -> 0 false openings.
    clean_events = [
        {"frame": 0, "captureMonotonicSeconds": 10.0, "missing": "view_unverified"},
        {"frame": 1, "captureMonotonicSeconds": 11.0, "missing": "foreground_unavailable"},
        {"frame": 2, "captureMonotonicSeconds": 12.0, "missing": "observation_only"},
        {"frame": 3, "captureMonotonicSeconds": 13.0, "missing": "phase_unverified"},
    ]
    clean_report = evaluate_recovery_stream(
        clean_events,
        dataset_kind="synthetic",
        eye_labels={"0": "chuan_bi", "3": "giao_tranh"},
    )
    assert clean_report["diagnostic_slices"]["board_switch_frames"] == 1
    assert clean_report["diagnostic_slices"]["forbidden_frames"] == 4
    assert clean_report["false_openings"]["forbidden_frame_dispatches"] == 0
    assert clean_report["false_openings"]["phase_false_open_decisions"] == 0
    assert clean_report["false_openings"]["phase_false_open_dispatches"] == 0
    assert clean_report["false_openings"]["phase_false_blocks"] == 0

    # Faulty trace: runner dispatches on view_unverified and acts on eye-labeled giao_tranh + khong_ro separated.
    faulty_events = [
        {"frame": 0, "captureMonotonicSeconds": 20.0, "missing": "view_unverified", "executed": True},
        {
            "frame": 1,
            "captureMonotonicSeconds": 21.0,
            "decision": {"proposal": "buy_2"},
            "executed": True,
        },
        {
            "frame": 2,
            "captureMonotonicSeconds": 22.0,
            "decision": {"proposal": "buy_3"},
            "executed": False,
        },
    ]
    faulty_report = evaluate_recovery_stream(
        faulty_events,
        dataset_kind="synthetic",
        eye_labels={"0": "chuan_bi", "1": "giao_tranh", "2": "khong_ro"},
    )
    assert faulty_report["false_openings"]["forbidden_frame_dispatches"] == 1
    assert faulty_report["false_openings"]["phase_false_open_decisions"] == 1
    assert faulty_report["false_openings"]["phase_false_open_dispatches"] == 1
    assert faulty_report["eye_accounting"]["eye_unclear_frames"] == 1


def test_monotonic_clock_and_invalid_eye_label_fail_closed():
    with pytest.raises(ValueError, match="went backwards"):
        evaluate_recovery_stream([
            {"frame": 0, "captureMonotonicSeconds": 10.0},
            {"frame": 1, "captureMonotonicSeconds": 9.5},
        ])
    with pytest.raises(ValueError, match="invalid captureMonotonicSeconds"):
        evaluate_recovery_stream([{"frame": 0, "captureMonotonicSeconds": float("nan")}])
    with pytest.raises(ValueError, match="Invalid eye label"):
        evaluate_recovery_stream(
            [{"frame": 0, "captureMonotonicSeconds": 1.0}],
            eye_labels={"0": "invented_phase"},
        )
    # Privacy check: serialized report contains no absolute Windows/Unix paths.
    rep = evaluate_recovery_stream([{"frame": 0, "captureMonotonicSeconds": 1.0}])
    dumped = json.dumps(rep)
    assert "C:\\\\" not in dumped and "/home/" not in dumped and "Users" not in dumped
    assert classify_event_blocking({"frame": 0, "missing": "custom_reason"}) == "other_missing"
