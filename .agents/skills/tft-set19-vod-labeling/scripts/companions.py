"""Validate source-bound rich labels and declared clip coverage."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
import re

from jsonschema import Draft202012Validator

from validate import EVENT_DETAILS, check_asset, check_point, file_sha256, image_index, read_json, validate_input

READING_STATES = {"observed", "inferred", "obscured", "ambiguous", "untested", "not_applicable", "conflict"}
POV_ECONOMY_FIELDS = {"gold", "level", "xp", "reroll_price"}
COVERAGE_STATES = {"reviewed", "obscured", "ambiguous", "unreviewed", "not_applicable"}
FRAME_REVIEW_STATUSES = {
    "reviewed": {"observed", "inferred"},
    "obscured": {"obscured"},
    "ambiguous": {"ambiguous", "conflict"},
    "not_applicable": {"not_applicable"},
}
VISIBILITY_CAUSES = {
    "external_overlay", "off_game", "in_game_overlay", "not_displayed", "outside_capture",
}
EXTRA_EVENTS = {
    "refresh", "shop_lock", "xp_tick", "unlock", "loot_reveal", "loot_claim", "item_transfer",
    "cast_impact", "damage", "shield", "heal", "summon", "death", "resurrect", "first_confirmed_hit",
    "combat_action",
}
COMBAT_UI_SUBJECTS = {"combat-banner", "combat-timer-reset"}
ACTION_SCHEMA = Path(__file__).with_name("combat-action.schema.json")


SHARED_FIELD_OWNERS = {
    **{("round", key): "match" for key in ("stage", "round", "phase", "timer_s")},
    ("camera", "arena_skin"): "scene",
}
SHARED_OWNERS = set(SHARED_FIELD_OWNERS.values())
KNOWN_READING_STATES = {"observed", "inferred"}


def needs_owner(row):
    owner = row.get("owner")
    return row["status"] in KNOWN_READING_STATES and (not isinstance(owner, str) or not owner.strip())


def observation_owner_error(row):
    owner = row.get("owner")
    if needs_owner(row):
        return "observation owner must be nonempty text"
    expected = SHARED_FIELD_OWNERS.get((row["region"], row["field"]))
    if owner in SHARED_OWNERS and owner != expected:
        return f"owner {owner!r} is reserved for shared display fields"
    if row["status"] in KNOWN_READING_STATES and expected is not None and owner != expected:
        return f"shared field needs owner {expected!r}"
    return None


def require_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be nonempty text")


def source_matches(document, frame_map):
    if not isinstance(document, dict):
        raise ValueError("companion document must be a JSON object")
    if document.get("source_sha256") != frame_map["media_sha256"]:
        raise ValueError("companion source SHA-256 differs from frame map")


def validate_visibility(row):
    if "visibility" not in row:
        return
    cause = row["visibility"]
    if not isinstance(cause, str) or cause not in VISIBILITY_CAUSES:
        raise ValueError(f"unsupported visibility cause: {cause!r}")
    if row["status"] != "obscured":
        raise ValueError("visibility cause requires obscured status")


def validate_combat_action(row, start, end, pts, has_evidence, validator):
    error = next(validator.iter_errors(row), None)
    if error:
        raise ValueError(f"combat_action {row.get('subject')}: {error.json_path}: {error.message}")
    action = row["action"]
    if row["status"] == "observed" and action["actor_track_id"] is None:
        raise ValueError("observed combat_action needs actor_track_id")
    if action["outcome"] != "unknown" and action["finish"]["status"] not in KNOWN_READING_STATES:
        raise ValueError("combat_action outcome needs a supported finish")

    def bounds(span, name):
        first, last = span["start"], span["end"]
        if first is None or last is None:
            if first is not None or last is not None:
                raise ValueError(f"combat_action {name} needs both endpoints or neither")
            if span["evidence"] and not has_evidence(span["evidence"], start, end):
                raise ValueError(f"combat_action {name} has invalid event evidence")
            return None
        first, last = check_point(first, pts), check_point(last, pts)
        if not start <= first <= last <= end:
            raise ValueError(f"combat_action {name} outside event bounds")
        if span["evidence"] and not has_evidence(span["evidence"], first, last):
            raise ValueError(f"combat_action {name} needs evidence in its interval")
        if span["status"] == "observed" and name in {"finish", "impact"} and first != last:
            raise ValueError(f"observed combat_action {name} needs a single frame")
        return first, last

    previous = None
    active = None
    intervals = []
    for name in ("windup", "active", "finish"):
        span = action[name]
        interval = bounds(span, name)
        if interval is not None:
            intervals.append(interval)
        if span["status"] == "observed":
            if previous is not None and previous >= interval[0]:
                raise ValueError("observed combat_action phases must be ordered and disjoint")
            previous = interval[1]
            if name == "active":
                active = interval[0]
    seen_impacts = set()
    for impact in action["impacts"]:
        interval = bounds(impact, "impact")
        if interval is None:
            continue
        key = (interval, impact["target_track_id"], impact["effect"])
        if key in seen_impacts:
            raise ValueError("duplicate combat_action impact")
        seen_impacts.add(key)
        intervals.append(interval)
        if active is not None and impact["status"] == "observed" and interval[0] < active:
            raise ValueError("observed combat_action impact predates active phase")
    if not intervals or (start, end) != (
        min(first for first, _ in intervals), max(last for _, last in intervals)
    ):
        raise ValueError("combat_action bounds must span its known phases and impacts")


def validate_labels(labels, frame_map, asset_root=None, *, per_frame=False):
    source_matches(labels, frame_map)
    pts = frame_map["pts"]
    images = image_index(frame_map, pts)
    assets = {asset: (frame, frame + 1, checksum) for asset, (frame, checksum) in images.items()}
    for part in frame_map.get("transports", []):
        asset = part["filename"]
        start, until = part["source_frame_range"]
        checksum = part["sha256"]
        if (not isinstance(asset, str) or Path(asset).name != asset
                or Path(asset).suffix.lower() != ".mp4" or asset in assets
                or type(start) is not int or type(until) is not int
                or not 0 <= start < until <= len(pts)
                or not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum)):
            raise ValueError(f"invalid verified transport evidence: {asset}")
        assets[asset] = (start, until, checksum)
    checked_assets = set()

    def has_evidence(references, start, end):
        if not references:
            return False
        for asset in references:
            if asset not in assets:
                return False
            first, until, checksum = assets[asset]
            if end < first or start >= until:
                return False
            if asset_root is not None and asset not in checked_assets:
                check_asset({"asset": asset, "sha256": checksum}, Path(asset_root).resolve())
                checked_assets.add(asset)
        return True

    seen = set()
    for row in labels["observations"]:
        frame = check_point(row, pts)
        for key in ("region", "field"):
            require_text(row[key], key)
        owner, subject = row.get("owner"), row.get("subject")
        for key, value in (("owner", owner), ("subject", subject)):
            if value is not None:
                require_text(value, key)
        key = frame, row["region"], row["field"], subject
        if key in seen:
            raise ValueError(f"duplicate observation at {key}")
        seen.add(key)
        status, value = row["status"], row["value"]
        if status not in READING_STATES:
            raise ValueError(f"{key}: unsupported observation status")
        validate_visibility(row)
        if "visibility" in row and not has_evidence(row.get("evidence", []), frame, frame):
            raise ValueError(f"{key}: visibility cause needs evidence at its source frame")
        if per_frame and status not in {"observed", "untested"} and not has_evidence(
            row.get("evidence", []), frame, frame
        ):
            raise ValueError(f"{key}: per-frame review needs evidence at its source frame")
        owner_error = observation_owner_error(row)
        if owner_error:
            raise ValueError(f"{key}: {owner_error}")
        if status in KNOWN_READING_STATES:
            if value is None:
                raise ValueError(f"{key}: {status} observation must carry a value")
        elif value is not None:
            raise ValueError(f"{key}: unconfirmed value must be null")
        if status != "observed":
            require_text(row.get("reason"), "observation reason")
        else:
            if not has_evidence(row.get("evidence", []), frame, frame):
                raise ValueError(f"{key}: observed label needs evidence at its source frame")
        if row["region"] == "planning_board" and row["field"] == "cell":
            cell = subject.rsplit(":", 1)[-1] if subject else ""
            if len(cell) != 4 or cell[0] != "r" or (
                cell[1] not in "0123" or cell[2] != "c" or cell[3] not in "0123456"
            ):
                raise ValueError(f"{key}: planning cell must use r0c0 through r3c6")
            if value is not None and value not in ("empty", "occupied"):
                raise ValueError(f"{key}: use empty, occupied, or null for a planning cell")

    action_ids = set()
    action_validator = None
    for row in labels["events"]:
        start, end = check_point(row["start"], pts), check_point(row["end"], pts)
        if end < start or row["type"] not in EVENT_DETAILS.keys() | EXTRA_EVENTS:
            raise ValueError("invalid companion event type or interval")
        subject = row.get("subject")
        if isinstance(subject, str) and subject in COMBAT_UI_SUBJECTS and row["type"] != "ui_change":
            raise ValueError(f"frame {start}: {subject} must use ui_change")
        if row["status"] not in {"observed", "inferred", "ambiguous"}:
            raise ValueError("invalid companion event status")
        if row["status"] == "observed":
            if row["type"] == "first_confirmed_hit" and start != end:
                raise ValueError("observed first_confirmed_hit needs a single frame")
            require_text(row.get("owner"), "event owner")
            if not has_evidence(row.get("evidence", []), start, end):
                raise ValueError("observed companion event needs event-window evidence")
        else:
            require_text(row.get("reason"), "event reason")
        if row["type"] == "combat_action":
            if action_validator is None:
                action_validator = Draft202012Validator(read_json(ACTION_SCHEMA))
            validate_combat_action(row, start, end, pts, has_evidence, action_validator)
            if subject in action_ids:
                raise ValueError(f"duplicate combat_action ID: {subject}")
            action_ids.add(subject)


def validate_coverage(coverage, frame_map, labels=None, required_fields=(), *, per_frame=False):
    source_matches(coverage, frame_map)
    start, end = coverage["core"]
    size = len(frame_map["pts"])
    decoded = coverage["frames_decoded"]
    if any(type(number) is not int for number in (start, end, decoded)) or (
        not 0 <= start < end <= size or decoded != size
    ):
        raise ValueError("coverage core or decoded frame count differs from source")
    fields = coverage["fields"]
    if not isinstance(fields, dict) or not fields:
        raise ValueError("coverage must declare at least one field")
    missing = set(required_fields) - fields.keys()
    if missing:
        raise ValueError(f"undeclared coverage fields: {', '.join(sorted(missing))}")
    entries_by_frame = {}
    if per_frame:
        if labels is None:
            raise ValueError("per-frame coverage needs labels.json")
        entries_by_frame = defaultdict(list)
        for row in labels["observations"]:
            entries_by_frame[(f"{row['region']}.{row['field']}", row["frame"])].append(row)
    full_review_fields = set(required_fields or fields) if per_frame else set()
    for field, ranges in fields.items():
        require_text(field, "coverage field")
        next_frame = start
        for entry in ranges:
            left, right = entry["range"]
            if any(type(number) is not int for number in (left, right)) or (
                left != next_frame or not left < right <= end
            ):
                raise ValueError(f"{field}: coverage gap or overlap at frame {next_frame}")
            status = entry["status"]
            if status not in COVERAGE_STATES:
                raise ValueError(f"{field}: unsupported coverage status {status}")
            validate_visibility(entry)
            if status != "reviewed":
                require_text(entry.get("reason"), f"{field} [{left}, {right}): coverage reason")
            if field in full_review_fields:
                if status == "unreviewed":
                    raise ValueError(f"{field} [{left}, {right}): per-frame review incomplete (unreviewed)")
                for frame in range(left, right):
                    if not any(
                        row["status"] in FRAME_REVIEW_STATUSES[status]
                        and row.get("evidence")
                        and (status != "obscured" or row.get("visibility") == entry.get("visibility"))
                        for row in entries_by_frame[(field, frame)]
                    ):
                        raise ValueError(f"{field}: frame {frame} needs a matching evidenced {status} reading")
            next_frame = right
        if next_frame != end:
            raise ValueError(f"{field}: coverage gap at end of core")
    if labels is not None:
        conflict = next(coverage_conflicts(coverage, labels), None)
        if conflict is not None:
            field, frame = conflict
            raise ValueError(f"{field}: observed frame {frame} lacks reviewed coverage")
        for row in labels["observations"]:
            if "visibility" not in row or not start <= row["frame"] < end:
                continue
            field = f"{row['region']}.{row['field']}"
            for entry in fields.get(field, []):
                if entry["range"][0] <= row["frame"] < entry["range"][1]:
                    if "visibility" in entry and entry["visibility"] != row["visibility"]:
                        raise ValueError(f"{field}: visibility cause differs at frame {row['frame']}")
                    break


def coverage_conflicts(coverage, labels):
    start, end = coverage["core"]
    fields = coverage["fields"]
    observed = {
        (f"{row['region']}.{row['field']}", row["frame"])
        for row in labels["observations"]
        if row["status"] == "observed" and start <= row["frame"] < end
    }
    for field, frame in sorted(observed):
        if not any(item["status"] == "reviewed" and item["range"][0] <= frame < item["range"][1]
                   for item in fields.get(field, [])):
            yield field, frame


def validate_projection(base, labels):
    """Check visible Coach economy values against the same-frame POV labels."""
    owners = {"pov", base["match"]["pov_player_id"]} - {None}
    economy = defaultdict(list)
    for row in labels["observations"]:
        if row["region"] == "economy" and row["field"] in POV_ECONOMY_FIELDS and row.get("owner") in owners:
            economy[(row["frame"], row["field"])].append(row)

    for snapshot in base["snapshots"]:
        frame = snapshot["at"]["frame"]
        for field in sorted(POV_ECONOMY_FIELDS & snapshot["self"].keys()):
            projection = snapshot["self"][field]
            if projection["status"] not in ("observed", "inferred"):
                continue
            sources = economy[(frame, field)]
            if len(sources) != 1:
                raise ValueError(f"frame {frame}: self.{field} needs exactly one same-frame POV economy label")
            source = sources[0]
            eligible = (source["status"] == "observed" or
                        projection["status"] == source["status"] == "inferred")
            if (not eligible or
                    json.dumps(projection["value"], sort_keys=True) != json.dumps(source["value"], sort_keys=True)):
                raise ValueError(f"frame {frame}: self.{field} conflicts with the POV economy label")


def check_core(base, coverage):
    core = base["source"]["core"]
    if coverage["core"] != [core["start_frame"], core["end_frame_exclusive"]]:
        raise ValueError("coverage and Coach input must declare the same owned core")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--frame-map", type=Path, required=True)
    parser.add_argument("--source-media", type=Path)
    parser.add_argument("--labels-only", action="store_true",
                        help="Validate a scoped labels.json without the Coach and coverage files.")
    parser.add_argument("--required-field", action="append", default=[],
                        help="Require declared coverage for this region.field (repeatable).")
    parser.add_argument("--per-frame", action="store_true",
                        help="Require a matching evidenced reading at every frame of every required field.")
    args = parser.parse_args()
    if args.labels_only and (args.required_field or args.per_frame):
        parser.error("--required-field and --per-frame require coverage validation")
    try:
        frame_map = read_json(args.frame_map)
        if args.source_media and file_sha256(args.source_media) != frame_map["media_sha256"]:
            raise ValueError("source media bytes differ from frame map")
        rich = read_json(args.directory / "labels.json")
        if args.labels_only:
            validate_labels(rich, frame_map, args.frame_map.parent)
            print("Valid labels.json against the supplied source map.")
            return
        base = read_json(args.directory / "input.json")
        coverage = read_json(args.directory / "coverage.json")
        validate_input(base, frame_map, args.frame_map.parent, labeling_profile=True)
        validate_labels(rich, frame_map, args.frame_map.parent, per_frame=args.per_frame)
        validate_coverage(coverage, frame_map, rich, args.required_field, per_frame=args.per_frame)
        validate_projection(base, rich)
        check_core(base, coverage)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    print("Valid input.json, labels.json and coverage.json against the supplied source map.")


if __name__ == "__main__":
    main()
