#!/usr/bin/env python3
"""Recover the public HLS segments and score the frozen Set 19 holdout labels."""

import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[2]
PATCH_FIXTURES = ROOT / "src/data/fixtures"


def digest(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def load(fixture):
    return tuple(json.loads((fixture / name).read_text()) for name in ("input.json", "validation.json"))


def verify_media(record, media):
    if digest(media) != record["source"]["media_sha256"]:
        raise ValueError("Media SHA-256 differs from the frozen fixture")
    command = [
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_streams",
        "-show_entries", "frame=best_effort_timestamp:stream=index,width,height,time_base,avg_frame_rate",
        "-of", "json", str(media),
    ]
    probe = json.loads(subprocess.check_output(command))
    pts = [int(frame["best_effort_timestamp"]) for frame in probe["frames"]]
    source = record["source"]
    stream = probe["streams"][0]
    assert (stream["index"], stream["width"], stream["height"]) == (
        source["stream_index"], source["width"], source["height"],
    )
    assert list(map(int, stream["time_base"].split("/"))) == source["time_base"]
    assert len(pts) == source["frame_count"] and pts[0] == source["first_pts"]
    assert all(a < b for a, b in zip(pts, pts[1:]))
    return pts, stream["avg_frame_rate"]


def download(url):
    process = subprocess.run(["curl", "-fsSL", "--max-time", "45", "--retry", "1", url],
                             stdout=subprocess.PIPE, check=False)
    if process.returncode:
        raise RuntimeError("Twitch playlist or segment request failed")
    return process.stdout


def recover(record, plan, directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / plan["media_file"]
    if not path.exists():
        command = ["yt-dlp", "--no-cache-dir", "--skip-download", "--dump-single-json", record["source"]["vod_url"]]
        info = json.loads(subprocess.check_output(command))
        playlist_url = next(item["url"] for item in info["formats"] if item["format_id"] == "1080p60")
        start, stop = [Decimal(ns) / 1_000_000_000 for ns in plan["vod_interval_ns"]]
        cursor = Decimal(0)
        initialization = None
        selected = []
        for line in download(playlist_url).decode().splitlines():
            if line.startswith("#EXT-X-MAP:"):
                initialization = re.search(r'URI="([^"]+)"', line)[1]
            elif line.startswith("#EXTINF:"):
                duration = Decimal(line.split(":", 1)[1].split(",", 1)[0])
            elif line and not line.startswith("#"):
                end = cursor + duration
                if start <= cursor < stop:
                    selected.append((cursor, end, line))
                cursor = end
        if not selected or selected[0][0] != start or selected[-1][1] != stop:
            raise ValueError("The playlist no longer has the original segment boundaries")
        data = ([initialization] if initialization else []) + [entry[2] for entry in selected]
        with NamedTemporaryFile(dir=directory, suffix=".partial", delete=False) as output:
            temporary = Path(output.name)
            try:
                for segment in data:
                    output.write(download(urljoin(playlist_url, segment)))
                output.flush()
                verify_media(record, temporary)
                path.hardlink_to(temporary)
            finally:
                temporary.unlink(missing_ok=True)
    verify_media(record, path)
    print(f"{path} {record['source']['media_sha256']}")


def evidence(record, plan, directory):
    path = directory / plan["media_file"]
    pts, fps = verify_media(record, path)
    assert fps == plan["source_fps"]
    nodes = sorted((row for row in record["evidence"] if row["kind"] == "frame"),
                   key=lambda row: row["at"]["frame"])
    folder = directory / path.stem / "evidence"
    folder.mkdir(parents=True, exist_ok=True)
    indices = [row["at"]["frame"] for row in nodes]
    select = "+".join(fr"eq(n\,{index})" for index in indices)
    command = [
        "ffmpeg", "-hide_banner", "-v", "info", "-nostats", "-copyts", "-threads", "2", "-i", str(path),
        "-map", "0:v:0", "-vf", f"select={select},showinfo", "-fps_mode", "passthrough",
        "-frames:v", str(len(nodes)), "-threads", "2", "-start_number", "0", "-y", str(folder / "extract-%04d.png"),
    ]
    log = subprocess.run(command, stderr=subprocess.PIPE, text=True, check=True).stderr
    decoded = [int(token) for token in re.findall(r"showinfo[^\n]*?\bn:\s*\d+\s+pts:\s*(-?\d+)", log)]
    assert decoded == [pts[index] for index in indices] == [row["at"]["pts"] for row in nodes]
    for i, row in enumerate(nodes):
        temporary = folder / f"extract-{i:04d}.png"
        expected = row["sha256"]
        if digest(temporary) != expected:
            raise ValueError(f"Decoded image hash differs for {row['id']}; check FFmpeg build")
        temporary.replace(folder / Path(row["asset"]).name)
    print(f"Verified {len(nodes)} frame PNGs in {folder}")


def score(record, plan, log):
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert rows and all(row["frame"] % 6 == 0 for row in rows)
    by_frame = {row["frame"]: row for row in rows}
    assert len(by_frame) == len(rows)
    holdout = set(plan["holdout_frames"])
    calibration = set(plan["calibration_frames"])
    assert holdout.isdisjoint(calibration)
    assert holdout <= {snapshot["at"]["frame"] for snapshot in record["snapshots"]}
    evidence_frames = {item["id"]: item["at"]["frame"] for item in record["evidence"] if item["kind"] == "frame"}
    calibration_events = set(plan.get("calibration_events", ()))
    assert calibration_events <= {event["id"] for event in record["events"]}
    for event in record["events"]:
        frames = {evidence_frames[item] for item in event["evidence_ids"] if item in evidence_frames}
        if event["id"] in calibration_events:
            assert frames <= calibration
        else:
            assert frames.isdisjoint(calibration)
    totals, bench, failures = {}, Counter(), []
    concealed_gold = Counter()
    for snapshot, bench_label in zip(record["snapshots"], plan["bench_labels"], strict=True):
        n = snapshot["at"]["frame"]
        assert n == bench_label["frame"]
        if n not in holdout:
            continue
        row = by_frame.get(n, {})
        if row:
            assert row["pts"] == snapshot["at"]["pts"] and row["timeBase"] == record["source"]["time_base"]
        issues = {}

        def compare(field, expected, actual):
            if expected is None:
                return
            stat = totals.setdefault(field, Counter(known=0, returned=0, correct=0))
            stat["known"] += 1
            stat["returned"] += actual is not None
            stat["correct"] += actual == expected
            if actual != expected:
                issues[field] = [expected, actual]

        self = snapshot["self"]
        for key in ("gold", "hp", "level", "reroll_price"):
            compare(key, self[key]["value"], row.get("rerollPrice" if key == "reroll_price" else key))
        if self["gold"]["status"] == "obscured":
            concealed_gold["labelled"] += 1
            if row.get("gold") is not None:
                concealed_gold["emitted"] += 1
                issues["goldObscured"] = [None, row["gold"]]
        for key in ("stage", "round"):
            compare(key, snapshot[key]["value"], row.get(key))
        for key in ("current", "needed"):
            compare(f"xp_{key}", self["xp"]["value"][key], (row.get("xp") or {}).get(key))
        compare("xp_pair", self["xp"]["value"], row.get("xp"))
        compare("timer_s", snapshot["timer_s"]["value"], row.get("timer"))

        a_slots = row.get("shopSlots") or [None] * 5
        all_known = all_exact = all_returned = True
        for index, (reference, actual) in enumerate(zip(self["shop"], a_slots, strict=True), 1):
            expected = reference["value"]
            if expected is None:
                all_known = False
                continue
            actual = actual or {}
            kind = "champion" if actual.get("id") else actual.get("kind")
            all_returned &= kind is not None
            compare("slot_kind", expected["kind"], kind)
            if kind != expected["kind"]:
                issues[f"slot{index}.kind"] = [expected["kind"], kind]
            if expected["kind"] == "empty":
                compare("truly_empty", "empty", kind)
                all_exact &= kind == "empty"
                continue
            compare("champion_as_empty", False, kind == "empty")
            for metric, value, found in (
                ("id", expected["identity"]["value"]["id"], actual.get("id")),
                ("tier", expected["cost_tier"]["value"], actual.get("cost")),
                ("price", expected["price"]["value"], actual.get("price")),
            ):
                compare("shop_" + metric, value, found)
                if value is not None and value != found:
                    issues[f"slot{index}.{metric}"] = [value, found]
                all_known &= value is not None
                all_exact &= value == found
                all_returned &= found is not None
        if all_known:
            compare("five_slots_exact", True, all_exact if all_returned else None)

        status = bench_label["target_status"]
        bench[f"{status}_reference"] += 1
        if row.get("benchFreeSlot") == plan["bench_target_slot"]:
            bench[f"{status}_returned_empty"] += 1
        if issues:
            failures.append({"at": snapshot["at"], "sample_present": bool(row), "fields": issues})

    latency = sorted(row["recognitionLatencyMs"] for row in rows)
    expected = (record["source"]["frame_count"] + 5) // 6
    reported_skips = max(row["droppedFrames"] for row in rows)
    assert expected - len(rows) == reported_skips
    return {
        "planned": expected, "received": len(rows), "skipped": reported_skips,
        "holdout_frames_received": sum(n in by_frame for n in plan["holdout_frames"]),
        "recognition_p95_ms": round(latency[math.ceil(0.95 * len(latency)) - 1], 2),
        "metrics": totals, "concealed_gold": concealed_gold, "bench_target": bench,
        "events": Counter(event["type"] for event in record["events"]),
        "holdout_events": Counter(event["type"] for event in record["events"]
                                  if event["id"] not in calibration_events),
        "failures": failures,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("setsuko-xp", "k3soju-shop"))
    command = parser.add_subparsers(dest="command", required=True)
    for mode in ("recover", "evidence", "patch-recover", "patch-evidence"):
        command.add_parser(mode).add_argument("directory", type=Path)
    command.add_parser("score").add_argument("log", type=Path)
    args = parser.parse_args()
    fixture = PATCH_FIXTURES / f"set19-holdout-{args.case}"
    if args.command.startswith("patch-"):
        record = json.loads((fixture / "patch-build.json").read_text())
        plan = record["verification"]
    else:
        record, plan = load(fixture)
    if args.command in ("recover", "patch-recover"):
        recover(record, plan, args.directory)
    elif args.command in ("evidence", "patch-evidence"):
        evidence(record, plan, args.directory)
    else:
        print(json.dumps(score(record, plan, args.log), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
