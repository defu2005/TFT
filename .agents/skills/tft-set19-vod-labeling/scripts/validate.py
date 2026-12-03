"""Validate the pinned Coach v1 contract against source frame evidence."""

import argparse
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).with_name("tft.vod.input.v1.schema.json")
EVENT_DETAILS = {
    "buy": ("shop_slot", "gold_before", "gold_after"),
    "sell": ("unit_track_id", "gold_before", "gold_after"),
    "reroll": ("price", "gold_before", "gold_after"),
    "buy_xp": ("gold_before", "gold_after"),
    "level_up": ("actor_id",),
    "upgrade": ("unit_track_id",),
    "move": ("unit_track_id", "position_before", "position_after"),
    "equip": ("unit_track_id", "identity"),
    "craft": ("identity",),
    "scout_start": ("target_id",),
    "scout_end": ("actor_id",),
    "round_change": (),
    "augment_reveal": ("actor_id",),
    "augment_reroll": ("augment_slot",),
    "augment_selection": ("augment_slot", "identity"),
    "combat_start": ("actor_id", "target_id"),
    "combat_result": ("actor_id", "result"),
    "cast": ("unit_track_id", "ability"),
    "ui_change": (),
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def file_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def index(rows, label):
    indexed = {row["id"]: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError(f"duplicate {label} ID")
    return indexed


def observations(node):
    if isinstance(node, dict):
        if {"status", "value", "evidence_ids"} <= node.keys():
            yield node
        for item in node.values():
            yield from observations(item)
    elif isinstance(node, list):
        for item in node:
            yield from observations(item)


def references(node):
    if isinstance(node, dict):
        yield from node.get("evidence_ids", ())
        for item in node.values():
            yield from references(item)
    elif isinstance(node, list):
        for item in node:
            yield from references(item)


def check_point(point, pts):
    frame = point["frame"]
    timestamp = point["pts"]
    if type(frame) is not int or type(timestamp) is not int or not 0 <= frame < len(pts) or timestamp != pts[frame]:
        raise ValueError(f"frame {frame} does not match source PTS: {point['pts']}")
    return frame


def evidence_frames(ids, evidence):
    frames = []
    for ref in ids:
        item = evidence.get(ref)
        if item is None:
            raise ValueError(f"unresolved evidence ID: {ref}")
        if item["kind"] == "frame":
            frames.append(item["at"]["frame"])
    return frames


def check_frame_map(source, frame_map):
    for key in ("media_sha256", "time_base", "stream_index", "width", "height"):
        if frame_map.get(key) != source[key]:
            raise ValueError(f"frame map {key} differs from input source")
    pts = frame_map.get("pts")
    if not isinstance(pts, list) or len(pts) != source["frame_count"] or not pts:
        raise ValueError("frame map length differs from input source")
    if any(type(value) is not int for value in pts) or any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("source PTS must be strictly increasing integer ticks")
    if pts[0] != source["first_pts"]:
        raise ValueError("frame map first PTS differs from input source")
    return pts


def image_index(frame_map, pts):
    images = {}
    for row in frame_map.get("images", []):
        frame = check_point(row, pts)
        asset = row["asset"]
        if asset in images:
            raise ValueError(f"duplicate image asset in the source pack: {asset}")
        images[asset] = (frame, row.get("sha256"))
    return images


def check_asset(evidence, root):
    path = (root / evidence["asset"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"missing or invalid evidence asset: {evidence['asset']}")
    if file_sha256(path) != evidence["sha256"]:
        raise ValueError(f"SHA-256 mismatch on evidence asset: {evidence['asset']}")


def event_bounds(timing, pts):
    if timing["kind"] == "first_visible":
        start = check_point(timing["at"], pts)
        end = check_point(timing["settled_at"] or timing["at"], pts)
    else:
        start = check_point(timing["from"], pts)
        end = check_point(timing["through"], pts)
    if end < start:
        raise ValueError("event window ends before it starts")
    return start, end


def check_event(event, source_core, snapshots, evidence, pts, labeling_profile):
    identifier = event["id"]
    start, end = event_bounds(event["timing"], pts)
    if not source_core[0] <= start < source_core[1]:
        raise ValueError(f"{identifier}: event starts outside its owned core")
    for role in ("before", "after"):
        ref = event[f"{role}_snapshot_id"]
        if ref is None:
            continue
        snapshot = snapshots.get(ref)
        if snapshot is None:
            raise ValueError(f"{identifier}: unknown {role} snapshot {ref}")
        frame = snapshot["at"]["frame"]
        if role == "before" and frame >= start:
            raise ValueError(f"{identifier}: before snapshot crosses event window "
                             f"(frame {frame} must be earlier than {start})")
        if role == "after" and frame < end:
            raise ValueError(f"{identifier}: after snapshot crosses event window "
                             f"(frame {frame} must be at or after {end})")
    details = event["details"]
    missing = set(EVENT_DETAILS[event["type"]]) - details.keys()
    if labeling_profile and missing:
        raise ValueError(f"{identifier}: missing event details {', '.join(sorted(missing))}")
    frames = evidence_frames(event["evidence_ids"], evidence)
    if event["status"] == "ambiguous" and not event["reason"]:
        raise ValueError(f"{identifier}: ambiguous event needs a reason")
    if event["status"] == "observed" and not any(start <= frame <= end for frame in frames):
        raise ValueError(f"{identifier}: observed event needs event-window evidence")
    for key, reading in details.items():
        frames = evidence_frames(reading["evidence_ids"], evidence)
        if reading["status"] in ("observed", "inferred"):
            if key.endswith("_before") and any(frame >= start for frame in frames):
                raise ValueError(f"{identifier}: {key} needs pre-event evidence")
            if key.endswith("_after") and any(frame < end for frame in frames):
                raise ValueError(f"{identifier}: {key} needs evidence at or after the event window")
        if reading["status"] == "observed" and not frames:
            raise ValueError(f"{identifier}: observed {key} needs source frame evidence")


def validate_input(record, frame_map, asset_root=None, *, labeling_profile=False):
    error = next(Draft202012Validator(read_json(SCHEMA)).iter_errors(record), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message}")
    source = record["source"]
    pts = check_frame_map(source, frame_map)
    core = (source["core"]["start_frame"], source["core"]["end_frame_exclusive"])
    if not 0 <= core[0] < core[1] <= len(pts):
        raise ValueError("owned core is outside the clip")
    images = image_index(frame_map, pts)
    evidence = index(record["evidence"], "evidence")
    unknown = set(references(record)) - evidence.keys()
    if unknown:
        raise ValueError(f"unresolved evidence IDs: {', '.join(sorted(unknown))}")
    snapshots = index(record["snapshots"], "snapshot")
    index(record["events"], "event")
    for item in evidence.values():
        if item["kind"] == "frame":
            frame = check_point(item["at"], pts)
            if (record["data_kind"] == "vod" or "images" in frame_map) and (
                images.get(item["asset"]) != (frame, item["sha256"])
            ):
                raise ValueError(f"{item['id']}: evidence asset does not match the source pack")
            if asset_root is not None:
                check_asset(item, Path(asset_root).resolve())
    for event in record["events"]:
        check_event(event, core, snapshots, evidence, pts, labeling_profile)
    for snapshot in snapshots.values():
        frame = check_point(snapshot["at"], pts)
        if not core[0] <= frame < core[1]:
            raise ValueError(f"{snapshot['id']}: snapshot outside owned core")
        for reading in observations(snapshot):
            frames = evidence_frames(reading["evidence_ids"], evidence)
            if reading["status"] == "observed" and (not frames or set(frames) != {frame}):
                raise ValueError(f"{snapshot['id']}: observed field needs same-frame evidence")
            if reading["status"] == "inferred" and any(evidence_frame > frame for evidence_frame in frames):
                raise ValueError(f"{snapshot['id']}: inferred field uses future evidence")
    for reading in observations(record["match"]):
        if reading["status"] == "observed" and not evidence_frames(reading["evidence_ids"], evidence):
            raise ValueError("observed match metadata needs source frame evidence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--frame-map", type=Path, required=True)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--source-media", type=Path)
    parser.add_argument("--labeling-profile", action="store_true",
                        help="Require new labeling-workflow details while keeping the pinned schema unchanged.")
    args = parser.parse_args()
    try:
        frame_map = read_json(args.frame_map)
        if args.source_media and file_sha256(args.source_media) != frame_map["media_sha256"]:
            raise ValueError("source media bytes differ from frame map SHA-256")
        validate_input(read_json(args.input), frame_map, args.assets, labeling_profile=args.labeling_profile)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print("Valid Coach v1 input against the supplied source frame map.")


if __name__ == "__main__":
    main()
