"""Compare v3 against an independent synthetic truth table. No labels from real games."""
from collections import Counter
from itertools import product
import json

from runner_recovery_metrics import evaluate_recovery_stream

LABELS = (None, "khong_ro", "chuan_bi", "bang_loi", "giao_tranh",
          "vong_chon_chung", "da_loai", "man_khac")
BLOCKS = {
    "open": {},
    "view": {"planningBlocked": "view_unverified"},
    "phase": {"missing": "phase_unverified"},
    "wait": {"recovery": {"status": "waiting"}},
    "capture": {"missing": "capture_timeout"},
    "other_block": {"planningBlocked": "feedback"},
    "observation_only": {"missing": "observation_only"},
    "other_missing": {"missing": "window_lost_after_capture"},
    "augment": {"missing": "augment_choice_screen"},
}


def score(event, label):
    labels = {"1": label} if label is not None else {}
    return evaluate_recovery_stream(
        [dict(frame=1, captureMonotonicSeconds=1.0, roundId="2-1", **event)],
        eye_labels=labels,
    )


def audit():
    counts = Counter()
    differences = Counter()
    for label, (block, flags), proposal, executed in product(
        LABELS, BLOCKS.items(), ("buy_1", "hold", "abstain"), (False, True)
    ):
        report = score(dict(flags, decision={"proposal": proposal}, executed=executed), label)
        counts["single_frame"] += 1
        opened = block == "open"
        outside = label in LABELS[3:]
        expected = {
            "forbidden_frame_dispatches": int(executed and not opened),
            "phase_false_open_dispatches": int(executed and outside),
            "phase_false_open_decisions": int(opened and outside and proposal == "buy_1"),
            "phase_false_blocks": int(label == "chuan_bi" and block == "phase"),
        }
        if report["false_openings"] != expected:
            differences["false_openings"] += 1
        alignment = report["key_alignment"]
        if alignment["matched_events"] + alignment["unmatched_events"] != 1:
            differences["partition"] += 1
        # Literal broad reading of "runner block": every non-open event.
        lost = int(label == "chuan_bi" and (not opened or proposal == "abstain"))
        if report["rounds_lost_control"] != lost:
            differences["broad_lost_control_" + block] += 1

    for label, source, slot, conflict in product(
        LABELS, ("augment_teacher_cache", "augment_visible_fallback", "checkpoint"),
        (1, 2, 3, 4), (False, True)
    ):
        action = dict(missing="augment_choice_screen", executed=True, decisionSource=source,
                      augmentPlan=dict(status="planned", gesture=dict(action="choose",
                                                                      target=f"augment:{slot}")))
        if conflict:
            action["shopPlan"] = {"status": "planned"}
        valid = (source != "checkpoint" and slot in (1, 2, 3) and not conflict
                 and label in (None, "khong_ro", "bang_loi"))
        report = score(action, label)
        counts["augment"] += 1
        actual = report["dispatch_counts"]
        if (actual["valid_augment_dispatches"], actual["forbidden_frame_dispatches"]) != (
                int(valid), int(not valid)):
            differences["augment"] += 1

    for reason in ("view_unverified", "context_resolution_changed"):
        for flags in ({}, BLOCKS["capture"], BLOCKS["wait"]):
            report = score(dict(flags, planningBlocked=reason), None)
            counts["board_switch"] += 1
            if report["diagnostic_slices"]["board_switch_frames"] != 1:
                differences["board_switch_with_priority"] += 1

    for gold, cost, detected in product((0, 1, 2, 3), (0, 2), (True, False)):
        report = score({"hud": dict(hudDetected=detected, gold=gold, rerollPrice=cost)}, None)
        counts["economy"] += 1
        slices = report["diagnostic_slices"]
        if (slices["free_reroll_frames"], slices["low_gold_frames"]) != (
                int(detected and cost == 0), int(detected and gold < 2 and cost != 0)):
            differences["economy"] += 1
    return {"synthetic_cases": dict(counts), "differing_checks": dict(differences)}


if __name__ == "__main__":
    result = audit()
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(int(bool(result["differing_checks"])))
