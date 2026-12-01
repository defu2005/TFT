"""Convert submitted VOD Factory annotations to a versioned economy dataset."""

import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re


ECONOMY = ("gold", "level", "hp", "stage", "round", "xp", "timer_s")
SLOTS = tuple(f"shop_slot_{slot}" for slot in range(1, 6))
VALUE_STATUSES = {"observed", "inferred"}
STATUSES = VALUE_STATUSES | {"obscured", "ambiguous", "not_applicable", "untested", "conflict"}
STATUS_ALIASES = {"occluded": "obscured", "unreviewed": "untested"}
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def observation(raw, fallback_evidence=()):
    status = raw["status"]
    status = STATUS_ALIASES.get(status, status)
    value = raw.get("value")
    evidence = raw.get("evidence_ids", raw.get("evidence", list(fallback_evidence)))
    require(status in STATUSES, f"unsupported status: {status}")
    require((value is not None) == (status in VALUE_STATUSES), f"inconsistent value: {status}")
    require(isinstance(evidence, list), "evidence references must be an array")
    require(status not in VALUE_STATUSES or evidence, f"{status} value needs evidence")
    reason = raw.get("reason")
    if reason is None and status not in VALUE_STATUSES:
        reason = f"source annotation: {status}"
    return {"status": status, "value": value, "evidence_ids": evidence, "reason": reason}


def parse_xp(value):
    if isinstance(value, str):
        require(re.fullmatch(r"[0-9]+/[0-9]+", value), f"invalid XP: {value}")
        current, needed = map(int, value.split("/"))
    else:
        current, needed = value["current"], value.get("needed", value.get("required"))
    require(type(current) is int and current >= 0 and type(needed) is int and needed > 0, "invalid XP")
    return {"current": current, "needed": needed}


def normalize_slot(raw):
    value = raw["value"]
    if value is None:
        return raw
    if value == "empty":
        return dict(raw, value={"kind": "empty"})
    require(isinstance(value, dict), "shop slot must be an object or empty")
    kind = value.get("kind")
    if kind == "empty":
        return dict(raw, value={"kind": "empty"})
    if kind == "unknown":
        return observation({"status": "ambiguous", "reason": "shop slot unresolved in source"}, raw["evidence_ids"])
    if kind == "non_champion_card":
        kind = "offer"
    require(kind in (None, "champion", "offer"), f"unsupported slot kind: {kind}")
    require(kind is not None or value.get("name"), "shop slot missing type or name")
    for key in ("cost", "price"):
        number = value.get(key)
        require(number is None or type(number) is int and number >= 0, f"invalid shop {key}")
    return dict(raw, value={
        "kind": kind or "champion",
        "id": value.get("id"),
        "name": value.get("name"),
        "cost": value.get("cost"),
        "price": value.get("price"),
    })


def normalize_fields(row):
    refs = row.get("evidence_ids", [])
    candidates = {}
    for field, value in row.get("data", {}).items():
        if field in ECONOMY:
            hidden = field in row["data"].get("hidden", [])
            status = "obscured" if hidden else row["status"] if value is not None else "untested"
            candidates[field] = {"status": status, "value": value, "reason": row["data"].get("reason") if hidden else None}

    for annotation in row.get("observations", []):
        field = annotation["field"].removeprefix("self.")
        field = {"timer": "timer_s"}.get(field, field)
        if field in (*ECONOMY, *SLOTS, "shop"):
            require(field not in candidates, f"duplicate observation: {field}")
            candidates[field] = annotation

    for field in (*ECONOMY, *SLOTS, "shop"):
        if field in row:
            require(field not in candidates, f"duplicate observation: {field}")
            value = row[field]
            candidates[field] = {"status": "observed", "value": value} if isinstance(value, list) else value

    if "shop" in candidates:
        shop = observation(candidates.pop("shop"), refs)
        values = shop["value"]
        require(values is None or isinstance(values, list) and len(values) == 5, "shop must have five slots")
        for index, slot in enumerate(SLOTS):
            if slot in candidates:
                continue
            if values is None:
                candidates[slot] = shop
            elif values[index] is None:
                candidates[slot] = {"status": "untested"}
            elif isinstance(values[index], dict) and "status" in values[index]:
                candidates[slot] = values[index]
            else:
                candidates[slot] = dict(shop, value=values[index])

    fields = {}
    for field in (*ECONOMY, *SLOTS):
        if field not in candidates:
            fields[field] = observation({"status": "untested", "reason": "no source annotation"})
            continue
        current = observation(candidates[field], refs)
        value = current["value"]
        if field in SLOTS:
            current = normalize_slot(current)
        elif value is not None and field == "xp":
            current["value"] = parse_xp(value)
        elif value is not None and field == "stage" and isinstance(value, str):
            require(re.fullmatch(r"[0-9]+-[0-9]+", value), f"invalid stage: {value}")
            stage, round_number = map(int, value.split("-"))
            current["value"] = stage
            if "round" not in candidates:
                candidates["round"] = dict(current, value=round_number)
        elif value is not None:
            require(type(value) is int and value >= 0, f"invalid {field}: {value}")
        fields[field] = current
    return fields


