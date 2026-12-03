#!/usr/bin/env python3
"""Run or score the SHA-verified Set 19 shop freshness benchmarks at 1x."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import time


ROOT = Path(__file__).resolve().parent.parent
ACTION_BY_EVENT = {"buy": "buy", "reroll": "roll", "buy_xp": "xp"}


class BenchmarkError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def read_trace(path, source, pts=None):
    try:
        with path.open() as stream:
            rows = [json.loads(line) for line in stream]
    except FileNotFoundError as error:
        raise BenchmarkError("insufficient_data", f"missing trace: {path}") from error
    except (OSError, ValueError) as error:
        raise BenchmarkError("execution_error", f"invalid trace: {path}: {error}") from error
    if not rows or any(not isinstance(row, dict) or not isinstance(row.get("type"), str) for row in rows):
        raise BenchmarkError("insufficient_data", f"missing or incomplete trace: {path}")
    start = rows[0]
    if (start.get("type"), start.get("timeBase"), start.get("firstPts")) != (
        "playbackStart", source.get("time_base"), source.get("first_pts")
    ):
        raise BenchmarkError("execution_error", f"trace source clock differs from fixture: {path}")
    if len(rows) == 1:
        raise BenchmarkError("insufficient_data", f"trace contains only the start record: {path}")
    for row in rows:
        at = row.get("at") or row
        if pts is not None and "pts" in at:
            frame = at.get("frame")
            if type(frame) is not int or not 0 <= frame < len(pts) or pts[frame] != at["pts"]:
                raise BenchmarkError("execution_error", f"record differs from source frame/PTS: {path} {at}")
        if row["type"] != "suggestion":
            continue
        at = row.get("at")
        if (not isinstance(at, dict) or type(at.get("pts")) is not int or at["pts"] < start["firstPts"]
                or type(at.get("frame")) is not int or not 0 <= at["frame"] < source["frame_count"]
                or any(type(row.get(key)) not in (int, float) or not math.isfinite(row[key])
                       for key in ("emittedAtMediaMs", "validUntilMediaMs"))):
            raise BenchmarkError("execution_error", f"invalid suggestion timing: {path}")
        numerator, denominator = start["timeBase"]
        captured = (at["pts"] - start["firstPts"]) * numerator * 1000 / denominator
        if row["emittedAtMediaMs"] + 1 < captured or row["validUntilMediaMs"] <= captured:
            raise BenchmarkError("execution_error", f"suggestion emitted before capture or with invalid expiry: {path}")
    return rows


def observed(details, name):
    field = details.get(name, {})
    return field.get("value") if field.get("status") == "observed" else None


def active_before(rows, suggestion, threshold):
    expires = suggestion["validUntilMediaMs"]
    frame = suggestion["at"]["frame"]
    for row in rows:
        emitted = row.get("emittedAtMediaMs")
        if emitted is None or not suggestion["emittedAtMediaMs"] <= emitted < threshold:
            continue
        if row.get("suggestionFrame") != frame:
            continue
        if row["type"] == "invalidate":
            return False
        if row["type"] == "suggestionRefresh" and emitted < expires:
            expires = row["validUntilMediaMs"]
    return expires > threshold


def score_action(rows, event, media_ms):
    at = event["timing"]["at"]
    threshold = media_ms(at["pts"])
    details = event.get("details", {})
    expected = {"action": ACTION_BY_EVENT[event["type"]], "goldCost": observed(details, "price")}
    if event["type"] == "buy":
        expected.update(slot=observed(details, "shop_slot"), unitId=(observed(details, "identity") or {}).get("id"))
    old = [row for row in rows if row["type"] == "suggestion" and row["at"]["pts"] < at["pts"]]
    result = {"oldSuggestions": sum(row["emittedAtMediaMs"] >= threshold for row in old), "expected": expected}
    if any(value is None for value in expected.values()):
        return {**result, "score": "insufficient_data"}

    active = None
    matched = None
    ended_by = None
    for row in rows:
        emitted = row.get("emittedAtMediaMs")
        if emitted is None or emitted > threshold:
            continue
        if row["type"] == "suggestion" and emitted < threshold and row["at"]["pts"] < at["pts"]:
            if active is not None and active is matched:
                ended_by = "replaced"
            active = row.copy()
            if all(row.get(key) == value for key, value in expected.items()):
                matched = active
                ended_by = None
        elif (row["type"] == "suggestionRefresh" and active is not None
              and row.get("suggestionFrame") == active["at"]["frame"]
              and emitted < active["validUntilMediaMs"]):
            active["validUntilMediaMs"] = row["validUntilMediaMs"]
        elif (row["type"] == "invalidate" and active is not None
              and row.get("suggestionFrame") == active["at"]["frame"]):
            if active is matched:
                ended_by = row.get("reason", "invalidated")
            active = None
    if active is not None and active is matched and active["validUntilMediaMs"] <= threshold:
        active = None
        ended_by = "state_expired"
    return {**result, "score": "scored", "correctBeforeEvent": matched is not None,
            "activeMatch": matched is not None and active is matched, "endedBy": ended_by}


@dataclass(frozen=True)
class Case:
    video: str
    profile: str
    fixture: str
    config: str = "config.json"
    bench: bool = False
    config_fixture: str | None = None
    actions: tuple = ("buy", "reroll")
    refresh_frames: tuple = ()
    stable_window: tuple = ()
    covers: tuple = ()
    bench_occlusions: tuple = ()

    def labels(self):
        return json.loads((ROOT / "src/data/fixtures" / self.fixture / "input.json").read_text())


CASES = {
    "buy": Case("buy.mp4", "un33d-2946880569-buy-1080p.json", "set19-live-varus",
                actions=("buy",), bench_occlusions=("tooltip-open",)),
    "paid": Case("paid.mp4", "un33d-2946880569-1080p.json", "set19-live-roll", bench=True),
    "free": Case("free.mp4", "un33d-2946880569-game2-1080p.json", "set19-live-game2", "roll-config.json", True,
                 actions=("reroll",)),
    "scarra": Case("scarra.ts", "scarra-2946515910-1080p.json", "set19-independent-scarra",
                   config_fixture="set19-live-roll", actions=(), refresh_frames=(2, 29, 178),
                   stable_window=(1200, 1799),
                   covers=((284, 298), (1021, 1047), (1087, 1101), (1112, 1122), (1149, 1164), (1744, 1762))),
}


def load_cases(path):
    if path is None:
        return CASES
    extra = json.loads(path.read_text())
    if not isinstance(extra, dict):
        raise ValueError("case manifest must be a JSON object")
    if CASES.keys() & extra.keys():
        raise ValueError("manifest may add cases but cannot override built-in names")
    if any(not name.isascii() or not name.isalnum() for name in extra):
        raise ValueError("case names must use ASCII letters and digits")
    return {**CASES, **{name: Case(**config) for name, config in extra.items()}}


def verify_media(case, video, labels):
    if not video.is_file():
        raise BenchmarkError("missing_media", f"missing media: {video}")
    if labels.get("schema_version") != "tft.vod.input.v1" or labels.get("data_kind") != "vod":
        raise BenchmarkError("invalid_fixture", f"expected a VOD fixture: {case.fixture}")
    media_digest = digest(video)
    source = labels["source"]
    if media_digest != source["media_sha256"]:
        raise BenchmarkError("media_hash_mismatch", f"unexpected SHA-256 for {video}: {media_digest}")
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_frames",
               "-show_entries", "stream=time_base,width,height:frame=best_effort_timestamp", "-of", "json", str(video)]
    metadata = json.loads(subprocess.check_output(command))
    stream = metadata["streams"][0]
    pts = [frame["best_effort_timestamp"] for frame in metadata["frames"]]
    expected = (source["time_base"], source["first_pts"], source["frame_count"], source["width"], source["height"])
    actual = (list(map(int, stream["time_base"].split("/"))), pts[0], len(pts), stream["width"], stream["height"])
    if expected != actual or any(a >= b for a, b in zip(pts, pts[1:])):
        raise BenchmarkError("invalid_fixture", f"media clock or dimensions differ from fixture: {case.fixture}")
    anchors = [item["at"] for item in labels["snapshots"]]
    anchors.extend(item["timing"]["at"] for item in labels["events"])
    for at in anchors:
        if (type(at["frame"]) is not int or type(at["pts"]) is not int
                or not 0 <= at["frame"] < len(pts) or pts[at["frame"]] != at["pts"]):
            raise BenchmarkError("invalid_fixture", f"fixture anchor differs from media: {case.fixture} {at}")
    return pts


def git_metadata(checkout, expected_revision):
    def get(*args):
        result = subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None

    sha = get("rev-parse", "HEAD")
    if sha and expected_revision and not sha.startswith(expected_revision):
        raise ValueError(f"checkout SHA {sha} differs from --revision {expected_revision}")
    if sha is None and not expected_revision:
        raise ValueError("checkout has no Git metadata; provide --revision for an exported tree")
    return {"sha": sha or expected_revision, "branch": get("branch", "--show-current"),
            "dirty": bool(get("status", "--porcelain", "--untracked-files=no")) if sha else None}


def tool_metadata():
    output = {}
    for tool, flag in (("node", "--version"), ("ffmpeg", "-version"), ("ffprobe", "-version"),
                       ("tesseract", "--version"), ("python3", "--version"), ("rustc", "--version")):
        try:
            result = subprocess.run([tool, flag], capture_output=True, text=True, timeout=5)
            lines = (result.stdout or result.stderr).splitlines()
            output[tool] = lines[0] if result.returncode == 0 and lines else None
        except (OSError, subprocess.TimeoutExpired):
            output[tool] = None
    return output


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def case_inputs(case, checkout):
    paths = {
        "fixture": ROOT / "src/data/fixtures" / case.fixture / "input.json",
        "profile": checkout / "scripts/hud-campaign" / case.profile,
        "config": checkout / "src/data/fixtures" / (case.config_fixture or case.fixture) / case.config,
    }
    return {"case": asdict(case), "sha256": {name: digest(path) if path.is_file() else None
                                              for name, path in paths.items()}}


def run_one(args, name, case, pts, index):
    video = (args.media_dir / case.video).resolve()
    command = [
        "node", "scripts/replay-set19-hud.js", "--video", str(video),
        "--profile", f"scripts/hud-campaign/{case.profile}",
        "--config", f"src/data/fixtures/{case.config_fixture or case.fixture}/{case.config}",
        "--planning-clip", "--stride", str(args.stride), "--rust-shop-guard",
    ]
    if case.bench:
        command.append("--assume-bench-space")
    while (args.output_dir / f"{name}-{index}.jsonl").exists():
        index += 1
    stem = args.output_dir / f"{name}-{index}"
    started = time.monotonic()
    with stem.with_suffix(".jsonl").open("x") as trace, stem.with_suffix(".stderr").open("x") as err:
        with subprocess.Popen(command, cwd=args.checkout, stdout=subprocess.PIPE, stderr=err, text=True,
                              env={**os.environ, "OMP_THREAD_LIMIT": "1"}) as process:
            for line in process.stdout:
                observed_at = time.time_ns() / 1_000_000
                try:
                    row = json.loads(line)
                except ValueError:
                    trace.write(line)
                    continue
                trace.write(json.dumps({**row, "benchObservedAtMs": observed_at} if isinstance(row, dict) else row) + "\n")
            code = process.wait()
    status = {"exitCode": code, "wallSeconds": round(time.monotonic() - started, 3)}
    stem.with_suffix(".status.json").write_text(json.dumps(status) + "\n")
    if code:
        raise BenchmarkError("execution_error", f"replay exit {code}; see {stem.with_suffix('.stderr')}")
    result = summarize(stem.with_suffix(".jsonl"), case, pts=pts, stride=args.stride)
    print(stem, result["status"], flush=True)
    return result


def run(args):
    cases = load_cases(args.manifest)
    names = args.cases or list(cases)
    if any(name not in cases for name in names):
        raise ValueError(f"unknown case, choose from {', '.join(cases)}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "format": 1,
        "checkout": git_metadata(args.checkout, args.revision),
        "tools": tool_metadata(),
        "inputs": {"stride": args.stride, "speed": 1, "rustGuard": True, "maxAgeMs": 250,
                   "ompThreadLimit": 1, "cases": {name: case_inputs(cases[name], args.checkout) for name in names},
                   "schedule": names * args.repeat},
        "runs": [],
    }
    media_status = {}
    for ordinal, name in enumerate(report["inputs"]["schedule"], 1):
        case = cases[name]
        try:
            if name not in media_status:
                try:
                    media_status[name] = verify_media(case, (args.media_dir / case.video).resolve(), case.labels())
                except BenchmarkError as error:
                    media_status[name] = error
                except (KeyError, TypeError, IndexError, ValueError) as error:
                    media_status[name] = BenchmarkError("invalid_fixture", str(error))
            pts = media_status[name]
            if isinstance(pts, BenchmarkError):
                raise pts
            result = run_one(args, name, case, pts, ordinal)
        except BenchmarkError as error:
            result = {"status": error.status, "error": str(error)}
            print(name, error.status, str(error), flush=True)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError) as error:
            result = {"status": "execution_error", "error": str(error)}
            print(name, result["status"], str(error), flush=True)
        report["runs"].append({"case": name, "ordinal": ordinal, **result})
    report["status"] = report_status(report["runs"])
    save_report(args.output_dir / "report.json", report, render_report(report))
    return int(report["status"] != "passed")


def percentile(values, quantile):
    if values:
        return round(sorted(values)[math.ceil(len(values) * quantile) - 1], 3)
    return None


def summarize(path, case=None, *, pts=None, stride=None):
    case = case or CASES[path.stem.split("-", 1)[0]]
    labels = case.labels()
    rows = read_trace(path, labels["source"], pts)
    start = rows[0]
    numerator, denominator = start["timeBase"]
    counts = Counter(row["type"] for row in rows)
    suggestions = [row for row in rows if row["type"] == "suggestion"]
    changes = [row for row in rows if row["type"] == "shopChange"]

    def media_ms(pts):
        return (pts - start["firstPts"]) * numerator * 1000 / denominator

    status_file = path.with_suffix(".status.json")
    latency = [row["emittedAtMediaMs"] - media_ms(row["at"]["pts"]) for row in suggestions]
    wait = [row["emittedAtMs"] - row["ocrReceivedAtMs"] for row in suggestions if "ocrReceivedAtMs" in row]
    result = {
        "run": str(path),
        **(json.loads(status_file.read_text()) if status_file.exists() else {}),
        "ocrResults": counts["hud"] + counts["staleOcrDropped"],
        "held": counts["ocrHeld"],
        "dropped": counts["staleOcrDropped"],
        "dropReasons": Counter(row["reason"] for row in rows if row["type"] == "staleOcrDropped"),
        "readerSkipped": max((row.get("droppedFrames") or 0 for row in rows), default=0),
        "suggestions": len(suggestions),
        "imageToSuggestionP50Ms": percentile(latency, .5),
        "imageToSuggestionP95Ms": percentile(latency, .95),
        "imageToSuggestionSamples": len(latency),
        "freshnessWaitP95Ms": percentile(wait, .95),
        "freshnessWaitSamples": len(wait),
        "coverEvents": [[row["type"], row["frame"], row["pts"], row["shopVersion"]]
                        for row in rows if row["type"] in {"shopCovered", "shopVisible"}],
        "events": [],
    }
    if stride is not None:
        scheduled = math.ceil(labels["source"]["frame_count"] / stride)
        result["sampleCoverage"] = {"scheduled": scheduled, "received": result["ocrResults"], "published": counts["hud"]}
    if case.stable_window:
        first, last = case.stable_window
        result["stableWindow"] = {"firstFrame": first, "lastFrame": last,
                                  "shopChanges": sum(first <= row["frame"] <= last for row in changes)}
        if (first, last) == (1200, 1799):
            result["changesFrames1200To1799"] = result["stableWindow"]["shopChanges"]

    for event in labels["events"]:
        if (event["type"] not in case.actions and event["id"] not in case.bench_occlusions
                or event["status"] != "observed" or event["timing"]["kind"] != "first_visible"):
            continue
        at = event["timing"]["at"]
        threshold = media_ms(at["pts"])
        scored = {"id": event["id"], "type": event["type"], "at": at, "mediaTimeMs": round(threshold, 3)}
        old = [row for row in suggestions if row["at"]["pts"] < at["pts"]]
        before = [row for row in old if row["emittedAtMediaMs"] < threshold]
        scored["oldSuggestions"] = sum(row["emittedAtMediaMs"] >= threshold for row in old)
        if event["type"] in ACTION_BY_EVENT:
            scored.update(score_action(rows, event, media_ms))
        if before:
            row = before[-1]
            scored["lastPreEventSuggestion"] = {key: row[key] for key in
                ("at", "action", "goldCost", "emittedAtMediaMs", "shopVersion", "validUntilMediaMs")}
            for key in ("unitId", "slot"):
                if key in row:
                    scored["lastPreEventSuggestion"][key] = row[key]
        if event["type"] == "ui_change":
            scored["activeAtOcclusion"] = bool(before and active_before(rows, before[-1], threshold))
            abstain = next((row for row in rows if row["type"] == "abstain"
                            and row.get("at", {}).get("pts", -math.inf) >= at["pts"]
                            and row["reason"] == "bench_vacancy_unobserved"), None)
            if abstain:
                scored["abstain"] = {key: abstain[key] for key in ("at", "reason", "emittedAtMediaMs")}
            withdrawal = next((row for row in rows if row["type"] == "invalidate"
                               and threshold <= row["emittedAtMediaMs"] < threshold + 250
                               and ((row["reason"] == "bench_vacancy_lost" and before
                                     and row["suggestionFrame"] == before[-1]["at"]["frame"])
                                    or (abstain and row.get("at") == abstain["at"]))), None)
        elif event["type"] in {"buy", "reroll"}:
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
        else:
            withdrawal = next((row for row in rows if row["type"] == "invalidate"
                               and row.get("suggestionFrame") == scored.get("lastPreEventSuggestion", {}).get("at", {}).get("frame")
                               and threshold <= row["emittedAtMediaMs"] < threshold + 250
                               and row["reason"] in {"economy_changed", "state_changed", "hud_cannot_refresh_state"}), None)
        if withdrawal:
            scored["withdrawal"] = {key: withdrawal.get(key) for key in ("at", "reason", "emittedAtMediaMs", "suggestionFrame")}
            scored["withdrawal"]["delayMs"] = round(withdrawal["emittedAtMediaMs"] - threshold, 3)
        result["events"].append(scored)
    delays = [event["withdrawal"]["delayMs"] for event in result["events"] if "withdrawal" in event]
    result["withdrawalDelayP50Ms"] = percentile(delays, .5)
    result["withdrawalDelayP95Ms"] = percentile(delays, .95)
    result["withdrawalDelaySamples"] = len(delays)
    result.update(grade(case, result, changes))
    return result


def grade(case, result, changes):
    failures, unknown = [], []
    actions = [event for event in result["events"] if event["type"] in ACTION_BY_EVENT]
    if case.actions and not actions:
        unknown.append("no labeled actions")
    if set(case.bench_occlusions) - {event["id"] for event in result["events"]}:
        unknown.append("missing labeled bench occlusion")
    for event in result["events"]:
        name = event["id"]
        if event["oldSuggestions"]:
            failures.append(f"{name}: stale suggestions after labeled change")
        if event["type"] == "ui_change":
            if not event.get("abstain") or (event.get("activeAtOcclusion", True) and not event.get("withdrawal")):
                failures.append(f"{name}: expected abstention and withdrawal of any active suggestion on bench occlusion")
        elif event["score"] == "insufficient_data":
            unknown.append(f"{name}: incomplete action labels")
        elif not event["correctBeforeEvent"]:
            failures.append(f"{name}: no correct suggestion before transaction")
        elif event["type"] == "reroll" and event["activeMatch"] and not event.get("withdrawal"):
            failures.append(f"{name}: active roll suggestion was not withdrawn on shop change")
    frames = {row["frame"] for row in changes}
    matched = [frame for frame in case.refresh_frames if any(frame <= found <= frame + 2 for found in frames)]
    if len(matched) != len(case.refresh_frames):
        failures.append("missed labeled shop refresh")
    if result.get("stableWindow", {}).get("shopChanges"):
        failures.append("shop changes during labeled stable window")
    covers = {(kind, frame): version for kind, frame, _, version in result["coverEvents"]}
    matched_covers = sum(("shopCovered", before) in covers and ("shopVisible", after) in covers
                         and covers["shopCovered", before] == covers["shopVisible", after]
                         for before, after in case.covers)
    if matched_covers != len(case.covers):
        failures.append("missed labeled shop occlusion or unexpected version change")
    if not result["ocrResults"]:
        unknown.append("no OCR samples")
    coverage = result.get("sampleCoverage")
    if coverage and coverage["received"] + result["readerSkipped"] != coverage["scheduled"]:
        unknown.append("OCR trace does not account for all scheduled samples")
    return {
        "status": "insufficient_data" if unknown else "regression" if failures else "passed",
        "failures": failures, "unscored": unknown,
        "actionMatches": {"before": sum(bool(event.get("correctBeforeEvent")) for event in actions),
                          "active": sum(bool(event.get("activeMatch")) for event in actions),
                          "scored": sum(event["score"] == "scored" for event in actions),
                          "labeled": len(actions)},
        "detectorMatches": {"refresh": len(matched), "labeledRefresh": len(case.refresh_frames),
                            "coverPairs": matched_covers, "labeledCoverPairs": len(case.covers),
                            "coverEventsOutsideLabels": len(covers.keys() - {
                                key for before, after in case.covers
                                for key in (("shopCovered", before), ("shopVisible", after))})},
    }


def report_status(runs):
    statuses = {run["status"] for run in runs}
    if statuses - {"passed", "regression"} or not statuses:
        return "incomplete"
    return "regression" if "regression" in statuses else "passed"


def save_report(path, data, markdown):
    index = 1
    target = path
    while target.exists() or target.with_suffix(".md").exists():
        index += 1
        target = path.with_stem(f"{path.stem}-{index}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    target.with_suffix(".md").write_text(markdown)
    print(target, target.with_suffix(".md"), flush=True)


def cell(value):
    return "—" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


def render_report(report):
    checkout = report["checkout"]
    lines = ["# Báo cáo replay Set 19", "", f"Commit `{checkout['sha']}`. Kết quả **{report['status']}**.",
             "", "| Ca | Kết quả | Gợi ý đúng trước / còn hiệu lực / có nhãn | OCR nhận / dự kiến | p50 / p95 ms |",
             "| --- | --- | --- | --- | --- |"]
    notes = []
    for run in report["runs"]:
        match = run.get("actionMatches")
        coverage = run.get("sampleCoverage")
        action = f"{match['before']} / {match['active']} / {match['scored']}" if match and match["labeled"] else "—"
        ocr = f"{coverage['received']} / {coverage['scheduled']}" if coverage else "—"
        latency = f"{cell(run.get('imageToSuggestionP50Ms'))} / {cell(run.get('imageToSuggestionP95Ms'))}"
        lines.append(f"| {run['case']} #{run['ordinal']} | {run['status']} | {action} | {ocr} | {latency} |")
        reasons = [*run.get("failures", []), *run.get("unscored", []), *([run["error"]] if "error" in run else [])]
        notes.extend(f"- {run['case']} #{run['ordinal']} — {reason}" for reason in reasons)
    lines.extend(["", "p50/p95 tính trên các gợi ý đã phát của từng lượt.", "", *notes])
    return "\n".join(lines) + "\n"


def compare_reports(before, after):
    if before["inputs"] != after["inputs"]:
        raise ValueError("benchmark inputs differ; use the same cases, files, settings and schedule")
    pairs = zip(before["runs"], after["runs"], strict=True)
    comparisons = []
    for old, new in pairs:
        if old["case"] != new["case"]:
            raise ValueError("benchmark run order differs")
        a, b = (run.get("imageToSuggestionP95Ms") for run in (old, new))
        keys = ("actionMatches", "detectorMatches", "sampleCoverage", "ocrResults", "held", "dropped", "readerSkipped",
                "imageToSuggestionP50Ms", "imageToSuggestionSamples", "withdrawalDelayP95Ms", "withdrawalDelaySamples")
        metrics = [{**{key: run.get(key) for key in keys},
                    "oldSuggestionsByEvent": {event["id"]: event["oldSuggestions"] for event in run.get("events", [])}}
                   for run in (old, new)]
        comparisons.append({"case": new["case"], "before": old["status"], "after": new["status"],
                            "p95BeforeMs": a, "p95AfterMs": b,
                            "p95DeltaMs": round(b - a, 3) if a is not None and b is not None else None,
                            "beforeMetrics": metrics[0], "afterMetrics": metrics[1]})
    status = report_status(after["runs"])
    if status == "passed" and report_status(before["runs"]) == "incomplete":
        status = "incomplete"
    return {"status": status, "before": before.get("checkout"), "after": after.get("checkout"), "runs": comparisons}


def render_comparison(comparison):
    lines = ["# So sánh replay Set 19", "", f"Kết quả **{comparison['status']}**.", "",
             "| Ca | Trước | Sau | p95 trước (ms) | p95 sau (ms) | Chênh lệch (ms) |",
             "| --- | --- | --- | --- | --- | --- |"]
    for row in comparison["runs"]:
        lines.append("| " + " | ".join(cell(row[key]) for key in
                                       ("case", "before", "after", "p95BeforeMs", "p95AfterMs", "p95DeltaMs")) + " |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("run")
    replay.add_argument("--checkout", type=Path, default=ROOT)
    replay.add_argument("--media-dir", type=Path, required=True)
    replay.add_argument("--output-dir", type=Path, required=True)
    replay.add_argument("--manifest", type=Path)
    replay.add_argument("--revision", help="Git SHA for a checkout exported without .git")
    replay.add_argument("--repeat", type=int, default=1)
    replay.add_argument("--stride", type=int, default=6)
    replay.add_argument("cases", nargs="*", help="omit to run all cases")
    score = commands.add_parser("summarize")
    score.add_argument("logs", nargs="+", type=Path)
    score.add_argument("--manifest", type=Path)
    compare = commands.add_parser("compare")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    compare.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "run":
            if min(args.repeat, args.stride) < 1:
                parser.error("repeat and stride must be positive")
            return run(args)
        if args.command == "compare":
            comparison = compare_reports(json.loads(args.before.read_text()), json.loads(args.after.read_text()))
            save_report(args.output, comparison, render_comparison(comparison))
            return int(comparison["status"] != "passed")
        cases = load_cases(args.manifest)
        for path in args.logs:
            print(json.dumps(summarize(path, cases[path.stem.split("-", 1)[0]]), ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
