"""Report import errors from the three VOD JSON files without editing submissions."""

import argparse
from collections import Counter
import json
from pathlib import Path

from companions import (
    check_core, coverage_conflicts, observation_owner_error, validate_coverage, validate_labels, validate_projection,
)
from validate import check_event, file_sha256, index, read_json, validate_input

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
    by_visibility = Counter()
    by_field = {}
    for field in required:
        field_counts = Counter()
        field_visibility = Counter()
        if field in fields:
            for entry in fields[field]:
                left, right = entry["range"]
                field_counts[entry["status"]] += right - left
                if "visibility" in entry:
                    field_visibility[entry["visibility"]] += right - left
        else:
            field_counts["undeclared"] = field_frames
        by_field[field] = {
            "required_frames": field_frames,
            "frames_by_status": dict(field_counts),
            "reviewed_fraction": field_counts["reviewed"] / field_frames,
        }
        if field_visibility:
            by_field[field]["obscured_frames_by_visibility"] = dict(field_visibility)
        counts.update(field_counts)
        by_visibility.update(field_visibility)
    total = len(required) * field_frames
    return {
        "required_fields": len(required),
        "required_field_frames": total,
        "field_frames_by_status": dict(counts),
        **({"obscured_field_frames_by_visibility": dict(by_visibility)} if by_visibility else {}),
        "reviewed_fraction": counts["reviewed"] / total,
        "by_field": by_field,
    }


def check_registered_core(coverage, labels, core):
    if coverage["core"] != list(core):
        raise ValueError(f"submitted core {coverage['core']} differs from registered core {list(core)}")
    if not isinstance(labels, dict):
        raise ValueError("registered scope requires readable labels.json")
    start, end = core
    for row in labels["observations"]:
        if not start <= row["frame"] < end:
            raise ValueError(f"observation at frame {row['frame']} falls outside registered core")
    for event in labels["events"]:
        if not start <= event["start"]["frame"] < end:
            raise ValueError(f"event starts at frame {event['start']['frame']} outside registered core")


def registered_scope(manifest, frame_map_path, frame_map):
    frame_map_hash = manifest.get("frame_map_sha256")
    if frame_map_hash is None:
        pins = [row["sha256"] for row in manifest["common_files"] if row["filename"] == "frame-map.json"]
        if len(pins) != 1:
            raise ValueError("run manifest needs one pinned frame map")
        frame_map_hash = pins[0]
    if file_sha256(frame_map_path) != frame_map_hash:
        raise ValueError("frame map SHA-256 differs from the run manifest")
    source_hash = manifest["source_sha256"] if "source_sha256" in manifest else manifest["source"]["sha256"]
    if (source_hash != frame_map["media_sha256"] or manifest["time_base"] != frame_map["time_base"]
            or manifest["frames_decoded"] != len(frame_map["pts"])):
        raise ValueError("run manifest source differs from the frame map")
    start, end = manifest["core"]
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(frame_map["pts"]):
        raise ValueError("run manifest has an invalid registered core")
    fields = manifest["required_fields"]
    if not fields or not all(isinstance(field, str) and field.strip() for field in fields) or len(fields) != len(set(fields)):
        raise ValueError("run manifest requires unique nonempty coverage fields")
    return fields, (start, end)


def diagnose(base, labels, coverage, frame_map, assets=None, required_fields=(), *,
             registered_core=None, per_frame=False):
    checks = {
        "input.json": validation_error(validate_input, base, frame_map, assets, labeling_profile=True),
        "labels.json": validation_error(validate_labels, labels, frame_map, assets, per_frame=per_frame),
        "coverage.json": validation_error(validate_coverage, coverage, frame_map, labels, required_fields),
        "economy_projection": validation_error(validate_projection, base, labels),
        "owned_core": validation_error(check_core, base, coverage),
    }
    if registered_core is not None:
        checks["registered_core"] = validation_error(check_registered_core, coverage, labels, registered_core)
    if per_frame:
        checks["per_frame_review"] = validation_error(
            validate_coverage, coverage, frame_map, labels, required_fields, per_frame=True
        )
    report = {"valid": all(error is None for error in checks.values()), "checks": checks}
    if registered_core is not None:
        report["registered_scope"] = {
            "core": list(registered_core),
            "required_fields": list(required_fields),
            "required_field_frames": len(required_fields) * (registered_core[1] - registered_core[0]),
        }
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



def diagnose_directory(directory, frame_map, assets=None, required_fields=(), *,
                       registered_core=None, per_frame=False):
    documents, read_errors = {}, {}
    for name in ("input.json", "labels.json", "coverage.json"):
        try:
            documents[name] = read_json(directory / name)
        except VALIDATION_ERRORS as error:
            documents[name] = None
            read_errors[name] = f"{name}: {error}"
    report = diagnose(documents["input.json"], documents["labels.json"], documents["coverage.json"],
                      frame_map, assets, required_fields, registered_core=registered_core, per_frame=per_frame)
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
    parser.add_argument("--run-manifest", type=Path, help="Enforce the registered frame map, core and coverage fields.")
    parser.add_argument("--per-frame", action="store_true",
                        help="Require a matching evidenced reading at every frame of every required field.")
    args = parser.parse_args()
    try:
        frame_map = read_json(args.frame_map)
        required, core = args.required_field, None
        per_frame = args.per_frame
        if args.run_manifest:
            manifest = read_json(args.run_manifest)
            required, core = registered_scope(manifest, args.frame_map, frame_map)
            per_frame = per_frame or manifest.get("review_mode") == "per_frame"
            if args.required_field and set(args.required_field) != set(required):
                raise ValueError("--required-field must agree with the registered manifest")
        report = diagnose_directory(args.directory, frame_map, args.frame_map.parent, required,
                                    registered_core=core, per_frame=per_frame)
    except VALIDATION_ERRORS as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["valid"] else 1)


if __name__ == "__main__":
    main()