def read_job(root, job, source_id):
    require(ID_PATTERN.fullmatch(job), f"invalid job id: {job}")
    info = read_json(root / "jobs" / f"{job}.json")
    manifest_path = root / "manifests" / f"{job}.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    require(info["status"] == "submitted", "job has no submitted attempt")
    require(info["job_id"] == manifest["job_id"] == job, "job id mismatch")
    require(info["source_id"] == manifest["source_id"] == source_id, "source id mismatch")
    attempt = info["attempt_id"]
    require(ID_PATTERN.fullmatch(attempt), "invalid attempt id")
    relative = f"results/{job}/{attempt}"
    require(info["accepted_result"] == relative, "accepted result path mismatch")
    folder = root / relative
    receipt = read_json(folder / "submission.json")
    require(receipt["job_id"] == job and receipt["attempt_id"] == attempt, "receipt id mismatch")
    require(receipt["skill_sha256"] == info["skill_sha256"], "skill hash mismatch")
    require(receipt["media_sha256"] == manifest["media_sha256"], "clip hash mismatch")

    def sealed(name):
        data = (folder / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == receipt["hashes"][name], f"receipt hash mismatch: {name}")
        return data

    start, end = manifest["core_start_ns"], manifest["core_end_ns"]
    ticks = manifest["source_pts_ticks"]
    numerator, denominator = manifest["source_time_base"]
    origin = manifest["source_origin_ns"]
    require(start < end and numerator > 0 and denominator > 0 and len(ticks) == manifest["frames"],
            "invalid core, frame count or time base")
    times = [origin + round(Fraction(tick * numerator * 10**9, denominator)) for tick in ticks]
    require(all(a < b for a, b in zip(times, times[1:])), "source timestamps must be strictly increasing")
    by_time = {time: index for index, time in enumerate(times)}

    def point(row, core_only=False):
        time = row["vod_ns"]
        frame = row.get("frame", row.get("frame_index", by_time.get(time)))
        require(type(frame) is int and 0 <= frame < len(times) and times[frame] == time,
                f"frame/PTS mismatch: {row['id']}")
        require(not core_only or start <= time < end, f"row outside core: {row['id']}")
        return {"frame": frame, "source_frame": manifest["source_frame_index_start"] + frame,
                "source_pts": ticks[frame], "vod_ns": time}

    evidence = {}
    for item in json.loads(sealed("evidence.json")):
        key = item["id"]
        require(key not in evidence and DIGEST_PATTERN.fullmatch(item["asset_sha256"]), f"invalid evidence: {key}")
        evidence[key] = dict(item, **point(item))

    def require_refs(refs):
        require(all(ref in evidence for ref in refs), f"unresolved evidence ids: {refs}")

    def rows(name):
        seen = set()
        for line in sealed(name).splitlines():
            row = json.loads(line)
            key = row["id"]
            require(key not in seen, f"duplicate annotation id: {key}")
            seen.add(key)
            refs = row.get("evidence_ids", [])
            require(isinstance(refs, list), f"invalid evidence references: {key}")
            require_refs(refs)
            yield row, {"id": key, "job_id": job, **point(row, core_only=True), "evidence_ids": refs}

    timeline = []
    for row, record in rows("timeline.jsonl"):
        fields = normalize_fields(row)
        for field, reading in fields.items():
            refs = reading["evidence_ids"]
            require_refs(refs)
            if reading["status"] == "observed":
                require(any(evidence[ref]["frame"] == record["frame"] for ref in refs),
                        f"observation without same-frame evidence: {row['id']} / {field}")
        timeline.append(dict(record, fields=fields, view=row.get("view"), board_owner_id=row.get("owner_id"),
                             view_annotation=row.get("view_mode"), owner_annotation=row.get("board_owner")))

    events = []
    for row, record in rows("events.jsonl"):
        status = row["status"]
        original = row.get("event_type", row.get("type", row.get("kind")))
        require(isinstance(original, str) and original, "missing event type")
        kind = original.replace("-", "_")
        details = row.get("details", row.get("data"))
        if details is None:
            details = {key: val for key, val in row.items() if key not in record and key not in {
                "type", "kind", "event_type", "status", "frame_index", "owner_id", "reason"}}
        if kind.startswith("buy_") and kind != "buy_xp" and details.get("champion"):
            kind = "buy"
        refs = record["evidence_ids"]
        require(status in VALUE_STATUSES | {"ambiguous"} and refs, f"invalid event: {row['id']}")
        onset = row.get("onset_frame", record["frame"])
        require(onset == record["frame"], f"event onset mismatch: {row['id']}")
        previous = onset
        for boundary in ("end_frame", "settled_frame"):
            frame = row.get(boundary)
            if frame is not None:
                require(type(frame) is int and previous <= frame < len(times),
                        f"invalid event {boundary}: {row['id']}")
                previous = frame
        if status == "observed":
            require(any(evidence[ref]["frame"] == record["frame"] for ref in refs),
                    f"event without onset evidence: {row['id']}")
        events.append(dict(record, type=kind, source_type=original, status=status, details=details,
                           owner_id=row.get("owner_id"), end_frame=row.get("end_frame"),
                           settled_frame=row.get("settled_frame"), reason=row.get("reason"),
                           time_meaning="first_visible_evidence" if status == "observed" else "annotation_time"))

    metadata = {key: manifest[key] for key in ("source_media_sha256", "media_sha256", "core_start_ns",
                "core_end_ns", "source_time_base", "source_origin_ns", "source_anchor_note", "width", "height")}
    metadata.update(job_id=job, attempt_id=attempt, skill_sha256=info["skill_sha256"],
                    manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(), annotation_hashes=receipt["hashes"])
    return metadata, timeline, events, [dict(item, job_id=job) for item in evidence.values()]


