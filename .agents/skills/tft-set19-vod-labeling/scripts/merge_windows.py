"""Merge validated TFT window outputs into a match with original source timing."""

import argparse
from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from companions import check_core, validate_coverage, validate_labels, validate_projection
from review_batch import assemble_coverage, plan_windows
from validate import event_bounds, read_json, validate_input


OUTPUT_NAMES = ("input.json", "labels.json", "coverage.json")


def check_documents(base, labels, coverage, frame_map, assets, fields):
    validate_input(base, frame_map, assets, labeling_profile=True)
    validate_labels(labels, frame_map, assets)
    validate_coverage(coverage, frame_map, labels, fields)
    validate_projection(base, labels)
    check_core(base, coverage)


def without_evidence(node):
    if isinstance(node, dict):
        return {key: without_evidence(value) for key, value in node.items() if key != "evidence_ids"}
    if isinstance(node, list):
        return [without_evidence(value) for value in node]
    return node


def qualify_input(base, window_id):
    def prefix(identifier):
        return f"{window_id}:{identifier}"

    def replace_evidence(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "evidence_ids":
                    node[key] = [prefix(identifier) for identifier in value]
                else:
                    replace_evidence(value)
        elif isinstance(node, list):
            for value in node:
                replace_evidence(value)

    result = deepcopy(base)
    replace_evidence(result)
    for group in ("evidence", "snapshots", "events"):
        for item in result[group]:
            item["id"] = prefix(item["id"])
    for event in result["events"]:
        for key in ("before_snapshot_id", "after_snapshot_id"):
            if event[key] is not None:
                event[key] = prefix(event[key])
    return result


def merge_windows(plan, submissions, frame_map, assets):
    by_core = {}
    for base, labels, coverage in submissions:
        core = tuple(coverage["core"])
        if core in by_core:
            raise ValueError(f"multiple submissions for planned core {core}")
        by_core[core] = (base, labels, coverage)
    coverage, summary = assemble_coverage(plan, (entry[2] for entry in by_core.values()), frame_map)
    if summary["missing_windows"]:
        raise ValueError(f"missing windows: {', '.join(summary['missing_windows'])}")

    merged_base = None
    merged_labels = {"source_sha256": plan["source_sha256"], "observations": [], "events": []}
    past_events = defaultdict(list)
    fields = plan["required_fields"]
    pts = frame_map["pts"]
    for window in plan["windows"]:
        start, end = window["core"]
        _, context_end = window["context"]
        raw_base, labels, ledger = by_core[(start, end)]
        try:
            check_documents(raw_base, labels, ledger, frame_map, assets, fields)
        except (KeyError, OSError, TypeError, ValueError) as error:
            raise ValueError(f"{window['id']}: {error}") from error
        if any(not start <= row["frame"] < end for row in labels["observations"]):
            raise ValueError(f"{window['id']}: observation outside owned core")
        for event in raw_base["events"]:
            if event_bounds(event["timing"], pts)[1] >= context_end:
                raise ValueError(f"{window['id']}: Coach event extends beyond context")
        for event in labels["events"]:
            earliest, latest = event["start"]["frame"], event["end"]["frame"]
            if not start <= earliest < end or latest >= context_end:
                raise ValueError(f"{window['id']}: companion event lies outside owned core or context")
            identity = (event["type"], event.get("owner"), event.get("subject"))
            for prior_window, prior_end in past_events[identity]:
                if prior_window != window["id"] and earliest <= prior_end:
                    raise ValueError(f"{window['id']}: reconcile overlapping {identity} event with {prior_window}")
            past_events[identity].append((window["id"], latest))

        current = qualify_input(raw_base, window["id"])
        current["source"]["core"] = {"start_frame": plan["core"][0], "end_frame_exclusive": plan["core"][1]}
        if merged_base is None:
            merged_base = current
        else:
            for key in ("schema_version", "data_kind", "source", "producer", "match"):
                if without_evidence(merged_base[key]) != without_evidence(current[key]):
                    raise ValueError(f"{window['id']}: conflicting {key} header")
            for group in ("evidence", "snapshots", "events"):
                merged_base[group].extend(current[group])
        for group in ("observations", "events"):
            merged_labels[group].extend(labels[group])

    check_documents(merged_base, merged_labels, coverage, frame_map, assets, fields)
    return merged_base, merged_labels, coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--frame-map", type=Path, required=True)
    parser.add_argument("--max-frames", type=int, default=1800)
    parser.add_argument("--context-frames", type=int, default=120)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("directories", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        assets = args.frame_map.resolve().parent
        frame_map = read_json(args.frame_map)
        plan = plan_windows(read_json(args.manifest), frame_map, args.max_frames, args.context_frames)
        if args.out.exists():
            raise ValueError("choose a new output directory")
        submissions = ([read_json(path / name) for name in OUTPUT_NAMES] for path in args.directories)
        result = merge_windows(plan, submissions, frame_map, assets)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.out.parent) as temporary:
            stage = Path(temporary) / "result"
            stage.mkdir()
            for name, document in zip(OUTPUT_NAMES, result):
                (stage / name).write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            stage.rename(args.out)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Verified and merged {len(plan['windows'])} windows.")


if __name__ == "__main__":
    main()
