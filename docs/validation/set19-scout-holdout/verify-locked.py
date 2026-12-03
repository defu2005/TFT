#!/usr/bin/env python3
"""Audit the frozen k3soju labels and optionally verify cached source clips."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MANIFESTS = (
    "holdout", "k3soju-bard-bench", "k3soju-braum-move",
    "k3soju-portal-26", "k3soju-two-owners-45", "k3soju-gold-bench-54",
)


def run(program, script, *args):
    return subprocess.check_output([program, HERE / script, *args], text=True)


def audit_clip(clip_id, output, media_dir):
    manifest_path = HERE / f"{clip_id}.json"
    manifest = json.loads(manifest_path.read_text())
    details = output / clip_id
    details.mkdir(exist_ok=True)
    if media_dir:
        run(sys.executable, "verify.py", "--manifest", manifest_path, "verify",
            media_dir / f"{clip_id}.ts", details / "frames")

    coverage = run("node", "coverage.mjs", manifest_path)
    (details / "coverage.json").write_text(coverage)
    frames = json.loads(coverage)["frames"]
    reasons = Counter()
    for frame in frames:
        reasons.update(frame["unknownByReason"])
    if manifest.get("candidates"):
        (details / "candidate-audit.jsonl").write_text(run("node", "board-audit.mjs", manifest_path))

    trace_path = details / "manual-labels.jsonl"
    trace_path.write_text(run("node", "replay-labels.mjs", manifest_path, ROOT))
    score = run("node", "score.mjs", manifest_path, trace_path)
    (details / "score.json").write_text(score)
    result = json.loads(score)
    if result["traceKind"] != "manual-labels":
        raise ValueError(f"{clip_id}: unexpected trace provenance")
    if result["outsideCaseMoves"] or result["outsideCasePositions"]:
        raise ValueError(f"{clip_id}: unexpected move or position suggestion outside a scored case")
    return {
        "clip": clip_id,
        "sourceFramesVerified": manifest["source"]["frame_count"] if media_dir else 0,
        "pngHashesVerified": len(frames) if media_dir else 0,
        "labelledFrames": len(frames),
        "completeLabelledFrames": sum(frame["known"] == 28 for frame in frames),
        "knownCells": sum(frame["known"] for frame in frames),
        "unknownByReason": dict(sorted(reasons.items())),
        "cases": [{key: case[key] for key in ("id", "status", "moves", "positionSuggestions")}
                  for case in result["cases"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--media-dir", type=Path, help="require cached CLIP.ts files and verify all source evidence")
    mode.add_argument("--labels-only", action="store_true", help="run label and cache checks without claiming media verification")
    parser.add_argument("--output", required=True, type=Path, help="directory for per-clip reports and extracted PNGs")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    try:
        clips = [audit_clip(clip_id, args.output, args.media_dir) for clip_id in MANIFESTS]
        print(json.dumps({"traceKind": "manual-labels", "mediaVerified": bool(args.media_dir), "clips": clips}, indent=2))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
