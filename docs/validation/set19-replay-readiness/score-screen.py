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


def score(rows, stride):
    context = {row["frame"]: row for row in rows if row["type"] == "contextObservation"}
    hud = {row["frame"]: row for row in rows if row["type"] == "hud"}
    suggestions = [row for row in rows if row["type"] == "suggestion"]
    invalidations = [row for row in rows if row["type"] == "invalidate"]
    drops = {row["frame"] for row in rows if row["type"] == "staleOcrDropped"}
    frames = [row for row in context.values() if "capturedAtMs" in row and not row["reason"].startswith("capture_")]
    emitted_after_bad_context = sum(
        not row["contextAt"]["eligible"] or row["contextAt"]["phase"] != "planning"
        or row["contextAt"]["view"] != "self" for row in suggestions)
    withdrawal = [row["emittedAtMs"] - context[at["frame"]]["captureStartedAtMs"]
                  for row in invalidations if (at := row.get("imageAt"))
                  and "captureStartedAtMs" in context.get(at["frame"], {})]

    return {
        "source_slots": len(context),
        "captured_usable_frames": len(frames),
        "capture_losses": Counter(row["reason"] for row in context.values() if row["reason"].startswith("capture_")),
        "ocr_due": sum(frame % stride == 0 for frame in context),
        "ocr_received": len(set(hud) | drops),
        "ocr_rejected": len(drops),
        "eligible_frames": sum(row["eligible"] for row in context.values()),
        "suggestions": Counter(row["action"] for row in suggestions),
        "invalidations": Counter(row["reason"] for row in invalidations),
        "suggestions_with_ineligible_context": emitted_after_bad_context,
        "capture_ms": timing(row["capturedAtMs"] - row["captureStartedAtMs"] for row in frames),
        "capture_ready_to_ocr_received_ms": timing(row["ocrReceivedAtMs"] - row["capturedAtMs"]
                                                     for row in hud.values()),
        "ocr_recognition_ms": timing(row["recognitionLatencyMs"] for row in hud.values()),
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
    args = parser.parse_args()
    if args.stride < 1:
        parser.error("--stride must be positive")
    with args.trace.open() as trace:
        print(json.dumps(score(list(map(json.loads, trace)), args.stride), indent=2))


if __name__ == "__main__":
    main()
