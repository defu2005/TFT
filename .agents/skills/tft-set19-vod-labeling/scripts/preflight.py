"""Report import errors from the three VOD JSON files without editing submissions."""

import argparse
from collections import Counter
import json
from pathlib import Path

from companions import (
    check_core, coverage_conflicts, observation_owner_error, validate_coverage, validate_labels, validate_projection,
)
from validate import check_event, index, read_json, validate_input

VALIDATION_ERRORS = (ValueError, OSError, KeyError, TypeError, IndexError)


def validation_error(check, *args, **kwargs):
    try:
        check(*args, **kwargs)
    except VALIDATION_ERRORS as error:
        return str(error)
    return None


def event_issues(base, frame_map):
    core = base["source"]["core"]
    bounds = core["start_frame"], core["end_frame_exclusive"]
    snapshots = index(base["snapshots"], "snapshot")
    evidence = index(base["evidence"], "evidence")
    for offset, event in enumerate(base["events"]):
        error = validation_error(check_event, event, bounds, snapshots, evidence, frame_map["pts"], True)
        if error is not None:
            fields = event if isinstance(event, dict) else {}
            yield {"index": offset, "id": fields.get("id"), "type": fields.get("type"), "error": error}


def owner_issues(labels):
    for row in labels["observations"]:
        error = observation_owner_error(row)
        if error:
            yield {**{key: row.get(key) for key in ("frame", "pts", "region", "field", "subject", "owner")},
                   "error": error}


def coverage_summary(coverage, frame_map, required_fields):
    validate_coverage(coverage, frame_map)
    start, end = coverage["core"]
    fields = coverage["fields"]
    required = tuple(dict.fromkeys(required_fields or fields))
    field_frames = end - start
    counts = Counter()
    by_field = {}
    for field in required:
        field_counts = Counter()
        if field in fields:
            for entry in fields[field]:
                left, right = entry["range"]
                field_counts[entry["status"]] += right - left
        else:
            field_counts["undeclared"] = field_frames
        by_field[field] = {
            "required_frames": field_frames,
            "frames_by_status": dict(field_counts),
            "reviewed_fraction": field_counts["reviewed"] / field_frames,
        }
        counts.update(field_counts)
    total = len(required) * field_frames
    return {
        "required_fields": len(required),
        "required_field_frames": total,
        "field_frames_by_status": dict(counts),
        "reviewed_fraction": counts["reviewed"] / total,
        "by_field": by_field,
    }


def diagnose(base, labels, coverage, frame_map, assets=None, required_fields=()):
    checks = {
        "input.json": validation_error(validate_input, base, frame_map, assets, labeling_profile=True),
        "labels.json": validation_error(validate_labels, labels, frame_map, assets),
        "coverage.json": validation_error(validate_coverage, coverage, frame_map, labels, required_fields),
        "economy_projection": validation_error(validate_projection, base, labels),
        "owned_core": validation_error(check_core, base, coverage),
    }
    report = {"valid": all(error is None for error in checks.values()), "checks": checks}
    for name, gather in (
        ("events", lambda: list(event_issues(base, frame_map))),
        ("owners", lambda: list(owner_issues(labels))),
        ("coverage_summary", lambda: coverage_summary(coverage, frame_map, required_fields)),
        ("coverage_conflicts", lambda: [
            {"field": field, "frame": frame} for field, frame in coverage_conflicts(coverage, labels)
        ]),
    ):
        try:
            report[name] = gather()
        except VALIDATION_ERRORS as error:
            report[name] = None
            report[f"{name}_error"] = str(error)
    return report



def diagnose_directory(directory, frame_map, assets=None, required_fields=()):
    documents, read_errors = {}, {}
    for name in ("input.json", "labels.json", "coverage.json"):
        try:
            documents[name] = read_json(directory / name)
        except VALIDATION_ERRORS as error:
            documents[name] = None
            read_errors[name] = f"{name}: {error}"
    report = diagnose(documents["input.json"], documents["labels.json"], documents["coverage.json"],
                      frame_map, assets, required_fields)
    for section, dependencies in (
        ("economy_projection", ("input.json", "labels.json")),
        ("owned_core", ("input.json", "coverage.json")),
    ):
        unavailable = [name for name in dependencies if name in read_errors]
        if unavailable:
            report["checks"][section] = f"requires readable {', '.join(unavailable)}"
    report["checks"].update(read_errors)
    report["valid"] = all(error is None for error in report["checks"].values())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--frame-map", type=Path, required=True)
    parser.add_argument("--required-field", action="append", default=[])
    args = parser.parse_args()
    try:
        report = diagnose_directory(args.directory, read_json(args.frame_map),
                                    args.frame_map.parent, args.required_field)
    except VALIDATION_ERRORS as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["valid"] else 1)


if __name__ == "__main__":
    main()
