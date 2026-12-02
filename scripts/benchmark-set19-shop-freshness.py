#!/usr/bin/env python3
"""Run or score the SHA-verified Set 19 shop freshness benchmarks at 1x."""

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import time


ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Case:
    video: str
    profile: str
    fixture: str
    config: str = "config.json"
    bench: bool = False

    def labels(self):
        return json.loads((ROOT / "src/data/fixtures" / self.fixture / "input.json").read_text())


CASES = {
    "buy": Case("buy.mp4", "un33d-2946880569-buy-1080p.json", "set19-live-varus"),
    "paid": Case("paid.mp4", "un33d-2946880569-1080p.json", "set19-live-roll", bench=True),
    "free": Case("free.mp4", "un33d-2946880569-game2-1080p.json", "set19-live-game2", "roll-config.json", True),
    "scarra": Case("scarra.ts", "scarra-2946515910-1080p.json", "set19-independent-scarra"),
}


def run(args):
    args.output_dir.mkdir(parents=True, exist_ok=True)
    verified = set()
    for name in args.cases:
        case = CASES[name]
        video = (args.media_dir / case.video).resolve()
        if name not in verified:
            with video.open("rb") as media:
                sha256 = hashlib.file_digest(media, "sha256").hexdigest()
            if sha256 != case.labels()["source"]["media_sha256"]:
                raise ValueError(f"unexpected media SHA-256 for {video}")
            verified.add(name)
        config = CASES["paid"] if name == "scarra" else case
        command = [
            "node", "scripts/replay-set19-hud.js", "--video", str(video),
            "--profile", f"scripts/hud-campaign/{case.profile}",
            "--config", f"src/data/fixtures/{config.fixture}/{config.config}",
            "--planning-clip", "--stride", "6", "--rust-shop-guard",
        ]
        if case.bench:
            command.append("--assume-bench-space")
        index = 1
        while (args.output_dir / f"{name}-{index}.jsonl").exists():
            index += 1
        stem = args.output_dir / f"{name}-{index}"
        started = time.monotonic()
        with stem.with_suffix(".jsonl").open("x") as trace, stem.with_suffix(".stderr").open("x") as err:
            with subprocess.Popen(command, cwd=args.checkout, stdout=subprocess.PIPE, stderr=err, text=True,
                                  env={**os.environ, "OMP_THREAD_LIMIT": "1"}) as process:
                for line in process.stdout:
                    observed_at = time.time_ns() / 1_000_000
                    trace.write(json.dumps({**json.loads(line), "benchObservedAtMs": observed_at}) + "\n")
                code = process.wait()
        (stem.with_suffix(".status.json")).write_text(json.dumps({
            "exitCode": code, "wallSeconds": round(time.monotonic() - started, 3),
        }) + "\n")
        print(stem, f"exit {code}", flush=True)
        if code:
            raise SystemExit(code)


def percentile95(values):
    if values:
        return round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 3)
    return None


def summarize(path):
    case = CASES[path.stem.split("-", 1)[0]]
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    start = rows[0]
    numerator, denominator = start["timeBase"]
    if start["type"] != "playbackStart":
        raise ValueError(f"{path} is missing the shared start")
    counts = Counter(row["type"] for row in rows)
    suggestions = [row for row in rows if row["type"] == "suggestion"]
    changes = [row for row in rows if row["type"] == "shopChange"]

    def media_ms(pts):
        return (pts - start["firstPts"]) * numerator * 1000 / denominator

    status_file = path.with_suffix(".status.json")
    result = {
        "run": str(path),
        **(json.loads(status_file.read_text()) if status_file.exists() else {}),
        "ocrResults": counts["hud"] + counts["staleOcrDropped"],
        "held": counts["ocrHeld"],
        "dropped": counts["staleOcrDropped"],
        "dropReasons": Counter(row["reason"] for row in rows if row["type"] == "staleOcrDropped"),
        "readerSkipped": max((row.get("droppedFrames") or 0 for row in rows), default=0),
        "suggestions": len(suggestions),
        "imageToSuggestionP95Ms": percentile95([row["emittedAtMediaMs"] - media_ms(row["at"]["pts"]) for row in suggestions]),
        "freshnessWaitP95Ms": percentile95([row["emittedAtMs"] - row["ocrReceivedAtMs"]
                                            for row in suggestions if "ocrReceivedAtMs" in row]),
        "coverEvents": [[row["type"], row["frame"], row["pts"], row["shopVersion"]]
                        for row in rows if row["type"] in {"shopCovered", "shopVisible"}],
        "events": [],
    }
    if path.stem.startswith("scarra"):
        result["changesFrames1200To1799"] = sum(1200 <= row["frame"] <= 1799 for row in changes)

    for event in case.labels()["events"]:
        if event["type"] not in {"buy", "reroll", "ui_change"}:
            continue
        at = event["timing"]["at"]
        threshold = media_ms(at["pts"])
        scored = {"id": event["id"], "at": at, "mediaTimeMs": round(threshold, 3)}
        old = [row for row in suggestions if row["at"]["pts"] < at["pts"]]
        before = [row for row in old if row["emittedAtMediaMs"] < threshold]
        scored["oldSuggestions"] = sum(row["emittedAtMediaMs"] >= threshold for row in old)
        if before:
            row = before[-1]
            scored["lastPreEventSuggestion"] = {key: row[key] for key in
                ("at", "action", "goldCost", "emittedAtMediaMs", "shopVersion", "validUntilMediaMs")}
            for key in ("unitId", "slot"):
                if key in row:
                    scored["lastPreEventSuggestion"][key] = row[key]
        if event["type"] == "ui_change":
            abstain = next((row for row in rows if row["type"] == "abstain"
                            and row.get("at", {}).get("pts", -math.inf) >= at["pts"]
                            and row["reason"] == "bench_vacancy_unobserved"), None)
            if abstain:
                scored["abstain"] = {key: abstain[key] for key in ("at", "reason", "emittedAtMediaMs")}
                withdrawal = next((row for row in rows if row["type"] == "invalidate"
                                   and row.get("at") == abstain["at"]), None)
            else:
                withdrawal = None
        else:
            confirmation = next((row for row in changes if at["frame"] <= row["frame"] <= at["frame"] + 8), None)
            if confirmation:
                scored["confirmation"] = {key: confirmation[key] for key in ("frame", "pts", "mediaTimeMs", "shopVersion")}
                scored["confirmation"]["detectedAtMediaMs"] = round(
                    confirmation["detectedAtMs"] - start["playbackStartMs"], 3)
                withdrawal = next((row for row in rows if row["type"] == "invalidate"
                                   and row.get("imageAt", {}).get("pts") == confirmation["pts"]
                                   and row["reason"] == "shop_changed"), None)
            else:
                withdrawal = None
        if withdrawal:
            scored["withdrawal"] = {key: withdrawal[key] for key in ("at", "reason", "emittedAtMediaMs", "suggestionFrame")}
            scored["withdrawal"]["delayMs"] = round(withdrawal["emittedAtMediaMs"] - threshold, 3)
        result["events"].append(scored)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("run")
    replay.add_argument("--checkout", type=Path, default=ROOT)
    replay.add_argument("--media-dir", type=Path, required=True)
    replay.add_argument("--output-dir", type=Path, required=True)
    replay.add_argument("cases", nargs="+", choices=CASES)
    score = commands.add_parser("summarize")
    score.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        for path in args.logs:
            print(json.dumps(summarize(path), ensure_ascii=False))


if __name__ == "__main__":
    main()
