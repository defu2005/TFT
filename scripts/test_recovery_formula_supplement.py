"""Synthetic acceptance cases for the two corrections, leaving all frozen tests intact."""
from itertools import product
import json
from pathlib import Path

import pytest

import runner_recovery_metrics as metrics

PIN = "5e53bb057731c9b58c3492c92db65e464a0387b8b2027912583c33494ba147cb"
ROOT = Path(__file__).resolve().parents[1]


def event(frame, **fields):
    return dict(frame=frame, roundId="2-1", captureMonotonicSeconds=frame / 2) | fields


def test_frozen_expectations_and_parent_specs():
    assert metrics.sha256_lf_file(metrics.FORMULA_SUPPLEMENT) == PIN
    rules = json.loads(metrics.FORMULA_SUPPLEMENT.read_bytes())
    assert rules["changed_expectations"] == []
    for name, digest in rules["frozen_sha256_lf"].items():
        assert metrics.sha256_lf_file(ROOT / name) == digest, name


def test_supplement_reported_even_for_empty_rows_and_rejects_drift(tmp_path, monkeypatch):
    report = metrics.evaluate_recovery_rows([event(1, row=400), event(1, row=401)])
    for item in (report, *report["by_row"].values(), metrics.evaluate_recovery_rows([])):
        assert item["formula_supplement_sha256"] == PIN
    altered = tmp_path / "altered.json"
    altered.write_bytes(b"{}")
    monkeypatch.setattr(metrics, "FORMULA_SUPPLEMENT", altered)
    for score in (metrics.evaluate_recovery_rows, metrics.evaluate_recovery_stream):
        with pytest.raises(ValueError, match="supplement"):
            score([])


@pytest.mark.parametrize("reason", ["context_resolution_changed", "view_unverified"])
def test_switch_is_a_union_not_a_reclassification(reason):
    rows = [event(1, missing=reason, planningBlocked=reason),
            event(2, missing="capture_timeout", planningBlocked=reason),
            event(3, missing=reason, recovery={"status": "waiting"}),
            event(4, missing="observation_only", planningBlocked=reason),
            event(5, missing="phase_unverified")]
    report = metrics.evaluate_recovery_stream(rows)
    assert report["diagnostic_slices"]["board_switch_frames"] == 4
    assert report["legacy_v3"]["board_switch_frames"] == 1
    categories = report["blocking_counts"]
    assert sum(categories.values()) == 5
    for category in ("view_unverified", "capture_blocked", "recovery_waiting",
                     "observation_only", "phase_unverified"):
        assert categories[category] == 1


def test_distinct_rounds_and_missing_ids():
    frames = [event(1, missing="observation_only"),
              event(2, missing="observation_only"),
              event(3, missing="observation_only", roundId="2-2"),
              event(4, roundId="2-2"),  # open frame, no decision, no active block
              event(5, roundId="2-3", missing="augment_choice_screen"),
              event(6, roundId="2-3", decision={"proposal": "hold"}),
              event(7, roundId="2-4", missing="other"),
              event(8, roundId=None, missing="observation_only")]
    report = metrics.evaluate_recovery_stream(frames, eye_labels={str(i): "chuan_bi" for i in range(1, 9)})
    r = report["round_summary"]
    assert (r["verified_planning_rounds"], r["rounds_lost_control"]) == (4, 3)
    assert (r["control_eligible_rounds"], r["control_eligible_rounds_lost"]) == (3, 1)
    assert r["verified_observation_only_frames"] == 4 and r["observation_only_rounds"] == 1
    assert r["frames_missing_round_id"] == 1 and not r["round_control_complete"]
    assert report["legacy_v3"]["rounds_lost_control"] == 0


def test_two_frame_cross_product_independent_oracle():
    # Columns: fields, closed or abstain, verified decision if planning, observation, old block.
    variants = [
        ({}, False, False, False, False),
        ({"decision": {"proposal": "hold"}}, False, True, False, False),
        ({"decision": {"proposal": "buy_1"}}, False, True, False, False),
        ({"decision": {"proposal": "abstain"}}, True, False, False, True),
        ({"decision": {"proposal": ""}}, True, False, False, True),
        ({"missing": "observation_only"}, True, False, True, False),
        ({"missing": "augment_choice_screen"}, True, False, False, False),
        ({"missing": "no_match"}, True, False, False, False),
        ({"missing": "phase_unverified"}, True, False, False, True),
        ({"planningBlocked": "view_unverified", "decision": {"proposal": "hold"}},
         True, False, False, True),
    ]
    combinations = list(product((None, "khong_ro", "giao_tranh", "chuan_bi"), variants))
    for case in product(combinations, repeat=2):
        frames = [event(i, **v[0]) for i, (_, v) in enumerate(case)]
        labels = {str(i): label for i, (label, _) in enumerate(case) if label}
        report = metrics.evaluate_recovery_stream(frames, eye_labels=labels)
        planning = [v for label, v in case if label == "chuan_bi"]
        active = [v for v in planning if not v[3]]
        valid = any(v[2] for v in planning)
        old = bool(planning) and any(v[4] for _, v in case) and not valid
        r = report["round_summary"]
        assert r["verified_planning_rounds"] == int(bool(planning)), case
        assert r["control_eligible_rounds"] == int(bool(active)), case
        assert r["observation_only_rounds"] == int(bool(planning) and not active), case
        assert r["verified_observation_only_frames"] == len(planning) - len(active), case
        assert report["legacy_v3"]["rounds_lost_control"] == int(old), case
        assert report["rounds_lost_control"] == r["rounds_lost_control"] == int(
            any(v[1] for v in planning) and not valid), case
        assert r["control_eligible_rounds_lost"] == int(any(v[1] for v in active) and not valid), case


@pytest.mark.parametrize("path", [metrics.METRICS_SPEC_V1_PATH, metrics.METRICS_SPEC_V2_PATH])
def test_explicit_historical_specs_keep_previous_results(path):
    rows = [event(1, missing="observation_only"), event(2, roundId="2-2", missing="capture_timeout",
                                                       planningBlocked="view_unverified")]
    report = metrics.evaluate_recovery_stream(rows, eye_labels={"1": "chuan_bi"}, spec_path=path)
    assert "formula_supplement_sha256" not in report and "legacy_v3" not in report
    assert report["rounds_lost_control"] == 0
    assert report["diagnostic_slices"]["board_switch_frames"] == 0


def test_unlabeled_or_uncertain_blocks_cannot_lose_a_round():
    frames = [event(1), event(2, missing="phase_unverified"), event(3, decision={"proposal": "abstain"})]
    report = metrics.evaluate_recovery_stream(frames, eye_labels={"1": "chuan_bi", "3": "khong_ro"})
    assert report["rounds_lost_control"] == report["round_summary"]["control_eligible_rounds_lost"] == 0
    assert report["legacy_v3"]["rounds_lost_control"] == 1
    assert report["eye_accounting"]["eye_unverified_total"] == 2
