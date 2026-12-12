"""Offline synthetic state-machine and recovery metric v2 regression tests (Proposal 1).

Tests ONLY synthetic data and frozen metric definitions (no dev replay, no Live,
no edits to ``scripts/window-student.py``, keeps v1 spec untouched). Verifies:
  1. Real ``scripts/window-student.py`` recovery primitives imported read-only:
     ``PendingAugment``, ``LiveRecovery``, ``hud_recovery_key``,
     ``PlanningAnchors``, ``PlanningReferences``.
  2. Preserved v1 spec SHA-256 (``99532fca...``) and pinned v2 spec SHA-256.
  3. All four Codex counterexample groups (95d716e7):
     (a) Valid augment selection on ``augment_choice_screen`` / ``bang_loi`` is
         NOT a false opening, while a wrong shop buy on the same screen IS caught.
     (b) Pure combat round + ``phase_unverified`` has ``rounds_lost_control == 0``;
         a false buy on ``giao_tranh`` or a decision inside ``recovery.status == waiting``
         NEVER counts as verified recovery; missing ``roundId`` and unverified
         blocked rounds are reported separately in coverage, never conflated with episodes.
     (c) ``proposal == "abstain"`` is separated from ``voluntary_hold`` and does
         NOT clear ``rounds_lost_control`` (only ``proposal == "hold"`` does).
     (d) Strict ``confirmed`` contract (missing -> ``None``, string ``"false"`` ->
         ``ValueError``) and ``dev_replay`` real file SHA-256 verification +
         explicit ``frame_to_label_key`` separation of runner ``frame`` from
         video ``row:line`` keys with unmatched counts.
  4. Claude's condition (e9f1c94b item 6): eye label ``khong_ro`` goes strictly
     into the eye-unverified group and NEVER counts as false open, forbidden,
     phase error, or verified planning.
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
    classify_event_blocking,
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
# 2. Spec pinning (v1 preserved untouched, v2 verified)
# ---------------------------------------------------------------------------


def test_v1_preserved_and_v2_spec_pinned():
    v1_spec, v1_sha = load_metrics_spec(METRICS_SPEC_V1_PATH)
    assert v1_spec["schema"] == "tft.runner.recovery_metrics.v1"
    assert v1_sha == "99532fca37fb52c1986bb11f48163bf61cd24eceefb0b60044b27f6470a7c3a3"

    v2_spec, v2_sha = load_metrics_spec(METRICS_SPEC_V2_PATH)
    assert v2_spec["schema"] == "tft.runner.recovery_metrics.v2"
    assert v2_spec["supersedes_spec_sha256_lf"] == v1_sha
    assert v2_sha == "eb4ff186b5bdc78c4923446d21b98e387cdda2cc79434d2093d0f11761ce1587"


# ---------------------------------------------------------------------------
# 3. Regression tests for Codex counterexample group 1: augment dispatch vs wrong buy
# ---------------------------------------------------------------------------


def test_v2_valid_augment_dispatch_exempt_while_wrong_shop_buy_on_bang_loi_caught():
    events = [
        # Valid augment selection via augment_visible_fallback on augment_choice_screen + bang_loi.
        {
            "frame": 10,
            "captureMonotonicSeconds": 10.0,
            "missing": "augment_choice_screen",
            "decisionSource": "augment_visible_fallback",
            "augmentPlan": {
                "status": "planned",
                "gesture": {"action": "choose", "target": "augment:2"},
            },
            "executed": True,
        },
        # Valid augment selection via augment_teacher_cache.
        {
            "frame": 11,
            "captureMonotonicSeconds": 11.0,
            "missing": "augment_choice_screen",
            "decisionSource": "augment_teacher_cache",
            "augmentPlan": {
                "status": "planned",
                "gesture": {"action": "choose", "target": "augment:1"},
            },
            "executed": True,
        },
        # Wrong shop buy dispatched while on augment_choice_screen + bang_loi -> MUST be flagged!
        {
            "frame": 12,
            "captureMonotonicSeconds": 12.0,
            "missing": "augment_choice_screen",
            "decisionSource": "checkpoint",
            "shopPlan": {
                "status": "planned",
                "gesture": {"action": "buy", "target": "shop:0"},
            },
            "executed": True,
        },
        # Spoofed/invalid augment target (augment:9) -> MUST be flagged!
        {
            "frame": 13,
            "captureMonotonicSeconds": 13.0,
            "missing": "augment_choice_screen",
            "decisionSource": "augment_visible_fallback",
            "augmentPlan": {
                "status": "planned",
                "gesture": {"action": "choose", "target": "augment:9"},
            },
            "executed": True,
        },
        # Augment dispatch conflicting with a planned shopPlan -> MUST be flagged!
        {
            "frame": 14,
            "captureMonotonicSeconds": 14.0,
            "missing": "augment_choice_screen",
            "decisionSource": "augment_visible_fallback",
            "augmentPlan": {
                "status": "planned",
                "gesture": {"action": "choose", "target": "augment:3"},
            },
            "shopPlan": {"status": "planned", "gesture": {"action": "buy", "target": "shop:1"}},
            "executed": True,
        },
    ]
    eye = {"10": "bang_loi", "11": "bang_loi", "12": "bang_loi", "13": "bang_loi", "14": "bang_loi"}
    report = evaluate_recovery_stream(events, dataset_kind="synthetic", eye_labels=eye)
    assert report["dispatch_counts"]["total_executed"] == 5
    assert report["dispatch_counts"]["valid_augment_dispatches"] == 2
    assert report["false_openings"]["forbidden_frame_dispatches"] == 3
    assert report["false_openings"]["phase_false_open_dispatches"] == 3

    # Even if augmentPlan looks valid, dispatching it on eye-labeled giao_tranh is a phase false open!
    misplaced_aug = [
        {
            "frame": 20,
            "captureMonotonicSeconds": 20.0,
            "missing": "augment_choice_screen",
            "decisionSource": "augment_visible_fallback",
            "augmentPlan": {"status": "planned", "gesture": {"action": "choose", "target": "augment:1"}},
            "executed": True,
        }
    ]
    rep_mis = evaluate_recovery_stream(misplaced_aug, dataset_kind="synthetic", eye_labels={"20": "giao_tranh"})
    assert rep_mis["dispatch_counts"]["valid_augment_dispatches"] == 0
    assert rep_mis["false_openings"]["forbidden_frame_dispatches"] == 1
    assert rep_mis["false_openings"]["phase_false_open_dispatches"] == 1


# ---------------------------------------------------------------------------
# 4. Regression tests for Codex counterexample group 2: round denominator & milestones
# ---------------------------------------------------------------------------


def test_v2_pure_combat_not_lost_control_and_false_buy_or_waiting_never_verified_recovered():
    events = [
        # Pure combat round 3-1 with phase_unverified -> NOT a lost-control planning round!
        {"frame": 1, "captureMonotonicSeconds": 10.0, "roundId": "3-1", "missing": "phase_unverified"},
        # Augment resolved at 20.0
        {"frame": 2, "captureMonotonicSeconds": 20.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 1}},
        # Runner mistakenly buys on eye-labeled giao_tranh -> false open, NEVER verified recovered!
        {
            "frame": 3,
            "captureMonotonicSeconds": 21.0,
            "roundId": "3-2",
            "hud": _hud(gold=20),
            "decision": {"proposal": "buy_1"},
            "executed": True,
        },
        # Planning actually begins (eye=chuan_bi), but runner is in recovery.status == waiting with a rogue decision.
        {
            "frame": 4,
            "captureMonotonicSeconds": 25.0,
            "roundId": "3-2",
            "recovery": {"status": "waiting", "reason": "shop_feedback_timeout"},
            "decision": {"proposal": "buy_2"},
        },
        # Finally runner exits waiting and executes a genuine buy_2 on chuan_bi + receipt confirmed!
        {
            "frame": 5,
            "captureMonotonicSeconds": 28.0,
            "roundId": "3-2",
            "hud": _hud(gold=18),
            "decision": {"proposal": "buy_2"},
            "executed": True,
        },
        {
            "frame": 6,
            "captureMonotonicSeconds": 29.5,
            "roundId": "3-2",
            "hud": _hud(gold=17),
            "liveReceipt": {"actionFrame": 5, "confirmed": True},
        },
        # Unlabeled blocked-only round 3-3 -> counted in coverage, NOT rounds_lost_control!
        {"frame": 7, "captureMonotonicSeconds": 40.0, "roundId": "3-3", "missing": "phase_unverified"},
    ]
    eye = {
        "1": "giao_tranh",
        "3": "giao_tranh",
        "4": "chuan_bi",
        "5": "chuan_bi",
        "6": "chuan_bi",
    }
    report = evaluate_recovery_stream(events, dataset_kind="synthetic", eye_labels=eye)
    rs = report["round_summary"]
    assert rs["non_planning_rounds"] == 1               # 3-1
    assert rs["verified_planning_rounds"] == 1          # 3-2
    assert rs["rounds_lost_control"] == 0               # 3-2 recovered at frame 5; 3-1 is combat; 3-3 is unverified
    assert rs["rounds_eye_unverified_blocked_only"] == 1  # 3-3
    assert rs["frames_missing_round_id"] == 1           # frame 2 (panel_resolved)
    assert report["diagnostic_slices"]["blocked_decision_events"] == 1  # frame 4 waiting decision
    assert report["false_openings"]["phase_false_open_decisions"] == 1  # frame 3
    assert report["false_openings"]["phase_false_open_dispatches"] == 1  # frame 3

    ep = report["episodes"][0]
    # Runner thought it opened & decided at 21.0 (contradicted by eye giao_tranh).
    assert ep["runner"]["first_decision_t_s"] == 21.0
    assert ep["runner"]["first_decision_eye_status"] == "eye_contradicted_non_planning"
    # Eye-verified home planning started at 25.0 (frame 4), NOT recovered while waiting (frame 4),
    # genuinely recovered at 28.0 (frame 5) with confirmed receipt at 29.5!
    assert ep["verified"]["home_planning_t_s"] == 25.0
    assert ep["verified"]["valid_decision_t_s"] == 28.0
    assert ep["verified"]["valid_decision_proposal"] == "buy_2"
    assert ep["verified"]["t_to_valid_decision_s"] == pytest.approx(3.0)
    assert ep["verified"]["first_dispatch_frame"] == 5
    assert ep["verified"]["first_receipt_t_s"] == 29.5
    assert ep["verified"]["first_receipt_confirmed"] is True
    assert ep["verified"]["t_to_first_receipt_s"] == pytest.approx(4.5)


# ---------------------------------------------------------------------------
# 5. Regression tests for Codex counterexample group 3: hold vs abstain
# ---------------------------------------------------------------------------


def test_v2_hold_clears_lost_control_while_abstain_does_not():
    events = [
        # Round 2-1: phase block then explicit hold (low gold) -> voluntary_hold, NOT lost control.
        {"frame": 1, "captureMonotonicSeconds": 10.0, "roundId": "2-1", "missing": "phase_unverified"},
        {
            "frame": 2,
            "captureMonotonicSeconds": 11.0,
            "roundId": "2-1",
            "hud": _hud(gold=1, reroll_price=2),
            "decision": {"proposal": "hold"},
            "executed": False,
        },
        # Round 2-2: phase block then abstain -> abstain does NOT clear lost control!
        {"frame": 3, "captureMonotonicSeconds": 30.0, "roundId": "2-2", "missing": "phase_unverified"},
        {
            "frame": 4,
            "captureMonotonicSeconds": 31.0,
            "roundId": "2-2",
            "hud": _hud(gold=10, reroll_price=2),
            "decision": {"proposal": "abstain"},
            "executed": False,
        },
        # Round 2-3: free reroll (gold=0, rerollPrice=0) executed on chuan_bi.
        {
            "frame": 5,
            "captureMonotonicSeconds": 50.0,
            "roundId": "2-3",
            "hud": _hud(gold=0, reroll_price=0),
            "decision": {"proposal": "reroll"},
            "executed": True,
        },
    ]
    eye = {"1": "chuan_bi", "2": "chuan_bi", "3": "chuan_bi", "4": "chuan_bi", "5": "chuan_bi"}
    report = evaluate_recovery_stream(events, dataset_kind="synthetic", eye_labels=eye)
    assert report["blocking_counts"]["voluntary_hold"] == 1
    assert report["blocking_counts"]["abstain"] == 1
    assert report["diagnostic_slices"]["low_gold_frames"] == 1
    assert report["diagnostic_slices"]["free_reroll_frames"] == 1
    assert report["round_summary"]["verified_planning_rounds"] == 3
    assert report["round_summary"]["rounds_lost_control"] == 1  # ONLY 2-2 (abstain), NOT 2-1 (hold)
    assert report["false_openings"]["phase_false_blocks"] == 2  # frames 1 and 3


# ---------------------------------------------------------------------------
# 6. Regression tests for Claude's khong_ro condition (e9f1c94b item 6)
# ---------------------------------------------------------------------------


def test_v2_khong_ro_is_strictly_eye_unverified_never_false_open_or_phase_error():
    events = [
        {"frame": 0, "captureMonotonicSeconds": 10.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 0}},
        # Runner blocks with phase_unverified on khong_ro -> NOT a phase_false_block!
        {"frame": 1, "captureMonotonicSeconds": 11.0, "roundId": "4-1", "missing": "phase_unverified"},
        # Runner opens and executes buy_1 on khong_ro -> NOT a phase_false_open and NOT verified_valid_decision!
        {
            "frame": 2,
            "captureMonotonicSeconds": 12.0,
            "roundId": "4-1",
            "hud": _hud(gold=12),
            "decision": {"proposal": "buy_1"},
            "executed": True,
        },
    ]
    eye = {"1": "khong_ro", "2": "khong_ro"}
    report = evaluate_recovery_stream(events, dataset_kind="synthetic", eye_labels=eye)
    ea = report["eye_accounting"]
    assert ea["eye_verified_frames"] == 0
    assert ea["eye_unclear_khong_ro_frames"] == 2
    assert ea["eye_unlabeled_frames"] == 1  # frame 0
    assert ea["eye_unverified_total"] == 3
    assert ea["eye_unverified_phase_blocks"] == 1
    assert ea["eye_unverified_decisions"] == 1
    assert report["false_openings"] == {
        "forbidden_frame_dispatches": 0,
        "phase_false_open_decisions": 0,
        "phase_false_open_dispatches": 0,
        "phase_false_blocks": 0,
    }
    ep = report["episodes"][0]
    assert ep["runner"]["first_decision_t_s"] == 12.0
    assert ep["runner"]["first_decision_eye_status"] == "eye_unclear_khong_ro"
    assert ep["verified"]["home_planning_t_s"] is None
    assert ep["verified"]["valid_decision_t_s"] is None


# ---------------------------------------------------------------------------
# 7. Regression tests for Codex counterexample group 4: data contract & dev_replay
# ---------------------------------------------------------------------------


def test_v2_receipt_confirmed_strict_contract_and_dev_replay_manifest_and_key_alignment(tmp_path):
    # (a) Missing confirmed stays None; string "false" or int 1 raises ValueError!
    base = [
        {"frame": 1, "captureMonotonicSeconds": 1.0, "augmentOutcome": {"status": "panel_resolved", "plannedAt": 0}},
        {"frame": 2, "captureMonotonicSeconds": 2.0, "decision": {"proposal": "buy_1"}, "executed": True},
        {"frame": 3, "captureMonotonicSeconds": 3.0, "liveReceipt": {"actionFrame": 2}},  # confirmed absent
    ]
    rep = evaluate_recovery_stream(base, dataset_kind="synthetic", eye_labels={"2": "chuan_bi", "3": "chuan_bi"})
    assert rep["episodes"][0]["verified"]["first_receipt_confirmed"] is None
    assert rep["episodes"][0]["runner"]["first_receipt_confirmed"] is None

    for bad_val in ("false", "true", 0, 1):
        bad_events = [
            *base[:2],
            {"frame": 3, "captureMonotonicSeconds": 3.0, "liveReceipt": {"actionFrame": 2, "confirmed": bad_val}},
        ]
        with pytest.raises(ValueError, match="confirmed"):
            evaluate_recovery_stream(bad_events, dataset_kind="synthetic")

    # (b) dev_replay requires real manifest file + verified SHA-256 + explicit frame_to_label_key mapping.
    manifest_file = tmp_path / "synthetic-dev-manifest.json"
    manifest_file.write_text('{"synthetic_test": true}\n', encoding="utf-8")
    real_sha = sha256_lf_file(manifest_file)

    with pytest.raises(ValueError, match="manifest_path"):
        evaluate_recovery_stream([], dataset_kind="dev_replay")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        evaluate_recovery_stream(
            [],
            dataset_kind="dev_replay",
            manifest_path=manifest_file,
            expected_manifest_sha256="0" * 64,
            frame_to_label_key={},
        )
    with pytest.raises(ValueError, match="frame_to_label_key"):
        evaluate_recovery_stream(
            [],
            dataset_kind="dev_replay",
            manifest_path=manifest_file,
            expected_manifest_sha256=real_sha,
        )
    with pytest.raises(ValueError, match="<row>:<line>"):
        evaluate_recovery_stream(
            [{"frame": 100, "captureMonotonicSeconds": 1.0}],
            dataset_kind="dev_replay",
            manifest_path=manifest_file,
            expected_manifest_sha256=real_sha,
            eye_labels={"100": "chuan_bi"},  # runner frame ID instead of row:line -> rejected!
            frame_to_label_key={100: "18:42"},
        )

    # Valid dev_replay contract test (using synthetic tmp file + synthetic events) reports unmatched counts.
    dev_events = [
        {"frame": 100, "captureMonotonicSeconds": 10.0, "roundId": "2-1", "decision": {"proposal": "hold"}},
        {"frame": 101, "captureMonotonicSeconds": 11.0, "roundId": "2-1", "missing": "phase_unverified"},
    ]
    dev_rep = evaluate_recovery_stream(
        dev_events,
        dataset_kind="dev_replay",
        manifest_path=manifest_file,
        expected_manifest_sha256=real_sha,
        eye_labels={"18:42": "chuan_bi", "18:99": "giao_tranh"},
        frame_to_label_key={100: "18:42"},
    )
    assert dev_rep["manifest_sha256"] == real_sha
    assert dev_rep["key_alignment"] == {
        "matched_frames": 1,
        "unmatched_runner_frames": 1,      # frame 101 unmapped
        "unmatched_eye_label_keys": 1,     # 18:99 unused
        "duplicate_runner_frame_ids": 0,
    }
    assert dev_rep["eye_accounting"]["eye_verified_frames"] == 1
    assert dev_rep["eye_accounting"]["eye_unlabeled_frames"] == 1


def test_v2_monotonic_clock_invalid_labels_and_privacy_clean():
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
    rep = evaluate_recovery_stream([{"frame": 0, "captureMonotonicSeconds": 1.0}])
    dumped = json.dumps(rep)
    assert "C:\\\\" not in dumped and "/home/" not in dumped and "Users" not in dumped
    assert classify_event_blocking({"frame": 0, "missing": "custom_reason"}) == "other_missing"
