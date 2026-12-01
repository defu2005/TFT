"""Check which annotated VOD decisions have the inputs for an offline pilot."""

import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[2]
ACTIONS = {"buy", "reroll", "buy_xp"}
ECONOMY = {"gold", "hp", "level", "xp"}


def require(valid, message):
    if not valid:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def indexed(rows, kind):
    result = {}
    for row in rows:
        key = row["id"]
        require(key not in result, f"duplicate {kind} id: {key}")
        result[key] = row
    return result


def verify_media(path, source):
    require(digest(path) == source["media_sha256"], "media SHA-256 mismatch")
    process = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", str(source["stream_index"]), "-show_frames",
         "-show_streams", "-show_entries", "stream=index,codec_type,width,height,time_base:frame=best_effort_timestamp",
         "-of", "json", str(path.resolve())],
        capture_output=True, text=True, check=True,
    )
    probe = json.loads(process.stdout)
    streams = probe["streams"]
    require(len(streams) == 1 and streams[0]["codec_type"] == "video", "expected one selected video stream")
    stream = streams[0]
    require((stream["width"], stream["height"]) == (source["width"], source["height"]), "media size mismatch")
    require(Fraction(stream["time_base"]) == Fraction(*source["time_base"]), "media time base mismatch")
    pts = [int(frame["best_effort_timestamp"]) for frame in probe["frames"]]
    require(len(pts) == source["frame_count"] and pts[0] == source["first_pts"], "media frame count or first PTS mismatch")
    require(all(a < b for a, b in zip(pts, pts[1:])), "media PTS must increase strictly")
    return pts


def verify_assets(directory, evidence):
    root = directory.resolve()
    for item in evidence.values():
        if item["kind"] != "frame":
            continue
        relative = Path(item["asset"])
        asset = (root / relative).resolve()
        require(not relative.is_absolute() and asset.is_relative_to(root), f"asset outside evidence directory: {item['id']}")
        require(digest(asset) == item["sha256"], f"asset SHA-256 mismatch: {item['id']}")


def check_refs(obj, evidence, at=None):
    if isinstance(obj, list):
        for item in obj:
            check_refs(item, evidence, at)
    elif isinstance(obj, dict):
        refs = obj.get("evidence_ids", [])
        require(all(ref in evidence for ref in refs), f"unresolved evidence ids: {refs}")
        # At a snapshot, each observation marked observed needs an image at that exact frame.
        if at is not None and obj.get("status") == "observed":
            require(any(evidence[ref].get("at") == at for ref in refs), f"missing same-frame evidence: {refs}")
        for key, value in obj.items():
            if key != "evidence_ids":
                check_refs(value, evidence, at)