def build_dataset(root, source_id, jobs):
    require(re.fullmatch(r"(twitch|youtube)/[A-Za-z0-9_-]+", source_id), "invalid VOD source id")
    require(jobs and len(jobs) == len(set(jobs)), "select distinct jobs")
    source = read_json(root / "sources" / (source_id + ".json"))
    require(source["source_id"] == source_id, "source registration mismatch")
    results = [read_job(root, job, source_id) for job in jobs]
    results.sort(key=lambda result: result[0]["core_start_ns"])
    clips = [result[0] for result in results]
    require(all(left["core_end_ns"] <= right["core_start_ns"] for left, right in zip(clips, clips[1:])),
            "overlapping clip cores")
    require(len({(clip["source_media_sha256"], clip["source_origin_ns"], tuple(clip["source_time_base"]))
                 for clip in clips}) == 1, "clips do not share a recording and clock")

    def ordered(index):
        return sorted((row for result in results for row in result[index]),
                      key=lambda row: (row["vod_ns"], row["job_id"], row["id"]))

    timeline, events, evidence = ordered(1), ordered(2), ordered(3)
    return {
        "schema": "tft.vod.dataset.v1",
        "source": {"id": source_id, "url": source["url"]},
        "match_id": None, "set": None, "patch": None,
        "quality": {"status": "candidate", "media_reverified": False, "accuracy": None, "training_eligible": False},
        "clips": clips, "timeline": timeline, "events": events, "evidence": evidence,
        "coverage": {field: dict(Counter(row["fields"][field]["status"] for row in timeline))
                     for field in (*ECONOMY, *SLOTS)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("factory_root", type=Path)
    parser.add_argument("source_id")
    parser.add_argument("jobs", nargs="+")
    arguments = parser.parse_args()
    try:
        dataset = build_dataset(arguments.factory_root, arguments.source_id, arguments.jobs)
    except (KeyError, TypeError, OSError, ValueError) as error:
        parser.exit(1, f"Cannot normalize VOD dataset: {error}\n")
    print(json.dumps(dataset, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
