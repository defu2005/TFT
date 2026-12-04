"""Score locked TFT labels with owner-sensitive fields and one-to-one events."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from companions import validate_labels
from validate import read_json


def observation_key(row):
    return row["frame"], row["region"], row["field"], row.get("subject")


def index_observations(rows):
    indexed = {observation_key(row): row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError("duplicate field observation")
    return indexed


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def case_field_counts(expected, actual):
    counts = defaultdict(Counter)
    statuses = defaultdict(Counter)
    for key, truth in expected.items():
        _, region, field, _ = key
        tag = truth.get("case_id") or "unassigned"
        if not isinstance(tag, str):
            raise ValueError("locked case_id must be text")
        bucket = tag, region, field
        prediction = actual.get(key)
        expected_status = truth["status"]
        predicted_status = prediction["status"] if prediction is not None else "missing"
        statuses[bucket][(expected_status, predicted_status)] += 1
        row = counts[bucket]
        row["expected"] += 1
        row["declared"] += prediction is not None
        row["status_correct"] += expected_status == predicted_status
        if expected_status in ("observed", "inferred"):
            row["known_expected"] += 1
            if predicted_status in ("observed", "inferred"):
                row["known_submitted"] += 1
                same_owner = truth.get("owner") == prediction.get("owner")
                row["owner_errors"] += not same_owner
                same_value = json.dumps(truth["value"], sort_keys=True) == json.dumps(prediction["value"], sort_keys=True)
                row["exact_known"] += same_owner and same_value and expected_status == predicted_status
            else:
                row["missing_or_abstained_on_known"] += 1
        elif predicted_status in ("observed", "inferred"):
            row["unsupported_known"] += 1

    return [
        {"case_id": case, "region": region, "field": field,
         **{name: counts[(case, region, field)][name] for name in (
             "expected", "declared", "status_correct", "known_expected", "known_submitted", "exact_known",
             "owner_errors", "missing_or_abstained_on_known", "unsupported_known")},
         "status_confusion": [
             {"expected": gold, "submitted": submitted, "count": size}
             for (gold, submitted), size in sorted(statuses[(case, region, field)].items())
         ]}
        for case, region, field in sorted(counts)
    ]


def score_fields(answer, submitted):
    expected = index_observations(answer)
    actual = index_observations(submitted)
    summaries = defaultdict(Counter)
    visibility_pairs = Counter()
    for key, truth in expected.items():
        prediction = actual.get(key)
        if "visibility" in truth:
            if prediction is None:
                predicted_cause = "missing"
            else:
                predicted_cause = prediction.get("visibility", "unspecified")
            visibility_pairs[truth["visibility"], predicted_cause] += 1
        group = truth.get("group", key[1])
        visible = truth["status"] == "observed"
        observed = prediction is not None and prediction["status"] == "observed"
        counters = summaries[group]
        counters["scored"] += 1
        counters["visible"] += visible
        counters["declared"] += prediction is not None
        counters["status_correct"] += prediction is not None and prediction["status"] == truth["status"]
        counters["visible_predictions"] += visible and observed
        counters["unsupported_observed"] += observed and not visible
        if visible and observed:
            same_owner = truth.get("owner") == prediction.get("owner")
            counters["owner_errors"] += not same_owner
            exact_value = json.dumps(truth["value"], sort_keys=True) == json.dumps(prediction["value"], sort_keys=True)
            counters["correct_visible"] += same_owner and exact_value

    groups = {name: dict(counts) for name, counts in summaries.items()}
    totals = Counter({key: 0 for key in (
        "scored", "visible", "declared", "status_correct", "visible_predictions",
        "unsupported_observed", "owner_errors", "correct_visible",
    )})
    for counts in summaries.values():
        totals.update(counts)
    visibility_total = sum(visibility_pairs.values())
    visibility = {}
    if visibility_total:
        correct = sum(count for (expected_cause, predicted_cause), count in visibility_pairs.items()
                      if expected_cause == predicted_cause)
        visibility = {
            "visibility_causes": {
                "expected": visibility_total,
                "correct": correct,
                "accuracy": ratio(correct, visibility_total),
                "confusion": [
                    {"expected": expected_cause, "submitted": predicted_cause, "count": count}
                    for (expected_cause, predicted_cause), count in sorted(visibility_pairs.items())
                ],
            },
        }
    return {
        **totals,
        **visibility,
        "extra_unscored": len(actual.keys() - expected.keys()),
        "declaration_coverage": ratio(totals["declared"], totals["scored"]),
        "visible_read_coverage": ratio(totals["visible_predictions"], totals["visible"]),
        "visible_read_accuracy": ratio(totals["correct_visible"], totals["visible_predictions"]),
        "by_case_field": case_field_counts(expected, actual),
        "groups": groups,
    }


def event_key(event):
    return event["type"], event.get("owner"), event.get("subject")


def match_events(truth, submitted, within_window):
    # Reassign a competing match to another usable prediction before calling it missing.
    prediction_for = {}

    def assign(i, used):
        left = truth[i]
        for j, right in enumerate(submitted):
            if j in used or event_key(left) != event_key(right):
                continue
            if not within_window(left, right):
                continue
            used.add(j)
            if j not in prediction_for or assign(prediction_for[j], used):
                prediction_for[j] = i
                return True
        return False

    for i in range(len(truth)):
        assign(i, set())
    return prediction_for


def event_counts(truth, submitted, tolerance):
    def overlaps(left, right):
        return (left["start"]["frame"] <= right["end"]["frame"] + tolerance
                and right["start"]["frame"] <= left["end"]["frame"] + tolerance)

    def endpoints_close(left, right):
        return all(abs(left[bound]["frame"] - right[bound]["frame"]) <= tolerance
                   for bound in ("start", "end"))

    detected = match_events(truth, submitted, overlaps)
    localized_matches = match_events(truth, submitted, endpoints_close)
    localized = len(localized_matches)
    correct = len(detected)

    def width(event):
        return event["end"]["frame"] - event["start"]["frame"] + 1

    endpoint_errors = []
    for submitted_index, reference_index in sorted(detected.items(), key=lambda row: row[1]):
        trial, gold = submitted[submitted_index], truth[reference_index]
        errors = {"reference_index": reference_index, "submitted_index": submitted_index}
        overlap_start = max(trial["start"]["frame"], gold["start"]["frame"])
        overlap_end = min(trial["end"]["frame"], gold["end"]["frame"])
        intersection = max(0, overlap_end - overlap_start + 1)
        errors["interval_iou"] = intersection / (width(trial) + width(gold) - intersection)
        for bound in ("start", "end"):
            for coord in ("frame", "pts"):
                if coord in trial[bound] and coord in gold[bound]:
                    errors[f"{bound}_abs_{coord}"] = abs(trial[bound][coord] - gold[bound][coord])
        endpoint_errors.append(errors)

    return {
        "expected": len(truth), "submitted": len(submitted), "matched": correct,
        "missed": len(truth) - correct, "extra": len(submitted) - correct,
        "recall": ratio(correct, len(truth)), "precision": ratio(correct, len(submitted)),
        "mean_matched_submission_width_frames": ratio(sum(width(submitted[j]) for j in detected), correct),
        "matches_wider_than_reference": sum(width(submitted[j]) > width(truth[i]) for j, i in detected.items()),
        "matched_endpoint_errors": endpoint_errors,
        "localization": {"matched": localized, "recall": ratio(localized, len(truth)),
                         "precision": ratio(localized, len(submitted))},
    }


def score_no_event_windows(windows, submitted, frame_count):
    claims = defaultdict(list)
    for event in submitted:
        if event["status"] in ("observed", "inferred"):
            claims[event["type"]].append(event)

    cases = {}
    for window in windows:
        case_id = window["case_id"]
        if not isinstance(case_id, str) or not case_id.strip() or case_id in cases:
            raise ValueError("no-event window needs a unique nonempty case_id")
        event_type = window["type"]
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError(f"{case_id}: no-event window needs an event type")
        start, end = window["range"]
        if type(start) is not int or type(end) is not int or not 0 <= start < end:
            raise ValueError(f"{case_id}: invalid half-open no-event range")
        if frame_count is not None and end > frame_count:
            raise ValueError(f"{case_id}: no-event range extends beyond source")
        filters = {key: window[key] for key in ("owner", "subject") if key in window}
        false_claims = sum(
            event["start"]["frame"] < end and start <= event["end"]["frame"]
            and all(event.get(key) == value for key, value in filters.items())
            for event in claims[event_type]
        )
        cases[case_id] = {"case_id": case_id, "type": event_type, "range": [start, end],
                          "false_claims": false_claims}
    clean = sum(case["false_claims"] == 0 for case in cases.values())
    return {"clean": clean, "registered": len(cases), "accuracy": ratio(clean, len(cases)),
            "by_case": list(cases.values())}


def score(answer, submitted, tolerance_frames=0, *, frame_count=None):
    if tolerance_frames < 0:
        raise ValueError("frame tolerance cannot be negative")
    if answer.get("source_sha256") != submitted.get("source_sha256"):
        raise ValueError("locked labels and submission refer to different sources")
    output = {"observations": score_fields(answer["observations"], submitted["observations"])}
    truth = [row for row in answer["events"] if row["status"] == "observed"]
    actual = [row for row in submitted["events"] if row["status"] == "observed"]
    counts = event_counts(truth, actual, tolerance_frames)
    counts["no_event_windows"] = score_no_event_windows(
        answer.get("no_event_windows", []), submitted["events"], frame_count,
    )
    counts["groups"] = {
        event_type: event_counts(
            [event for event in truth if event["type"] == event_type],
            [event for event in actual if event["type"] == event_type],
            tolerance_frames,
        )
        for event_type in sorted({row["type"] for row in truth + actual})
    }
    output["events"] = counts
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("locked", type=Path)
    parser.add_argument("submitted", type=Path)
    parser.add_argument("--frame-map", type=Path, required=True)
    parser.add_argument("--tolerance-frames", type=int, default=0)
    args = parser.parse_args()
    try:
        frame_map = read_json(args.frame_map)
        locked = read_json(args.locked)
        submitted = read_json(args.submitted)
        for labels in (locked, submitted):
            validate_labels(labels, frame_map, args.frame_map.parent)
        report = score(locked, submitted, args.tolerance_frames, frame_count=len(frame_map["pts"]))
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
