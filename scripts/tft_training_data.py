"""Data contracts for causal TFT behavior-cloning examples and CPU replay."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "src/data/fixtures"
DEFAULT_INPUTS = (
    *(FIXTURES / name / "input.json" for name in (
        "set19-live-roll", "set19-live-xp", "set19-live-varus", "set19-live-game2",
        "set19-independent-scarra", "set19-holdout-k3soju-shop", "set19-holdout-setsuko-xp",
        "training-synthetic",
    )),
    FIXTURES / "vod-input-v1.example.json",
)
PILOT_SPLITS = {
    "twitch/2946880569": "train",
    "twitch/2946515910": "validation",
    "twitch/2947013412": "test",
    "twitch/2947165302": "test",
}
SPLITS = ("train", "validation", "test", "synthetic")
ACTIONS = {"buy", "reroll", "buy_xp"}
ROW_VERSION = "tft.training.example.v1"
DATASET_VERSION = "tft.training.dataset.v1"
REPLAY_VERSION = "tft.training.replay.v1"

VOD_SCHEMA = json.loads((ROOT / "schemas/tft.vod.input.v1.schema.json").read_bytes())
ROW_SCHEMA = json.loads((ROOT / "schemas/tft.training.example.v1.schema.json").read_bytes())
SCHEMA_REGISTRY = Registry().with_resource(VOD_SCHEMA["$id"], Resource.from_contents(VOD_SCHEMA))
ROW_VALIDATOR = Draft202012Validator(ROW_SCHEMA, registry=SCHEMA_REGISTRY)
VOD_VALIDATOR = Draft202012Validator(VOD_SCHEMA)
STATE_VALIDATOR = Draft202012Validator(
    {"$ref": f"{VOD_SCHEMA['$id']}#/$defs/state"}, registry=SCHEMA_REGISTRY
)


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


def digest(data):
    return sha256(data).hexdigest()


def validate(validator, record, description):
    error = next(validator.iter_errors(record), None)
    if error is not None:
        raise ValueError(f"{description} {error.json_path}: {error.message}")


def index_records(items, name):
    indexed = {item["id"]: item for item in items}
    if len(items) != len(indexed):
        raise ValueError(f"duplicate {name} ID")
    return indexed


def iter_evidence_ids(value):
    if isinstance(value, dict):
        yield from value.get("evidence_ids", ())
        for child in value.values():
            yield from iter_evidence_ids(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_evidence_ids(child)


def event_start(event):
    timing = event["timing"]
    return timing["at"] if timing["kind"] == "first_visible" else timing["from"]


def event_end(event):
    timing = event["timing"]
    return (timing["settled_at"] or timing["at"]) if timing["kind"] == "first_visible" else timing["through"]


def strictly_before(left, right):
    return left["frame"] < right["frame"] and left["pts"] < right["pts"]


def after_reference(point, reference):
    return point["frame"] > reference["frame"] or point["pts"] > reference["pts"]


def validate_vod(record, filename):
    validate(VOD_VALIDATOR, record, filename)
    source = record["source"]
    core = source["core"]
    start, end = core["start_frame"], core["end_frame_exclusive"]
    if not start < end <= source["frame_count"]:
        raise ValueError("clip core is outside its frame range")
    evidence = index_records(record["evidence"], "evidence")
    snapshots = index_records(record["snapshots"], "snapshot")
    index_records(record["events"], "event")

    missing = set(iter_evidence_ids(record)) - evidence.keys()
    if missing:
        raise ValueError(f"unresolved evidence IDs: {sorted(missing)}")

    points = [item["at"] for item in evidence.values() if item["kind"] == "frame"]
    for snapshot in snapshots.values():
        if not start <= snapshot["at"]["frame"] < end:
            raise ValueError(f"snapshot {snapshot['id']} outside owned core")
        points.append(snapshot["at"])
    for event in record["events"]:
        first, last = event_start(event), event_end(event)
        if not start <= first["frame"] < end or after_reference(first, last):
            raise ValueError(f"invalid event timing for {event['id']}")
        points.extend((first, last))
        for name in ("before_snapshot_id", "after_snapshot_id"):
            if event[name] is not None and event[name] not in snapshots:
                raise ValueError(f"unresolved {name} on {event['id']}")

    pts_by_frame = {0: source["first_pts"]}
    for point in points:
        frame, pts = point["frame"], point["pts"]
        if frame >= source["frame_count"] or pts_by_frame.setdefault(frame, pts) != pts:
            raise ValueError(f"invalid or inconsistent point {point}")
    ordered = [pts for _, pts in sorted(pts_by_frame.items())]
    if any(next_pts < pts for pts, next_pts in zip(ordered, ordered[1:])):
        raise ValueError("nonmonotonic frame PTS")
    return evidence, snapshots


def project_features(snapshot, evidence):
    feature_evidence, masked = {}, []
    cutoff = snapshot["at"]

    def project(value, path):
        if isinstance(value, list):
            return [project(item, (*path, str(index))) for index, item in enumerate(value)]
        if not isinstance(value, dict):
            return value
        if "evidence_ids" in value:
            ids = value["evidence_ids"]
            framed = [evidence[item]["at"] for item in ids if evidence[item]["kind"] == "frame"]
            key = ".".join(path)
            if any(after_reference(point, cutoff) for point in framed):
                masked.append(key)
                return {"status": "untested", "value": None}
            if value["value"] is not None and not framed:
                masked.append(key)
                return {"status": "untested", "value": None}
            if ids:
                feature_evidence[key] = ids
            return {"status": value["status"], "value": project(value["value"], (*path, "value"))}
        return {name: project(item, (*path, name)) for name, item in value.items()}

    features = {name: project(value, (name,)) for name, value in snapshot.items() if name not in {"id", "at"}}
    return features, feature_evidence, sorted(masked)


def group_sources(sources):
    # Connected components keep both match aliases and every match in a VOD together.
    parents = list(range(len(sources)))

    def root(index):
        while parents[index] != index:
            index = parents[index]
        return index

    claimed = {}
    for index, (_, record) in enumerate(sources):
        kind, source = record["data_kind"], record["source"]
        properties = {"vod": source["vod_id"], "match": record["match"]["id"]}
        if kind == "vod":
            properties["media"] = source["media_sha256"]
        for field, value in properties.items():
            if value is not None:
                previous = claimed.setdefault((kind, field, value), index)
                parents[root(index)] = root(previous)

    members = defaultdict(list)
    for index, (_, record) in enumerate(sources):
        members[root(index)].append(record)

    assignments = {}
    for group, records in members.items():
        kind = records[0]["data_kind"]
        vods = sorted({record["source"]["vod_id"] for record in records})
        group_id = digest(encode([kind, *vods]))
        reserved = {PILOT_SPLITS[vod] for vod in vods if vod in PILOT_SPLITS}
        if kind == "synthetic":
            split = "synthetic"
        elif len(reserved) > 1:
            raise ValueError(f"conflicting pilot splits for connected VODs: {vods}")
        elif reserved:
            split = reserved.pop()
        else:
            bucket = int(group_id[:16], 16) % 100
            split = "train" if bucket < 70 else "validation" if bucket < 85 else "test"
        assignments[group] = (group_id, split)
    return [assignments[root(index)] for index in range(len(sources))]


def build_dataset(paths):
    sources = {}
    for path in paths:
        data = Path(path).read_bytes()
        sources.setdefault(digest(data), json.loads(data))
    if not sources:
        raise ValueError("at least one input clip is required")

    inputs = sorted(sources.items())
    tables = [validate_vod(record, input_hash) for input_hash, record in inputs]
    splits = group_sources(inputs)
    records = {split: {} for split in SPLITS}
    input_reports = []
    all_skips = Counter()
    for (input_hash, record), (group_id, split), (evidence, snapshots) in zip(inputs, splits, tables):
        source, match = record["source"], record["match"]
        clip_id = digest(encode([record["data_kind"], source["vod_id"], source["media_sha256"], source["stream_index"]]))
        skips, emitted = Counter(), 0
        for event in record["events"]:
            before = snapshots.get(event["before_snapshot_id"])
            after = snapshots.get(event["after_snapshot_id"])
            if event["type"] not in ACTIONS:
                skips["outside_action_scope"] += 1
                continue
            if event["status"] == "ambiguous":
                skips["ambiguous_action"] += 1
                continue
            if before is None:
                skips["missing_before_snapshot"] += 1
                continue
            if not strictly_before(before["at"], event_start(event)):
                skips["noncausal_before_snapshot"] += 1
                continue
            if after is not None and after_reference(event_start(event), after["at"]):
                skips["invalid_after_snapshot"] += 1
                continue
            row_id = digest(encode([clip_id, match["id"], match["pov_player_id"], event["id"], event_start(event)]))
            features, feature_evidence, masked = project_features(before, evidence)
            used_ids = set(iter_evidence_ids(match))
            used_ids.update(iter_evidence_ids(event))
            if after is not None:
                used_ids.update(iter_evidence_ids(after))
            for ids in feature_evidence.values():
                used_ids.update(ids)
            row = {
                "schema_version": ROW_VERSION,
                "id": row_id,
                "split": split,
                "provenance": {
                    "data_kind": record["data_kind"], "vod_id": source["vod_id"], "vod_url": source["vod_url"],
                    "group_id": group_id, "clip_id": clip_id, "media_sha256": source["media_sha256"],
                    "match_id": match["id"], "pov_player_id": match["pov_player_id"], "set": match["set"],
                    "patch": match["patch"], "time_base": source["time_base"], "vod_anchor": source["vod_anchor"],
                    "event_id": event["id"], "before_snapshot_id": before["id"], "before_at": before["at"],
                    "feature_evidence": feature_evidence, "masked_features": masked,
                    "evidence": [evidence[item] for item in sorted(used_ids | set(iter_evidence_ids(source)))],
                },
                "features": features,
                "label": {
                    "action": event["type"], "status": event["status"], "timing": event["timing"],
                    "evidence_ids": event["evidence_ids"], "details": event["details"], "reason": event["reason"],
                    "after": after,
                },
            }
            validate(ROW_VALIDATOR, row, row_id)
            previous = records[split].get(row_id)
            if previous is not None:
                if previous != row:
                    raise ValueError(f"conflicting rows for decision {row_id}")
                skips["duplicate_decision"] += 1
                continue
            records[split][row_id] = row
            emitted += 1
        all_skips.update(skips)
        input_reports.append({
            "sha256": input_hash, "clip_id": clip_id, "vod_id": source["vod_id"], "match_id": match["id"],
            "patch": match["patch"]["value"], "group_id": group_id, "split": split, "events": len(record["events"]),
            "examples": emitted, "skipped": dict(skips),
        })

    records = {split: sorted(items.values(), key=lambda item: item["id"]) for split, items in records.items()}
    manifest = {
        "schema_version": DATASET_VERSION,
        "example_schema_version": ROW_VERSION,
        "sources": input_reports,
        "skipped": dict(all_skips),
        "splits": {
            split: {
                "examples": len(rows), "file": f"{split}.jsonl",
                "sha256": digest(b"".join(map(encode, rows))),
                "vod_ids": sorted({item["vod_id"] for item in input_reports if item["split"] == split}),
                "actions": dict(Counter(row["label"]["action"] for row in rows)),
                "label_statuses": dict(Counter(row["label"]["status"] for row in rows)),
            }
            for split, rows in records.items()
        },
    }
    return records, manifest


def export_dataset(output, paths):
    records, manifest = build_dataset(paths)
    output.mkdir(parents=True)
    for split, rows in records.items():
        (output / f"{split}.jsonl").write_bytes(b"".join(map(encode, rows)))
    (output / "manifest.json").write_bytes(encode(manifest))
    return manifest


def load_dataset(dataset, manifest, splits):
    if manifest.get("schema_version") != DATASET_VERSION:
        raise ValueError("unsupported dataset schema")
    rows = []
    group_splits, vod_splits, match_splits, row_ids = {}, {}, {}, set()
    # Check all split files, including file identity, before replaying requested splits.
    for split in SPLITS:
        expected = manifest["splits"][split]
        data = (dataset / f"{split}.jsonl").read_bytes()
        if digest(data) != expected["sha256"]:
            raise ValueError(f"checksum mismatch for {split}.jsonl")
        lines = data.splitlines()
        if len(lines) != expected["examples"]:
            raise ValueError(f"row count mismatch for {split}.jsonl")
        for line in lines:
            row = json.loads(line)
            validate(ROW_VALIDATOR, row, f"{split}.jsonl")
            origin = row["provenance"]
            if row["split"] != split or row["id"] in row_ids:
                raise ValueError(f"incorrect split or duplicate example in {split}.jsonl")
            row_ids.add(row["id"])
            for field, assigned in (("group_id", group_splits), ("vod_id", vod_splits), ("match_id", match_splits)):
                key = (origin["data_kind"], origin[field])
                if key[1] is not None and assigned.setdefault(key, split) != split:
                    raise ValueError(f"{field} crosses splits: {key[1]}")
            if split in splits:
                rows.append(row)
    return rows


def verify_replay_features(row, evidence):
    origin, features = row["provenance"], row["features"]
    cutoff = origin["before_at"]
    feature_evidence = origin["feature_evidence"]
    masked = set(origin["masked_features"])
    visited = set()

    def restore(value, path):
        if isinstance(value, list):
            return [restore(item, (*path, str(index))) for index, item in enumerate(value)]
        if not isinstance(value, dict):
            return value
        if "status" not in value:
            return {name: restore(item, (*path, name)) for name, item in value.items()}

        key = ".".join(path)
        visited.add(key)
        ids = feature_evidence.get(key, [])
        if key in masked and (value != {"status": "untested", "value": None} or ids):
            raise ValueError(f"masked feature has a value or active evidence for {key}")
        if value.keys() != {"status", "value"}:
            raise ValueError(f"unexpected feature observation fields for {key}")
        if any(item not in evidence for item in ids):
            raise ValueError(f"unresolved feature evidence for {key}")
        framed = [evidence[item]["at"] for item in ids if evidence[item]["kind"] == "frame"]
        if any(after_reference(point, cutoff) for point in framed):
            raise ValueError(f"late feature evidence for {key}")
        if value["value"] is not None and not framed:
            raise ValueError(f"missing frame evidence for {key}")
        return {
            "status": value["status"], "value": restore(value["value"], (*path, "value")),
            "evidence_ids": ids, "reason": None if value["status"] == "observed" else "Replay validation",
        }

    state = restore(features, ())
    state.update(id=origin["before_snapshot_id"], at=cutoff)
    validate(STATE_VALIDATOR, state, row["id"])
    if (masked | feature_evidence.keys()) - visited:
        raise ValueError(f"unresolved feature paths in replay row {row['id']}")


def observed_value(reading):
    return reading["value"] if reading and reading["status"] == "observed" else None


def replay_economy(features, label):
    before = features["self"]
    after = label["after"]["self"] if label["after"] is not None else {}
    price = observed_value(label["details"].get("price"))
    gold_before = observed_value(before["gold"])
    gold_after = observed_value(after.get("gold"))
    if gold_after is None:
        gold_after = observed_value(label["details"].get("gold_after"))
    expected = gold_before - price if gold_before is not None and price is not None else None
    status = "unknown"
    if expected is not None and gold_after is not None:
        status = "matched" if expected == gold_after else "mismatch"

    xp_before = observed_value(before["xp"])
    xp_after = observed_value(after.get("xp"))
    level = observed_value(before["level"])
    xp_delta = None
    if xp_before is not None and xp_after is not None and level is not None and level == observed_value(after.get("level")):
        xp_delta = xp_after["current"] - xp_before["current"]

    return {
        "gold_transaction": {
            "price": price, "before": gold_before, "after": gold_after, "expected_after": expected, "status": status,
        },
        "xp_delta_same_level": xp_delta,
    }


def replay_row(row):
    origin, label = row["provenance"], row["label"]
    cutoff = origin["before_at"]
    start = event_start({"timing": label["timing"]})
    if not strictly_before(cutoff, start):
        raise ValueError(f"noncausal replay row {row['id']}")
    evidence = index_records(origin["evidence"], "exported evidence")
    verify_replay_features(row, evidence)

    bench = row["features"]["self"]["bench"]
    full = False
    if bench["status"] == "observed" and bench["value"]["enumeration"] == "complete":
        roster = bench["value"]
        owner = roster["owner_id"]
        slots = {
            unit["position"]["value"]["slot"] for unit in roster["units"]
            if unit["position"]["status"] == "observed" and unit["position"]["value"]["zone"] == "bench"
        }
        full = (
            owner["status"] == "observed" and owner["value"] == origin["pov_player_id"]
            and len(roster["units"]) == 9 and slots == set(range(9))
        )
    return {
        "id": row["id"], "clip_id": origin["clip_id"], "vod_id": origin["vod_id"],
        "data_kind": origin["data_kind"], "split": row["split"], "event_id": origin["event_id"],
        "before_at": cutoff, "action_at": start, "action": label["action"], "status": label["status"],
        "bench_full": full, "masked_features": origin["masked_features"],
        **replay_economy(row["features"], label),
    }


def run_replay(dataset, output, seed=19, splits=SPLITS):
    requested = tuple(splits)
    splits = tuple(split for split in SPLITS if split in requested)
    if not splits or any(split not in SPLITS for split in requested):
        raise ValueError("choose at least one known split")
    job = {
        "schema_version": REPLAY_VERSION,
        "input": {},
        "config": {"device": "cpu", "seed": seed, "splits": list(splits)},
        "outputs": {},
    }
    output.mkdir(parents=True)
    try:
        manifest_bytes = (dataset / "manifest.json").read_bytes()
        job["input"]["dataset_manifest_sha256"] = digest(manifest_bytes)
        manifest = json.loads(manifest_bytes)
        rows = load_dataset(dataset, manifest, splits)
        job["input"]["source_sha256"] = [item["sha256"] for item in manifest["sources"] if item["split"] in splits]
        job["input"]["split_sha256"] = {split: manifest["splits"][split]["sha256"] for split in splits}
        rows.sort(key=lambda row: (
            digest(encode([seed, row["provenance"]["clip_id"]])),
            row["provenance"]["before_at"]["pts"], row["id"],
        ))
        replayed = [replay_row(row) for row in rows]
        result = b"".join(map(encode, replayed))
        (output / "replay.jsonl").write_bytes(result)
        job["outputs"]["replay.jsonl"] = {"sha256": digest(result), "rows": len(replayed)}
        synthetic = [item for item in replayed if item["data_kind"] == "synthetic"]
        job["summary"] = {
            "real_clips": len({item["clip_id"] for item in replayed if item["data_kind"] == "vod"}),
            "synthetic_checks": {
                "roll": sum(
                    item["action"] == "reroll" and item["gold_transaction"]["status"] == "matched"
                    for item in synthetic
                ),
                "xp": sum(
                    item["action"] == "buy_xp" and item["xp_delta_same_level"] == 4
                    and item["gold_transaction"]["status"] == "matched" for item in synthetic
                ),
                "bench_full": sum(item["bench_full"] for item in synthetic),
                "late_observation": sum(bool(item["masked_features"]) for item in synthetic),
            },
        }
        job["status"] = "completed"
    except (KeyError, OSError, ValueError) as error:
        job["status"] = "failed"
        job["error"] = str(error)
        raise
    finally:
        (output / "job.json").write_bytes(encode(job))
    return job


def export_main():
    parser = argparse.ArgumentParser(description="Export causal TFT examples from locked VOD inputs.")
    parser.add_argument("--input", type=Path, action="append", help="VOD input JSON, repeat to override pilot inputs")
    parser.add_argument("--output", type=Path, required=True, help="new output directory")
    args = parser.parse_args()
    try:
        manifest = export_dataset(args.output, args.input or DEFAULT_INPUTS)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({split: details["examples"] for split, details in manifest["splits"].items()}, sort_keys=True))


def replay_main():
    parser = argparse.ArgumentParser(description="Replay timestamped training examples on CPU.")
    parser.add_argument("--dataset", type=Path, required=True, help="exported dataset directory")
    parser.add_argument("--output", type=Path, required=True, help="new job directory")
    parser.add_argument("--seed", type=int, default=19, help="seed for deterministic clip order")
    parser.add_argument("--split", choices=SPLITS, action="append", help="select replay splits, repeat for multiple")
    args = parser.parse_args()
    try:
        job = run_replay(args.dataset, args.output, args.seed, args.split or SPLITS)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(job["summary"], sort_keys=True))
