"""Synthetic-only runner/video preflight. No file, replay or dispatch interface."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import math
import re

from runner_recovery_metrics import DEV_LABEL_KEY_RE, V5_EYE_LABELS

EVENTS = "runner/events.jsonl"
VIDEO = "video-frames.jsonl"
LABELS = "labels.json"
GAPS = "gaps.json"
EVENT_GAPS = {"throttled", "image_none", "wrong_size", "target_behind", "queue_full"}
VIDEO_GAPS = {"lobby", "operator_stop", "passive_ocr_error"}


def _checked(data, expected, name):
    if not isinstance(data, bytes):
        raise ValueError(f"{name} requires bytes")
    data = data.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"{name} SHA-256 mismatch")
    return data


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def _object(raw):
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(obj, dict):
        raise ValueError("expected JSON object")
    return obj


def _verified_rows(manifest, expected, sources):
    spec = _object(_checked(manifest, expected, "manifest"))
    rows = spec.get("rows")
    if (spec.get("schema") != "tft.synthetic.alignment.v1" or set(spec) != {"schema", "rows"}
            or not isinstance(rows, list) or not rows):
        raise ValueError("expected a nonempty synthetic manifest")
    verified, names, runs = {}, set(), set()
    for entry in rows:
        if not isinstance(entry, dict) or set(entry) != {"row", "run", "sha256_lf"}:
            raise ValueError("invalid synthetic manifest entry")
        row, run, digests = entry["row"], entry["run"], entry["sha256_lf"]
        if type(row) is not int or row <= 0 or row in verified:
            raise ValueError("invalid or duplicate row")
        if not isinstance(run, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", run) or run.casefold() in runs:
            raise ValueError("invalid or duplicate run")
        runs.add(run.casefold())
        if not isinstance(digests, dict) or set(digests) - {GAPS} != {EVENTS, VIDEO, LABELS}:
            raise ValueError("invalid source list")
        docs = {}
        for part, digest in digests.items():
            name = f"{run}/{part}"
            docs[part] = _checked(sources.get(name), digest, f"source {name}")
            names.add(name)
        verified[row] = run, docs
    if set(sources) != names:
        raise ValueError("unexpected source")
    return verified


def _index(raw, row, run, video, errors):
    """Use the physical JSONL line for video even after hold, error or broken records."""
    lines = raw.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    clock = "capturedMonotonicSeconds" if video else "captureMonotonicSeconds"
    previous = -1
    captures, frame_keys, meta, rows_present = {}, {}, Counter(), set()
    for line, raw_line in enumerate(lines):
        # After CRLF normalization, any other raw line break can shift the
        # label producer's splitlines() indices relative to JSONL byte lines.
        # Check before JSON decoding so escaped text such as "\\u2028" is safe.
        if video and re.search(rb"[\r\v\f\x1c-\x1e]|\xc2\x85|\xe2\x80[\xa8\xa9]", raw_line):
            errors["ambiguous_line_break"] += 1
            continue
        try:
            item = _object(raw_line)
        except ValueError:
            errors["malformed_video" if video else "malformed_event"] += 1
            continue
        if (type(item.get("row", row)) is not int or item.get("row", row) != row
                or item.get("run", run) != run):
            errors["wrong_session"] += 1
            continue
        if video and "event" in item:
            meta["held" if item["event"] == "held_video_frame" else "other"] += 1
            if item["event"] == "video_finished":
                count = item.get("droppedFrames")
                if type(count) is not int or count < 0 or "droppedFrames" in meta:
                    errors["invalid_recorder_summary"] += 1
                else:
                    meta["droppedFrames"] = count
            continue
        frame, t = item.get("frame"), item.get(clock)
        if type(frame) is not int or frame < 0:
            errors["invalid_frame"] += 1
            continue
        # Preserve float equality through JSON. Never silently round a large integer.
        if (type(t) not in (int, float) or (type(t) is int and t > 2**53)
                or t < 0 or not math.isfinite(t)):
            errors["invalid_clock"] += 1
            continue
        if t < previous:
            errors["clock_reversed"] += 1
        previous = t
        key = line if video else frame
        if key in captures:
            errors["duplicate_runner_frame"] += 1
            continue
        captures[key] = t
        if not video:
            rows_present.add("row" in item)
            if item.get("frameKey") is not None:
                frame_keys[frame] = item["frameKey"]
    if len(rows_present) > 1:
        errors["partial_event_rows"] += 1
    if not captures:
        errors["empty_video" if video else "empty_events"] += 1
    return captures, frame_keys, meta


def _gap_counts(gaps, notes, reasons, errors):
    # Synthetic fixture evidence only. No cause can be inferred from a gap alone.
    keys = {str(n) for n in gaps}
    if not isinstance(notes, dict) or set(notes) - keys or any(
            not isinstance(v, str) or v not in reasons for v in notes.values()):
        errors["invalid_gap_evidence"] += 1
        notes = {}
    return dict(Counter(notes.get(n, "unknown") for n in sorted(keys)))


def _sidecar(raw, errors):
    try:
        return _object(raw)
    except ValueError:
        errors["invalid_sidecar"] += 1
        return {}


def _align_row(row, run, docs):
    errors = Counter()
    events, supplied_keys, _ = _index(docs[EVENTS], row, run, False, errors)
    video, _, meta = _index(docs[VIDEO], row, run, True, errors)
    labels = _sidecar(docs[LABELS], errors)
    gaps = _sidecar(docs.get(GAPS, b"{}"), errors)
    if set(gaps) - {"event_frames", "video_lines"}:
        errors["invalid_gap_summary"] += 1

    by_time = defaultdict(list)
    for frame, t in events.items():
        by_time[t].append(frame)
    times = set(video.values())
    if len(times) < len(video):
        errors["duplicate_video_times"] = len(video) - len(times)
    event_gaps = {frame for frame, t in events.items() if t not in times}
    video_gaps = {line for line, t in video.items() if t not in by_time}
    event_reasons = _gap_counts(event_gaps, gaps.get("event_frames", {}), EVENT_GAPS, errors)
    video_reasons = _gap_counts(video_gaps, gaps.get("video_lines", {}), VIDEO_GAPS, errors)

    physical = {f"{row}:{line}": line for line in video}
    mapped, labeled_lines = {}, set()
    unique = 0
    for key, value in labels.items():
        match = DEV_LABEL_KEY_RE.fullmatch(key)
        if (not match or match[1] != str(row) or not isinstance(value, str)
                or value not in V5_EYE_LABELS):
            errors["invalid_label"] += 1
            continue
        if key not in physical:
            errors["label_not_frame"] += 1
            continue
        line = physical[key]
        labeled_lines.add(line)
        candidates = by_time.get(video[line], [])
        if len(candidates) != 1:
            errors["ambiguous_labels" if candidates else "labels_without_event"] += 1
            continue
        unique += 1
        frame = candidates[0]
        if frame in mapped:
            errors["reused_event"] += 1
            continue
        mapped[frame] = key
    for frame, key in supplied_keys.items():
        if mapped.get(frame) != key:
            errors["frame_key_conflict"] += 1
    if not mapped:
        errors["empty_map"] += 1

    # Check the reverse direction against the explicit event and physical line.
    by_capture = {video[line]: key for key, line in physical.items() if key in labels}
    verified = sum(frame in events and by_capture.get(events[frame]) == key
                   for frame, key in mapped.items())
    if verified != len(labels) or verified != len(mapped):
        errors["incomplete_alignment"] += 1
    return mapped, {
        "run": run, "errors": dict(errors), "events": len(events), "video_frames": len(video),
        "held_lines": meta["held"], "other_lines": meta["other"], "labels": len(labels),
        "labels_with_unique_event": unique, "verified_links": verified,
        "ambiguous_labels": errors["ambiguous_labels"], "labels_without_event": errors["labels_without_event"],
        "duplicate_event_times": len(events) - len(by_time),
        "events_without_label": len(events) - len(mapped), "video_without_label": len(video) - len(labeled_lines),
        "events_without_video": len(event_gaps), "video_without_event": len(video_gaps),
        "event_gap_reasons": event_reasons, "video_gap_reasons": video_reasons, "droppedFrames": meta.get("droppedFrames"),
    }


def align_synthetic(manifest: bytes, manifest_sha256: str, sources: dict[str, bytes]) -> dict:
    """Check all source hashes first. Withhold every map if any row is invalid."""
    rows = _verified_rows(manifest, manifest_sha256, sources)
    maps, reports = {}, {}
    for row, (run, docs) in rows.items():
        maps[row], reports[row] = _align_row(row, run, docs)
    ok = all(not report["errors"] for report in reports.values())
    return {"ok": ok, "manifest_sha256_lf": manifest_sha256,
            "by_row": reports, "frame_to_label_key_by_row": maps if ok else {}}
