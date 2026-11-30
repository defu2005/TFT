"""Audit freshness of archived Nifty collector events against separately labelled HUD frames."""

import argparse
from bisect import bisect_right
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

FIELDS = ("stage", "timer", "gold", "level", "xp", "streak")
DEFAULT_WINDOWS = (0, 1000, 2000, 5000)
LIMIT = 8 * 1024 * 1024


def read_rows(path):
    with path.open("rb") as handle:
        raw = handle.read(LIMIT + 1)
    if not raw or len(raw) > LIMIT:
        raise ValueError(f"{path.name}: expected a nonempty JSONL file no larger than 8 MiB")
    rows = [json.loads(line, parse_float=Decimal) for line in raw.splitlines() if line.strip()]
    if not rows or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"{path.name}: expected JSONL objects")
    return rows, sha256(raw).hexdigest()


def time_ms(row):
    value = row.get("t_file_s")
    if type(value) not in (int, Decimal):
        raise ValueError("Expected a media timestamp in seconds.")
    milliseconds = value * 1000
    if not 0 <= milliseconds <= 86400000 or int(milliseconds) != milliseconds:
        raise ValueError("Expected a timestamp aligned to milliseconds in one media day.")
    return int(milliseconds)


def normalize(field, value):
    if value is None:
        return value
    if field == "stage":
        if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*", value):
            raise ValueError("Invalid stage label.")
        return value
    if field == "xp":
        if isinstance(value, str) and re.fullmatch(r"[0-9]+/[0-9]+", value):
            value = [int(number) for number in value.split("/")]
        if (not isinstance(value, list) or len(value) != 2
                or any(type(number) is not int for number in value) or not 0 <= value[0] <= value[1] or value[1] < 1):
            raise ValueError("Invalid XP value.")
        return tuple(value)
    if type(value) is not int or value < 0:
        raise ValueError(f"Invalid {field} value.")
    return value


def collector(rows):
    streams = {field: ([], []) for field in FIELDS}
    source = rows[0].get("source")
    commits = set()
    if not isinstance(source, str) or not source:
        raise ValueError("Collector lacks a media source.")
    for row in rows:
        field, revision = row.get("field"), row.get("reader_commit")
        if (row.get("schemaVersion") != 2 or row.get("src") != "ocr" or row.get("source") != source
                or field not in streams or "value" not in row or not isinstance(revision, str)
                or not re.fullmatch(r"[a-f0-9]{7,40}", revision)):
            raise ValueError("Expected v2 OCR collector events from one media source.")
        commits.add(revision)
        times, values = streams[field]
        event_time = time_ms(row)
        if times and event_time <= times[-1]:
            raise ValueError(f"Repeated or unordered {field} timestamp.")
        times.append(event_time)
        values.append(normalize(field, row["value"]))
    if len(commits) != 1:
        raise ValueError("Expected one reader revision.")
    return source, next(iter(commits)), streams


def score(streams, labels, window_ms):
    scores = {field: Counter() for field in FIELDS}
    frames_with_hidden_emission = 0
    partial_frames = 0
    seen_times = set()
    for row in labels:
        moment = time_ms(row)
        visibility = row.get("hud_visible")
        if moment in seen_times or (type(visibility) is not bool and visibility != "partial"):
            raise ValueError("Expected unique label timestamps and explicit HUD visibility.")
        seen_times.add(moment)
        hidden = visibility is False
        partial_frames += visibility == "partial"
        emitted_on_hidden = False
        for field, (times, values) in streams.items():
            expected = normalize(field, row.get(field))
            counts = scores[field]
            if not hidden and expected is None:
                counts["unlabeled"] += 1
                continue
            if hidden and expected is not None:
                raise ValueError("Hidden HUD label contains a visible field value.")
            index = bisect_right(times, moment) - 1
            if index < 0:
                status, actual = "absent", None
            elif values[index] is None:
                status, actual = "withdrawn", None
            elif moment - times[index] > window_ms:
                status, actual = "stale", None
            else:
                status, actual = "emitted", values[index]
            if hidden:
                counts["hidden"] += 1
                if status == "emitted":
                    counts["emitted_on_hidden"] += 1
                    emitted_on_hidden = True
                continue
            counts["visible"] += 1
            counts["correct" if status == "emitted" and actual == expected else
                   "wrong" if status == "emitted" else status] += 1
        frames_with_hidden_emission += emitted_on_hidden
    result = {}
    for field, counts in scores.items():
        row = {key: counts[key] for key in ("visible", "correct", "wrong", "stale", "withdrawn", "absent",
                                             "unlabeled", "hidden", "emitted_on_hidden")}
        emitted = counts["correct"] + counts["wrong"]
        labeled = counts["visible"] + counts["hidden"]
        result[field] = dict(row,
                             coverage=emitted / counts["visible"] if counts["visible"] else None,
                             accuracy=counts["correct"] / emitted if emitted else None,
                             false_confident_rate=(counts["wrong"] + counts["emitted_on_hidden"]) / labeled
                             if labeled else None)
    return {"labeled_frames": len(labels), "partial_frames": partial_frames,
            "hidden_emission_frames": frames_with_hidden_emission, "fields": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collector", type=Path)
    parser.add_argument("labels", type=Path, nargs="+")
    parser.add_argument("--window-ms", type=int, action="append")
    args = parser.parse_args()
    windows = sorted(set(args.window_ms or DEFAULT_WINDOWS))
    if len(windows) > 12 or any(not 0 <= window <= 60000 for window in windows):
        parser.error("Pass at most 12 distinct windows from 0 to 60000 milliseconds.")
    try:
        events, source_hash = read_rows(args.collector)
        source, reader, streams = collector(events)
        label_sets = []
        seen_hashes = set()
        for path in args.labels:
            labels, digest = read_rows(path)
            if digest in seen_hashes:
                raise ValueError("Duplicate label artifact.")
            seen_hashes.add(digest)
            label_sets.append({"file": path.name, "sha256": digest,
                               "windows_ms": {window: score(streams, labels, window) for window in windows}})
        report = {
            "schema": "tft.hud-freshness-audit.v1", "source": source, "reader_commit": reader,
            "collector_sha256": source_hash, "collector_events": len(events), "label_sets": label_sets,
            "raw_media_verified": False,
        }
        print(json.dumps(report, indent=2))
    except (OSError, ValueError, ArithmeticError) as exc:
        parser.exit(2, f"HUD freshness audit: {exc}\n")


if __name__ == "__main__":
    main()
