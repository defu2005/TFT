#!/usr/bin/env python3
"""Validate a Factory Vision v1 bundle without executing worker code."""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import file_digest
import json
from pathlib import Path
import re
import struct
import sys

VERSION = "tft.factory.vision.v1"
NS = 10**9
FIELDS = (
    "stage", "view_mode", "hp", "gold", "level", "xp", "shop", "board",
    "bench", "champion_identity", "star_level", "items", "hex", "augment", "scouting", "combat",
)
TRACK_FIELDS = ("champion_identity", "star_level", "items", "hex")
DEEP = ("board", "bench", "champion_identity", "star_level", "items", "hex", "scouting", "combat")
PASSES = ("context", "inventory", "reference", "deep_crop", "temporal", "constraint", "final_review")
FIELD_STATES = ("observed", "inferred", "obscured", "ambiguous", "not_applicable", "untested")
POSITIVE = ("observed", "inferred")
CLUSTER_STATES = ("confirmed", "rejected", "unresolved", "unreviewed")
AUGMENT_EVENT_TYPES = ("augment_reveal", "augment_reroll", "augment_selection", "augment_candidate")
EVENT_ALIASES = {
    "augment_offer":"augment_reveal", "augment_offers":"augment_reveal",
    "augment_pick":"augment_selection", "augment_selected":"augment_selection",
    "augment_select":"augment_selection", "augment_chosen":"augment_selection",
}

def normalize_event_type(value):
    key = value.strip().lower().replace("-", "_")
    return EVENT_ALIASES.get(key, key)

HEX = re.compile(r"[0-9a-f]{64}\Z")
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}\Z")
PNG = b"\x89PNG\r\n\x1a\n"

class Invalid(ValueError):
    pass

def require(ok, msg):
    if not ok:
        raise Invalid(msg)

def is_int(x):
    return type(x) is int

def label(x):
    return isinstance(x, str) and bool(x.strip())

def identity(x):
    return isinstance(x, str) and bool(IDENT.fullmatch(x))

def sha(x):
    return isinstance(x, str) and bool(HEX.fullmatch(x))

def unique_array(x, valid):
    return isinstance(x, list) and all(valid(e) for e in x) and len(set(x)) == len(x)

def parse(text):
    def pairs(p):
        out = {}
        for k, v in p:
            require(k not in out, f"duplicate JSON key {k!r}")
            out[k] = v
        return out
    def bad(s):
        raise Invalid(f"invalid JSON token {s}")
    return json.loads(text, object_pairs_hook=pairs, parse_constant=bad)

def read_object(p):
    require(p.is_file() and p.stat().st_size <= 12_000_000, f"missing/unsafe {p.name}")
    return parse(p.read_text(encoding="utf-8"))

def ranges(sorted_values):
    out = []
    for i in sorted_values:
        if out and out[-1][1] == i:
            out[-1][1] += 1
        else:
            out.append([i, i+1])
    return out

def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()

def method_list(x):
    return unique_array(x, label)

