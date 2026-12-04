"""Plan bounded VOD reviews and assemble their semantic coverage."""

import argparse
from collections import Counter
import json
from pathlib import Path

from companions import require_text, validate_coverage
from validate import file_sha256, read_json


def plan_windows(manifest, frame_map, max_frames, context_frames):
    pts = frame_map["pts"]
    start, end = manifest["core"]
    source_hash = manifest["source"]["sha256"]
    if (source_hash != frame_map["media_sha256"] or manifest["time_base"] != frame_map["time_base"]
            or manifest["frames_decoded"] != len(pts)):
        raise ValueError("run manifest differs from the source frame map")
    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(pts)
            or max_frames < 1 or context_frames < 0):
        raise ValueError("invalid match core or window size")

    fields = manifest["required_fields"]
    for field in fields:
        require_text(field, "required field")
    if not fields or len(fields) != len(set(fields)):
        raise ValueError("required fields must be nonempty and unique")
    transports = frame_map["transports"]
    windows = []
    for left in range(start, end, max_frames):
        right = min(left + max_frames, end)
        context = max(0, left - context_frames), min(len(pts), right + context_frames)
        parts = []
        cursor = context[0]
        for part in transports:
            first, until = part["source_frame_range"]
            overlap_start, overlap_end = max(first, context[0]), min(until, context[1])
            if overlap_start >= overlap_end:
                continue
            if overlap_start != cursor:
                raise ValueError(f"verified transports leave a gap or overlap at frame {cursor}")
            parts.append(part)
            cursor = overlap_end
        if cursor != context[1]:
            raise ValueError(f"verified transports leave a gap from frame {cursor} to {context[1]}")
        images = [row for row in frame_map.get("images", []) if context[0] <= row["frame"] < context[1]]
        windows.append({
            "id": f"frames-{left:06d}-{right:06d}",
            "core": [left, right],
            "context": list(context),
            "core_first_last_pts": [pts[left], pts[right - 1]],
            "transports": parts,
            "images_for_path_b": images,
        })
    return {
        "source_sha256": source_hash,
        "frames_decoded": len(pts),
        "time_base": frame_map["time_base"],
        "core": [start, end],
        "required_fields": fields,
        "windows": windows,
    }


def assemble_coverage(plan, submissions, frame_map):
    fields = plan["required_fields"]
    windows = {tuple(window["core"]): window["id"] for window in plan["windows"]}
    by_core = {}
    for coverage in submissions:
        validate_coverage(coverage, frame_map, required_fields=fields)
        core = tuple(coverage["core"])
        if core not in windows:
            raise ValueError(f"coverage core {core} was not planned")
        if core in by_core:
            raise ValueError(f"multiple submissions for planned core {core}")
        by_core[core] = coverage

    extras = set().union(*(coverage["fields"] for coverage in by_core.values())) - set(fields)
    merged = {field: [] for field in (*fields, *sorted(extras))}
    required = set(fields)
    total_by_status = Counter()
    missing_windows = []
    for core, window_id in windows.items():
        coverage = by_core.get(core)
        if coverage is None:
            missing_windows.append(window_id)
        for field, ledger in merged.items():
            entries = coverage["fields"].get(field) if coverage else None
            if entries is None:
                entries = [{"range": list(core), "status": "unreviewed", "reason": "No window coverage for this field."}]
            if field in required:
                for entry in entries:
                    left, right = entry["range"]
                    total_by_status[entry["status"]] += right - left
            ledger.extend(entries)

    result = {
        "source_sha256": plan["source_sha256"],
        "core": plan["core"],
        "frames_decoded": plan["frames_decoded"],
        "fields": merged,
    }
    validate_coverage(result, frame_map, required_fields=fields)
    return result, {
        "submitted_windows": len(by_core),
        "required_windows": len(windows),
        "missing_windows": missing_windows,
        "required_field_frames": len(fields) * (plan["core"][1] - plan["core"][0]),
        "field_frames_by_status": dict(total_by_status),
    }


def window_manifest(plan, window_id):
    window = next((item for item in plan["windows"] if item["id"] == window_id), None)
    if window is None:
        raise ValueError(f"unknown review window: {window_id}")
    start, end = window["core"]
    context_start, context_end = window["context"]
    fields = plan["required_fields"]
    return {
        **window,
        "source_sha256": plan["source_sha256"],
        "time_base": plan["time_base"],
        "frames_decoded": plan["frames_decoded"],
        "required_fields": fields,
        "coverage_header": {
            "source_sha256": plan["source_sha256"],
            "core": window["core"],
            "frames_decoded": plan["frames_decoded"],
        },
        "context_frame_count": context_end - context_start,
        "required_field_frames": (end - start) * len(fields),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--frame-map", type=Path, required=True)
    parser.add_argument("--max-frames", type=int, default=1800)
    parser.add_argument("--context-frames", type=int, default=120)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--coverage", type=Path, action="append", default=[],
                      help="A returned window coverage.json; repeat to assemble coverage.")
    mode.add_argument("--window", metavar="ID", help="Write one standalone window manifest for upload.")
    args = parser.parse_args()
    try:
        frame_map = read_json(args.frame_map)
        plan = plan_windows(read_json(args.manifest), frame_map, args.max_frames, args.context_frames)
        pins = {"manifest_sha256": file_sha256(args.manifest), "frame_map_sha256": file_sha256(args.frame_map)}
        if args.coverage:
            coverage, summary = assemble_coverage(plan, map(read_json, args.coverage), frame_map)
            print(json.dumps({"coverage": coverage, "summary": summary, **pins}, indent=2))
        elif args.window:
            print(json.dumps({**window_manifest(plan, args.window), **pins}, indent=2))
        else:
            print(json.dumps({**plan, **pins}, indent=2))
    except (OSError, TypeError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
