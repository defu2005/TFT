#!/usr/bin/env python3
"""Measure the capture, OCR, decision and revocation stages of a live screen trace."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import statistics


def timing(values):
    ordered = sorted(values)
    return {"samples": len(ordered), "p50": round(statistics.median(ordered), 2) if ordered else None,
            "p95": round(ordered[math.ceil(len(ordered) * .95) - 1], 2) if ordered else None}


def score(rows, stride, expected_frames, expected_fps=None):
    observations = [row for row in rows if row["type"] == "contextObservation"]
    if ([row["frame"] for row in observations] != list(range(expected_frames + 1))
            or observations[-1]["reason"] != "capture_ended" or observations[-1]["eligible"]):
        raise ValueError("expected all scheduled slots followed by the closed terminal observation")
    terminal = observations[-1]
    context = {row["frame"]: row for row in observations[:-1]}
    hud = {row["frame"]: row for row in rows if row["type"] == "hud"}
    suggestions = [row for row in rows if row["type"] == "suggestion"]
    invalidations = [row for row in rows if row["type"] == "invalidate"]
    rejected = {row["frame"]: row for row in rows if row["type"] == "staleOcrDropped"}
    measured_ocr = [row for row in [*hud.values(), *rejected.values()] if "capturedAtMs" in row]
    geometry = next((row.get("screenGeometry") for row in rows if row["type"] == "playbackStart"), None)
    if (not geometry or geometry["slots"] != expected_frames or geometry["fps"] < 1
            or (expected_fps is not None and geometry["fps"] != expected_fps)
            or terminal["mediaTimeMs"] != expected_frames * 1000 / geometry["fps"]):
        raise ValueError("screen source metadata is missing or disagrees with the capture schedule")
    frames = [row for row in context.values() if "capturedAtMs" in row and not row["reason"].startswith("capture_")]
    emitted_after_bad_context = sum(
        not row["contextAt"]["eligible"] or row["contextAt"]["phase"] != "planning"
        or row["contextAt"]["view"] != "self" for row in suggestions)
    context_floor = None
    outside_current_context = 0
    for row in rows:
        if row["type"] == "contextObservation":
            if not row["eligible"]:
                context_floor = None
            elif context_floor is None:
                context_floor = row["pts"]
        elif row["type"] == "contextTimeout":
            context_floor = None
        elif row["type"] == "suggestion" and (context_floor is None or row["at"]["pts"] < context_floor):
            outside_current_context += 1

    withdrawal = [row["emittedAtMs"] - context[at["frame"]]["captureStartedAtMs"]
                  for row in invalidations if (at := row.get("imageAt"))
                  and "captureStartedAtMs" in context.get(at["frame"], {})]

    return {
        "source_slots": len(context),
        "screen_geometry": geometry,
        "captured_usable_frames": len(frames),
        "capture_losses": Counter(row["reason"] for row in context.values() if row["reason"].startswith("capture_")),
        "ocr_due": sum(frame % stride == 0 for frame in context),
        "ocr_received": len(set(hud) | set(rejected)),
        "ocr_rejected": len(rejected),
        "eligible_frames": sum(row["eligible"] for row in context.values()),
        "suggestions": Counter(row["action"] for row in suggestions),
        "invalidations": Counter(row["reason"] for row in invalidations),
        "suggestions_with_ineligible_context": emitted_after_bad_context,
        "suggestions_outside_current_context": outside_current_context,
        "suggestions_after_capture_end": sum(row["emittedAtMediaMs"] >= terminal["mediaTimeMs"]
                                            for row in suggestions),
        "capture_ms": timing(row["capturedAtMs"] - row["captureStartedAtMs"] for row in frames),
        "capture_ready_to_ocr_received_ms": timing(row["ocrReceivedAtMs"] - row["capturedAtMs"]
                                                     for row in measured_ocr),
        "capture_ready_to_detector_ms": timing(row["detectedAtMs"] - row["capturedAtMs"] for row in frames),
        "engine_decision_ms": timing(row["decisionDurationMs"] for row in hud.values()
                                     if "decisionDurationMs" in row),
        "ocr_recognition_ms": timing(row["recognitionLatencyMs"] for row in measured_ocr),
        "ocr_received_to_suggestion_ms": timing(row["emittedAtMs"] - row["ocrReceivedAtMs"]
                                                 for row in suggestions),
        "capture_start_to_suggestion_ms": timing(row["emittedAtMs"]
                                                 - hud[row["at"]["frame"]]["captureStartedAtMs"]
                                                 for row in suggestions),
        "capture_start_to_invalidate_ms": timing(withdrawal),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--stride", type=int, required=True)
    parser.add_argument("--fps", type=int, required=True)
    parser.add_argument("--seconds", type=int, required=True)
    args = parser.parse_args()
    if min(args.stride, args.fps, args.seconds) < 1:
        parser.error("stride, fps and seconds must be positive")
    with args.trace.open() as trace:
        print(json.dumps(score(list(map(json.loads, trace)), args.stride, args.fps * args.seconds, args.fps), indent=2))


if __name__ == "__main__":
    main()