def audit(data, media=None, assets=None):
    source = data["source"]
    core = source["core"]
    frame_count = source["frame_count"]
    start, end = core["start_frame"], core["end_frame_exclusive"]
    require(0 <= start < end <= frame_count, "core outside clip")
    require(data["data_kind"] == "vod" or media is None, "synthetic fixture cannot verify real media")

    evidence = indexed(data["evidence"], "evidence")
    snapshots = indexed(data["snapshots"], "snapshot")
    events = indexed(data["events"], "event")
    pts = verify_media(media, source) if media is not None else None
    if assets is not None:
        verify_assets(assets, evidence)
    seen_pts = {0: source["first_pts"]}

    def check_point(at, core_only=False):
        frame, time = at["frame"], at["pts"]
        require(0 <= frame < frame_count, "frame outside clip")
        require(not core_only or start <= frame < end, "row outside core")
        require(seen_pts.setdefault(frame, time) == time, f"conflicting PTS at frame {frame}")
        require(pts is None or pts[frame] == time, f"PTS does not match media at frame {frame}")

    check_refs(source, evidence)
    check_refs(data["match"], evidence)
    for item in evidence.values():
        if item["kind"] != "frame":
            continue
        check_point(item["at"])
        if "crop_xywh" in item:
            x, y, width, height = item["crop_xywh"]
            require(x + width <= source["width"] and y + height <= source["height"], "crop outside video frame")

    for row in snapshots.values():
        check_point(row["at"], core_only=True)
        check_refs(row, evidence, at=row["at"])

    reason_counts = Counter()
    result = []
    for event in events.values():
        timing = event["timing"]
        exact = timing["kind"] == "first_visible"
        onset = timing["at"] if exact else timing["from"]
        end_point = timing["settled_at"] if exact else timing["through"]
        check_point(onset, core_only=True)
        if end_point is not None:
            check_point(end_point)
            require(end_point["frame"] >= onset["frame"], f"event end is before start: {event['id']}")
        check_refs(event, evidence)
        if exact and event["status"] == "observed":
            require(any(evidence[ref].get("at") == onset for ref in event["evidence_ids"]),
                    f"missing event onset evidence: {event['id']}")

        before = event["before_snapshot_id"]
        after = event["after_snapshot_id"]
        require(before is None or before in snapshots and snapshots[before]["at"]["frame"] < onset["frame"],
                f"invalid before snapshot: {event['id']}")
        require(after is None or after in snapshots and snapshots[after]["at"]["frame"] >=
                (end_point or onset)["frame"], f"invalid after snapshot: {event['id']}")
        if event["type"] not in ACTIONS:
            continue

        reasons = []
        if data["data_kind"] != "vod":
            reasons.append("synthetic_input")
        if pts is None:
            reasons.append("media_unverified")
        if assets is None:
            reasons.append("assets_unverified")
        if not data["match"]["id"] or not data["match"]["pov_player_id"]:
            reasons.append("match_or_pov_unknown")
        if any(data["match"][field]["status"] != "observed" for field in ("set", "patch")):
            reasons.append("set_or_patch_unverified")
        if not exact or event["status"] != "observed":
            reasons.append("event_onset_unconfirmed")
        actor = event["details"].get("actor_id", {})
        if actor.get("status") != "observed" or actor.get("value") != data["match"]["pov_player_id"]:
            reasons.append("actor_unconfirmed")
        if before is None:
            reasons.append("missing_pre_action_snapshot")
        else:
            state = snapshots[before]
            if state["at"]["frame"] != onset["frame"] - 1:
                reasons.append("pre_action_frame_not_adjacent")
            if state["phase"]["value"] != "planning" or state["phase"]["status"] != "observed":
                reasons.append("planning_unconfirmed")
            if state["view"]["value"] != "self" or state["view"]["status"] != "observed":
                reasons.append("self_view_unconfirmed")
            if any(state["self"][field]["status"] != "observed" for field in ECONOMY):
                reasons.append("economy_incomplete")
            if state["stage"]["status"] != "observed" or state["round"]["status"] != "observed":
                reasons.append("stage_or_round_unconfirmed")
            if any(slot["status"] != "observed" for slot in state["self"]["shop"]):
                reasons.append("shop_incomplete")
            if event["type"] == "buy":
                slot = event["details"].get("shop_slot", {})
                offer = state["self"]["shop"][slot["value"] - 1]["value"] if slot.get("status") == "observed" else None
                if not offer or offer["kind"] == "empty" or offer["price"]["status"] != "observed":
                    reasons.append("buy_slot_or_price_unconfirmed")
            if any(state["self"][field]["status"] != "observed" or
                   state["self"][field]["value"]["enumeration"] != "complete" for field in ("board", "bench")):
                reasons.append("roster_incomplete")
        reason_counts.update(reasons)
        result.append({"event_id": event["id"], "type": event["type"], "before_snapshot_id": before,
                       "ready_for_review": not reasons, "reasons": reasons})

    ordered_pts = [time for _, time in sorted(seen_pts.items())]
    require(all(a < b for a, b in zip(ordered_pts, ordered_pts[1:])), "annotated PTS must increase strictly")
    return {
        "schema": "tft.vod.economy-audit.v1", "source_id": source["vod_id"], "snapshots": len(snapshots),
        "media_hash_and_pts_verified": pts is not None, "evidence_asset_hashes_verified": assets is not None,
        "economy_events": len(result), "ready_for_review": sum(row["ready_for_review"] for row in result),
        "blockers": reason_counts, "events": result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--media", type=Path)
    parser.add_argument("--assets", type=Path)
    args = parser.parse_args()
    try:
        schema = json.loads((ROOT / "schemas/tft.vod.input.v1.schema.json").read_text())
        data = json.loads(args.input.read_text())
        validator = Draft202012Validator(schema)
        error = next(validator.iter_errors(data), None)
        if error is not None:
            raise ValueError(f"{error.json_path}: {error.message}")
        output = audit(data, args.media, args.assets)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"VOD audit failed: {error}\n")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
