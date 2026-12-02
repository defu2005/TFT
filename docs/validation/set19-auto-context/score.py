#!/usr/bin/env python3
"""Score Set 19 auto-context JSONL after playback using frozen source PTS."""
from bisect import bisect_right
from collections import Counter
import argparse
import json
import math
from pathlib import Path
import statistics


def score(manifest, rows):
    source = manifest["source"]
    intervals = manifest["intervals"]
    boundaries = [label["start_pts"] for label in intervals]
    numerator, denominator = source["time_base"]
    ms_per_tick = numerator * 1000 / denominator
    first_pts = source["first_pts"]

    def media_time(pts):
        return (pts - first_pts) * ms_per_tick

    def label_at(pts):
        index = bisect_right(boundaries, pts) - 1
        if index >= 0 and pts < intervals[index]["end_pts"]:
            return intervals[index]
        return None

    def safe(label):
        return label["phase"] == "planning" and label["view"] == "self"

    def group(label):
        return "/".join(label[field] for field in ("phase", "view"))

    coverage = {}
    emitted = Counter()
    suppressed = Counter()
    planning_rounds = Counter()
    latency = []
    displayed = []
    active = None
    previous_pts = None
    context_floor = None
    observations = []
    unsafe = []
    stale = []
    hud = Counter()
    for row in rows:
        kind = row["type"]
        if kind == "contextObservation":
            observations.append(row)
            pts = row["pts"]
            if row["timeBase"] != source["time_base"] or (previous_pts is not None and pts <= previous_pts):
                raise ValueError("Replay detector clock differs from the manifest")
            previous_pts = pts
            context_floor = (context_floor if context_floor is not None else pts) if row["eligible"] else None
            label = label_at(pts)
            if label:
                counts = coverage.setdefault(group(label), Counter())
                counts["frames"] += 1
                counts["phase_match"] += row["phase"] == label["phase"]
                counts["view_match"] += row["view"] == label["view"]
                counts["phase_unknown"] += row["phase"] == "unknown"
                counts["view_unknown"] += row["view"] == "unknown"
                counts["eligible"] += row["eligible"]
        elif kind == "contextTimeout":
            context_floor = None
        elif kind == "hud":
            hud["emitted"] += 1
            economy = row.get("gold") is not None and row.get("level") is not None
            hud["economy_xp"] += economy and row.get("xp") is not None
            shop = row.get("shopSlots")
            hud["complete_shop_roll_price"] += (
                economy and row.get("rerollPrice") is not None and
                isinstance(shop, list) and len(shop) == 5 and all(slot is not None for slot in shop)
            )
            hud["bench_vacancy"] += row.get("benchFreeSlot") is not None
            hud["hp"] += row.get("hp") is not None
        elif kind in {"abstain", "staleOcrDropped"}:
            suppressed[row["reason"]] += 1
        elif kind in {"suggestion", "invalidate"}:
            event_ms = row["emittedAtMediaMs"]
            if active is not None:
                displayed.append((active, event_ms, row.get("reason", kind)))
                active = None
            if kind == "invalidate":
                continue
            active = event_ms
            emitted[row["action"]] += 1
            latency.append(event_ms - row["mediaTimeMs"])
            label = label_at(first_pts + event_ms / ms_per_tick)
            if label and not safe(label):
                unsafe.append({"at": row["at"], "emitted_ms": event_ms, "label": group(label)})
            if label and safe(label):
                planning_rounds[f'{label["round"]}/{row["action"]}'] += 1
            if context_floor is None or row["at"]["pts"] < context_floor:
                stale.append({"at": row["at"], "context_floor": context_floor, "emitted_ms": event_ms})
    if len(observations) != source["frame_count"]:
        raise ValueError(f"Expected {source['frame_count']} source observations, read {len(observations)}")
    if active is not None:
        raise ValueError("Replay log ended while a suggestion was active")
    delays = []
    guard_boundaries = []
    for label in intervals:
        if safe(label):
            continue
        first = label["start_frame"]
        last = label["end_frame"]
        start_ms = media_time(label["start_pts"])
        if first and observations[first - 1]["eligible"]:
            closed = next((row for row in observations[first:last] if not row["eligible"]), None)
            guard_boundaries.append({
                "frame": first, "label": group(label), "status": "observed" if closed else "missed_interval",
                "detector_frame": closed["frame"] if closed else None,
                "guard_latency_ms": round(closed["emittedAtMediaMs"] - start_ms, 3) if closed else None,
                "reason": closed["reason"] if closed else None,
            })
        else:
            guard_boundaries.append({"frame": first, "label": group(label), "status": "already_closed"})
        for active_from, active_until, reason in displayed:
            if active_from < start_ms < active_until:
                delays.append({"frame": label["start_frame"], "label": group(label),
                               "withdrawal_ms": round(active_until - start_ms, 3), "reason": reason})
    return {
        "source_frames": len(observations),
        "coverage": coverage,
        "hud": hud,
        "suggestions": emitted,
        "labeled_planning_suggestions": planning_rounds,
        "suppressed": suppressed,
        "unsafe_suggestions": unsafe,
        "stale_context_suggestions": stale,
        "guard_at_labeled_boundaries": guard_boundaries,
        "withdrawal_delays_at_labeled_boundaries": delays,
        "suggestion_latency_ms": {
            "p50": statistics.median(latency) if latency else None,
            "p95": sorted(latency)[math.ceil(len(latency) * .95) - 1] if latency else None,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("replay_log", type=Path)
    args = parser.parse_args()
    with args.replay_log.open() as log:
        print(json.dumps(score(json.loads(args.manifest.read_text()), map(json.loads, log)), indent=2))


if __name__ == "__main__":
    main()
