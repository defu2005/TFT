"""Run the 444-frame scout replay at 1× with controlled CPU contention."""
import argparse
from collections import Counter
from math import ceil
import json
import os
from pathlib import Path
import subprocess
import time


def percentiles(values):
    ordered = sorted(values)
    if not ordered:
        return {"n": 0}
    if len(ordered) == 1:
        return {"n": 1, "singleMs": round(ordered[0], 3)}
    return {"n": len(ordered), **{
        f"p{n}Ms": round(ordered[ceil(len(ordered) * n / 100) - 1], 3) for n in (50, 95)
    }}


def summarize(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    contexts = [row for row in rows if row["type"] == "contextObservation"]
    suggestions = [row for row in rows if row["type"] == "suggestion"]
    positions = [row for row in suggestions if row["action"] == "position"]
    opened = next((row["mediaTimeMs"] for row in contexts if row["frame"] >= 270 and row["eligible"]), None)
    matching = [row for row in positions if (
        row["unitId"], row["opponentId"], row["from"]["row"], row["from"]["col"],
        row["to"]["row"], row["to"]["col"], row["scoutEvidence"]["afterAt"]["frame"]
    ) == ("galio", "opponent-fixture", 3, 4, 3, 3, 228)]
    correct = [row for row in matching if 270 <= row["at"]["frame"] < 342 and
               4500 <= row["emittedAtMediaMs"] < 5700]
    # Independent camera ranges from the fixture schedule. Detector eligibility is checked separately.
    self_periods = [(0, 800), (1600, 2200), (3200, 3800), (4500, 5700), (6300, 6900)]
    wrong_context = [row for row in suggestions if not row["contextAt"]["eligible"] or
                     not any(start <= row["emittedAtMediaMs"] < end for start, end in self_periods)]
    drops = Counter(row["reason"] for row in rows if row["type"] in {"staleOcrDropped", "ocrDecisionDropped"})
    ocr = sum(row["type"] in {"hud", "staleOcrDropped"} for row in rows)
    start = rows[0]["playbackStartMs"]
    return {
        "contextTimeout": sum(row["type"] == "contextTimeout" for row in rows),
        "contextFrames": len(contexts),
        "ocrScheduled": 74, "ocrProcessed": ocr, "ocrSkipped": 74 - ocr, "ocrGuardDrops": dict(drops),
        "scoutRevisions": sum(row["type"] == "scoutMove" for row in rows),
        "correctPosition": min(1, len(correct)), "repeatedPosition": max(0, len(matching) - 1),
        "wrongPosition": len(positions) - len(matching) + int(bool(matching) and not correct),
        "wrongContextSuggestions": len(wrong_context),
        "rollSuggestions": sum(row["action"] == "roll" for row in suggestions),
        "positionLatency": percentiles([row["emittedAtMediaMs"] - opened for row in correct] if opened is not None else []),
        "contextApplyLatency": percentiles([row["emittedAtMediaMs"] - row["mediaTimeMs"] for row in contexts]),
        "detectorResultFromPts": percentiles([row.get("framePreparedAtMs", row["detectedAtMs"]) - start - row["mediaTimeMs"]
                                              for row in contexts]),
        "nodeReceiveFromPts": percentiles([row["detectorReceivedAtMs"] - start - row["mediaTimeMs"] for row in contexts
                                          if "detectorReceivedAtMs" in row]),
        "readToDetectorResult": percentiles([row["framePreparedAtMs"] - row["frameReadAtMs"] for row in contexts
                                             if "framePreparedAtMs" in row]),
    }


def cpu_snapshot():
    quota = Path("/sys/fs/cgroup/cpu.max")
    counters = Path("/sys/fs/cgroup/cpu.stat")
    return {
        "affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        "quota": quota.read_text().strip() if quota.exists() else None,
        "counters": {key: int(value) for key, value in map(str.split, counters.read_text().splitlines())}
        if counters.exists() else {},
    }


def run(args, index):
    transcript = args.output / f"run-{index}.jsonl"
    burners = []
    command = [
        "node", "scripts/replay-set19-hud.js", "--video", str(args.media / "smoke/smoke.mp4"),
        "--profile", "scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json",
        "--scout-profile", str(args.media / "smoke/board-profile.json"),
        "--config", str(args.media / "combined.json"), "--auto-context", "--combined-pilot",
        "--stride", "6", "--max-age-ms", "450",
    ]
    before = cpu_snapshot()
    started_ms = time.time_ns() / 1_000_000
    try:
        for _ in range(args.workers):
            burners.append(subprocess.Popen(["yes"], stdout=subprocess.DEVNULL))
        with transcript.open("w") as trace, transcript.with_suffix(".stderr").open("w") as errors:
            subprocess.run(command, cwd=args.checkout, stdout=trace, stderr=errors, check=True,
                           env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    finally:
        for worker in burners:
            worker.terminate()
        for worker in burners:
            worker.wait()
    with transcript.open() as trace:
        clock = json.loads(next(trace))["playbackStartMs"]
    result = {
        "workers": args.workers, "startupMs": round(clock - started_ms, 3),
        "wallMs": round(time.time_ns() / 1_000_000 - started_ms, 3), "cpuBefore": before,
        "cpuAfter": cpu_snapshot(), "trace": str(transcript), **summarize(transcript),
    }
    transcript.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=Path.cwd())
    parser.add_argument("--media", type=lambda name: Path(name).resolve(), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=0, help="number of busy yes processes")
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if args.workers < 0 or args.repeat < 1:
        parser.error("workers must be nonnegative and repeat positive")
    args.output.mkdir(parents=True, exist_ok=True)
    for index in range(1, args.repeat + 1):
        run(args, index)


if __name__ == "__main__":
    main()