def audit(manifest_path, root, expected_attempt=None, expected_skill=None, media=None, derive=False, expected_worker=None):
    root = root.resolve()
    manifest = read_object(manifest_path)
    report = read_object(root / "report.json")
    require(isinstance(manifest, dict) and isinstance(report, dict), "manifest/report must be objects")
    require(report.get("schema_version") == VERSION, "unsupported schema_version")
    for k in ("job_id", "attempt_id", "worker_id"):
        require(identity(report.get(k)), f"missing/invalid report.{k}")
    require(report["job_id"] == manifest.get("job_id"), "report job_id does not match manifest")
    if expected_attempt is not None:
        require(report["attempt_id"] == expected_attempt, "attempt ID does not match lease")
    if expected_worker is not None:
        require(report["worker_id"] == expected_worker, "worker ID does not match lease")
    media_sha = manifest.get("media_sha256")
    require(sha(media_sha) and report.get("media_sha256") == media_sha, "media SHA mismatch")
    if media is not None:
        require(digest(media) == media_sha, "actual media SHA mismatch")
    skill = expected_skill if expected_skill is not None else manifest.get("skill_sha256")
    require(sha(skill) and report.get("skill_sha256") == skill, "missing pinned skill SHA or mismatch")
    lo, hi = manifest.get("core_start_ns"), manifest.get("core_end_ns")
    count = manifest.get("frames")
    ticks = manifest.get("source_pts_ticks")
    scale = manifest.get("source_time_base")
    origin = manifest.get("source_origin_ns")
    require(is_int(lo) and is_int(hi) and lo < hi, "invalid manifest core")
    require(is_int(report.get("core_start_ns")) and is_int(report.get("core_end_ns"))
            and (report["core_start_ns"], report["core_end_ns"]) == (lo, hi), "wrong report core PTS")
    require(is_int(count) and isinstance(ticks, list) and 0 < count == len(ticks) <= 200_000
            and all(map(is_int, ticks)), "invalid manifest frame map")
    require(is_int(origin) and isinstance(scale, list) and len(scale)==2
            and all(is_int(x) and x > 0 for x in scale), "invalid manifest time base/origin")
    factor = Fraction(scale[0] * NS, scale[1])
    pts = [origin + round(t * factor) for t in ticks]
    require(all(a < b for a, b in zip(pts, pts[1:])), "manifest nanosecond PTS must increase")
    core = {i for i, p in enumerate(pts) if lo <= p < hi}
    require(core, "manifest core has no frame")
    anchors = {}
    for i in sorted(core):
        anchors.setdefault(pts[i] // NS, i)
    anchor_ids = set(anchors.values())

    ev_obj = read_object(root / "evidence.json")
    require(isinstance(ev_obj, list), "evidence.json must be an array")
    evidence, assets, asset_frames = {}, {}, {}
    def frame_map(row):
        i = row.get("frame")
        require(is_int(i) and 0 <= i < count and is_int(row.get("vod_ns")) and row["vod_ns"] == pts[i],
                f"{row.get('id')}: source video PTS is not exact for frame")
        return i
    for e in ev_obj:
        require(isinstance(e, dict) and identity(e.get("id")) and e["id"] not in evidence,
                "duplicate/invalid evidence ID")
        fnum = frame_map(e)
        a = e.get("asset")
        supplied = e.get("asset_sha256")
        require(label(a) and sha(supplied), "bad evidence asset name/hash")
        path = (root / a).resolve()
        require(not Path(a).is_absolute() and ".." not in Path(a).parts and path.is_relative_to(root)
                and path.is_file() and path.suffix.lower() == ".png", "unsafe or missing PNG evidence")
        require(path.stat().st_size <= 20_000_000, "oversized PNG evidence")
        if path not in assets:
            with path.open("rb") as f:
                header = f.read(24)
                require(len(header) == 24 and header[:8] == PNG and header[8:16] == b"\x00\x00\x00\x0dIHDR",
                        "invalid PNG header")
                dims = struct.unpack(">II", header[16:24])
                require(all(dims), "invalid PNG dimensions")
            assets[path] = (digest(path), dims)
        require(assets[path][0] == supplied, "evidence asset SHA mismatch")
        require(path not in asset_frames or asset_frames[path] == fnum, "one evidence asset cannot assert multiple frames")
        asset_frames[path] = fnum
        if "crop_xywh" in e:
            crop = e["crop_xywh"]
            require(isinstance(crop, list) and len(crop) == 4 and all(map(is_int,crop))
                    and crop[0] >= 0 and crop[1] >= 0 and crop[2] > 0 and crop[3] > 0,
                    "invalid evidence crop coordinates")
            for origin_i, span_i, axis in ((0,2,"width"),(1,3,"height")):
                bound = manifest.get(axis)
                require(not is_int(bound) or crop[origin_i]+crop[span_i] <= bound, "evidence crop outside media")
            require(assets[path][1] == tuple(crop[2:]), "evidence PNG must use original crop dimensions")
        elif all(is_int(manifest.get(k)) for k in ("width","height")):
            require(assets[path][1] == (manifest["width"],manifest["height"]), "full-frame PNG not at native dimensions")
        evidence[e["id"]] = e

    def refs(x, minimum=0):
        require(unique_array(x, lambda item: isinstance(item, str) and item in evidence)
                and len(x) >= minimum, "missing, duplicate or unknown evidence IDs")
        return x
    def frame_window(row, allow_context=False):
        start, end = row.get("frame_start"), row.get("frame_end")
        require(is_int(start) and is_int(end) and 0 <= start < end <= count,
                f"{row.get('id')}: invalid half-open frame window")
        span = range(start,end)
        if not allow_context:
            require(all(i in core for i in span), f"{row.get('id')}: window outside owned core")
        return span

    buckets = {k: [] for k in ("scan_range", "semantic_frame", "state", "cluster", "event", "deep_check")}
    ids = set()
    p = root / "analysis.jsonl"
    require(p.is_file() and p.stat().st_size <= 100_000_000, "missing/oversized analysis.jsonl")
    with p.open(encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            require(0 < len(line) <= 1_000_000 and line.strip(), f"invalid row {n}")
            r = parse(line)
            require(isinstance(r, dict) and identity(r.get("id")) and r["id"] not in ids
                    and r.get("kind") in buckets, f"row {n}: duplicate/invalid ID/kind")
            ids.add(r["id"])
            buckets[r["kind"]].append(r)

    scanned = set()
    for r in buckets["scan_range"]:
        span = frame_window(r, allow_context=True)
        require(scanned.isdisjoint(span), "overlapping scan_range rows would double-count frames")
        require(is_int(r.get("first_vod_ns")) and is_int(r.get("last_vod_ns"))
                and (r["first_vod_ns"], r["last_vod_ns"]) == (pts[span.start], pts[span.stop-1]),
                f"{r['id']}: wrong first/last scan PTS")
        scanned.update(span)
    semantic = {}
    for r in buckets["semantic_frame"]:
        i = frame_map(r)
        require(i in core and i in scanned and i not in semantic,
                "semantic frame duplicated, outside core, or not scanned")
        fs = r.get("fields_checked")
        require(unique_array(fs, lambda x: x in FIELDS) and fs, "semantic frame has no valid checked fields")
        ee = refs(r.get("evidence_ids"), 1)
        require(any(evidence[e]["frame"] == i and "crop_xywh" not in evidence[e] for e in ee),
                "semantic_frame requires exact native full-frame PNG evidence")
        semantic[i] = (set(fs), set(ee))

    states, track_observations = {}, {}
    def interpret(ob, i, field):
        require(isinstance(ob, dict) and "value" in ob and ob.get("status") in FIELD_STATES,
                f"{field}: explicit field status/value required")
        status, value = ob["status"], ob["value"]
        ev = refs(ob.get("evidence_ids"), int(status in POSITIVE))
        if status in POSITIVE:
            require(value is not None, f"{field}: observed/inferred value absent")
            if status == "observed":
                require(any(evidence[x]["frame"] == i for x in ev), f"{field}: observed needs same-frame evidence")
            else:
                require(label(ob.get("reason")), f"{field}: inference must explain cues")
        else:
            require(value is None, f"{field}: unresolved/unreviewed field has concrete value")
            require(label(ob.get("reason")), f"{field}: missing limitation reason")
            if status in ("obscured", "ambiguous"):
                require(bool(ev) and method_list(ob.get("methods_tried")) and ob["methods_tried"],
                        f"{field}: missing evidence or attempted method")
            if status == "untested":
                require(not ev, f"{field}: untested should not claim evidence")
        if status != "untested":
            require(i in semantic and field in semantic[i][0], f"{field}: reviewed state lacks semantic_frame")
        return status
    for r in buckets["state"]:
        i = frame_map(r)
        require(i in anchor_ids and i not in states, "state must occupy unique first frame of a core VOD second")
        require(isinstance(r.get("fields"), dict) and set(r["fields"]) == set(FIELDS),
                "state fields must match complete required field list")
        fields = r["fields"]
        states[i] = {field: interpret(fields[field], i, field) for field in FIELDS}
        tracks = {}
        for area in ("board", "bench"):
            obj = fields[area]
            if obj["status"] not in POSITIVE:
                continue
            require(isinstance(obj["value"], list), f"{area}: value must be the visible track list")
            for t in obj["value"]:
                require(isinstance(t, dict) and identity(t.get("track_id")) and label(t.get("owner"))
                        and t["track_id"] not in tracks, f"{area}: invalid/duplicate unit track")
                tracks[t["track_id"]] = area
        track_observations[i] = {}
        for field in TRACK_FIELDS:
            obj = fields[field]
            per_unit = {}
            if obj["status"] in POSITIVE:
                require(isinstance(obj["value"], list), f"{field}: value must be a per-track observation list")
                for item in obj["value"]:
                    require(isinstance(item, dict) and identity(item.get("track_id"))
                            and item["track_id"] in tracks and item["track_id"] not in per_unit,
                            f"{field}: unknown/duplicate track or track omitted from board/bench")
                    u = item["track_id"]
                    per_unit[u] = interpret(item, i, field)
                    if per_unit[u] in POSITIVE:
                        val = item["value"]
                        if field == "champion_identity":
                            require(label(val), "positive champion track needs a name")
                        elif field == "star_level":
                            require(is_int(val) and val >= 1, "invalid positive stars")
                        elif field == "items":
                            require(isinstance(val, list) and all(label(x) for x in val), "invalid item list")
                        elif field == "hex":
                            require(tracks[u] == "board" and isinstance(val, dict)
                                    and is_int(val.get("row")) and is_int(val.get("col"))
                                    and val["row"] >= 0 and val["col"] >= 0
                                    and label(val.get("calibration_id")), "positive hex needs calibrated board cell")
                require(set(per_unit) == set(tracks), f"{field}: every visible track must have a status")
            elif tracks:
                # The field-level limitation applies to all known visible tracks;
                # do not quietly shrink the denominator.
                per_unit = {u:obj["status"] for u in tracks}
            track_observations[i][field] = per_unit
    coverage = {}
    for field in FIELDS:
        population = Counter(x[field] for x in states.values())
        population["untested"] += len(anchor_ids) - len(states)
        coverage[field] = {"total_anchors": len(anchor_ids),
                           **{k: population.get(k, 0) for k in FIELD_STATES}}

    clusters = {}
    for r in buckets["cluster"]:
        span = frame_window(r)
        status = r.get("status")
        require(status in CLUSTER_STATES and r.get("domain") in FIELDS and label(r.get("proposal_cue")),
                "cluster requires a domain, proposal cue and resolution status")
        reviewed = r.get("reviewed_frames")
        require(unique_array(reviewed, lambda i: is_int(i) and i in span and i in semantic
                             and r["domain"] in semantic[i][0]),
                "cluster reviewed frames must be distinct matching semantic frames inside window")
        ee = refs(r.get("evidence_ids"), int(status != "unreviewed"))
        if status == "unreviewed":
            require(not reviewed and not ee, "unreviewed cluster cannot count reviewed frames")
        else:
            require(reviewed and label(r.get("reason"))
                    and any(evidence[x]["frame"] in reviewed for x in ee),
                    "reviewed cluster needs matching evidence/reason")
        clusters[r["id"]] = (r, span)
    linked, event_types = Counter(), Counter()
    for r in buckets["event"]:
        i = frame_map(r)
        require(i in core, "event was written outside owned core")
        c = r.get("cluster_id")
        require(isinstance(c, str) and c in clusters and i in clusters[c][1],
                "event is not linked to a cluster containing its onset")
        status = r.get("status")
        require(status in ("observed", "inferred", "ambiguous") and label(r.get("event_type"))
                and isinstance(r.get("data"), dict), "invalid event")
        ee = refs(r.get("evidence_ids"), 1)
        domain = clusters[c][0]["domain"]
        event_type = normalize_event_type(r["event_type"])
        require((domain == "augment") == (event_type in AUGMENT_EVENT_TYPES),
                "augment events require canonical/legacy-compatible type and an augment-domain cluster")
        if event_type == "augment_candidate":
            require(status == "ambiguous", "augment_candidate cannot assert a confirmed action")
        event_types[event_type] += 1
        require(i in semantic and domain in semantic[i][0]
                and any(evidence[x]["frame"] == i for x in ee), "event onset lacks matching semantic frame evidence")
        if status in POSITIVE:
            require(clusters[c][0]["status"] == "confirmed", "event claim needs a confirmed cluster")
            linked[c] += 1
        else:
            require(clusters[c][0]["status"] == "unresolved", "ambiguous event needs unresolved cluster")
        if status != "observed":
            require(label(r.get("reason")), "inferred/ambiguous event requires reason")
    require(all(r["status"]!="confirmed" or linked[c] for c,(r,_) in clusters.items()),
            "confirmed cluster has no observed or inferred event")
    observed_clusters = Counter(r["status"] for r,_ in clusters.values())

    deep = {}
    for r in buckets["deep_check"]:
        field = r.get("field")
        require(field in DEEP and field not in deep and isinstance(r.get("passes"), dict)
                and set(r["passes"])==set(PASSES), "deep_check field/pass coverage invalid")
        passes = {}
        for step, ob in r["passes"].items():
            require(isinstance(ob, dict) and ob.get("status") in ("checked","not_applicable","untested")
                    and label(ob.get("reason")), f"{field}.{step}: pass needs valid status/reason")
            status = ob["status"]
            ee = refs(ob.get("evidence_ids"), int(status=="checked"))
            if status=="checked":
                require(any(evidence[e]["frame"] in semantic and field in semantic[evidence[e]["frame"]][0]
                            for e in ee), f"{field}.{step}: check lacks matching semantic evidence")
            else:
                require(not ee, f"{field}.{step}: skipped/untested pass must not claim evidence")
            passes[step] = status
        deep[field] = passes
    pending_deep = [field for field in DEEP if field not in deep or "untested" in deep[field].values()
                    or any(deep[field][p] != "checked" for p in ("context", "final_review"))]
    missing_anchors = [i for i in sorted(anchor_ids)
                       if i not in states or "untested" in states[i].values()
                       or any("untested" in obs.values() for obs in track_observations[i].values())]
    unreviewed = sorted(c for c,(r,_) in clusters.items() if r["status"]=="unreviewed")
    unresolved = sorted(c for c,(r,_) in clusters.items() if r["status"]=="unresolved")
    missing_scan = sorted(core - scanned)

    track_coverage = {}
    for field in TRACK_FIELDS:
        pop = Counter(status for anchor in track_observations.values() for status in anchor[field].values())
        track_coverage[field] = {"visible_track_samples": pop.total(), **{k:pop.get(k,0) for k in FIELD_STATES}}

    metrics = {
        "core_frames_expected": len(core), "scan_frames_clip": len(scanned),
        "scan_frames_core": len(scanned & core), "semantic_frames_core": len(semantic),
        "semantic_frames_by_field_core": {k: sum(k in checked for checked,_ in semantic.values()) for k in FIELDS},
        "core_anchors_expected": len(anchor_ids), "core_state_rows": len(states),
        "core_anchors_all_fields_reviewed": len(anchor_ids) - len(missing_anchors),
        "coverage": coverage, "visible_track_coverage": track_coverage, "clusters_total": len(clusters),
        "clusters_verified": observed_clusters["confirmed"] + observed_clusters["rejected"],
        "clusters_confirmed": observed_clusters["confirmed"], "clusters_rejected": observed_clusters["rejected"],
        "clusters_unresolved": observed_clusters["unresolved"], "clusters_unreviewed": observed_clusters["unreviewed"],
        "event_type_counts": dict(sorted(event_types.items())),
    }
    checkpoint = {"missing_scan_ranges": ranges(missing_scan), "pending_anchor_frames": missing_anchors,
                  "unreviewed_cluster_ids": unreviewed, "unresolved_cluster_ids": unresolved,
                  "pending_deep_fields": pending_deep}
    earliest = [*missing_scan, *missing_anchors,
                *(clusters[c][1].start for c in unreviewed + unresolved)]
    checkpoint["next_frame"] = min(earliest) if earliest else (min(core) if pending_deep else None)
    status = report.get("status")
    require(status in ("partial","blocked","complete"), "report invalid status")
    # An unresolved cluster may be genuinely ambiguous even after all checks. It must
    # remain visible in counts and checkpoint, never be mislabeled verified.
    if status == "complete":
        require(not missing_scan and not missing_anchors and not pending_deep and not unreviewed and not unresolved
                and len(semantic) > 0, "complete rejected: scan/Vision/deep-review or event-cluster coverage incomplete")
        require(label(report.get("cluster_detection_method")) and label(report.get("quiet_check_method")),
                "complete needs explicit proposal method and quiet-check method")
        # For final disposition of obscured/ambiguous anchors, verify two genuinely
        # distinct attempts are recorded; stronger evidentiary/semantic check is human.
        for r in buckets["state"]:
            for field, ob in r["fields"].items():
                observations = [ob]
                if field in TRACK_FIELDS and ob["status"] in POSITIVE:
                    observations.extend(ob["value"])
                for obs in observations:
                    if obs["status"] in ("obscured","ambiguous"):
                        require(len(obs["methods_tried"]) >= 2,
                                f"complete rejected: only one review method for {field} limitation")
    else:
        require(label(report.get("checkpoint_note")), "partial/blocked bundle needs a resume checkpoint note")
    if not derive:
        require(report.get("metrics") == metrics, "report metrics do not match evidence-backed records")
        require(report.get("checkpoint") == checkpoint, "report checkpoint does not match unresolved work")
    return {"valid": True, "status": status, "job_id": report["job_id"], "attempt_id": report["attempt_id"],
            "quality_gate_pass": status == "complete", "metrics": metrics, "checkpoint": checkpoint,
            "coordinator_semantic_audit_required": True, "completion_verified": False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("bundle", type=Path)
    p.add_argument("--attempt")
    p.add_argument("--worker")
    p.add_argument("--skill-sha256")
    p.add_argument("--media", type=Path)
    p.add_argument("--derive", action="store_true", help="compute metrics and checkpoint for report; not acceptance")
    args = p.parse_args()
    try:
        out = audit(args.manifest, args.bundle, args.attempt, args.skill_sha256, args.media, args.derive,
                    expected_worker=args.worker)
        if args.derive:
            out["derive_only"] = True
            out["quality_gate_pass"] = False
        print(json.dumps(out, ensure_ascii=False, indent=2))
    except (Invalid, KeyError, TypeError, OSError, ValueError) as e:
        print(json.dumps({"valid": False, "quality_gate_pass": False, "error": str(e)}, ensure_ascii=False),
              file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
