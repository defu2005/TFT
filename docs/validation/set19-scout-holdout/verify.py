#!/usr/bin/env python3
"""Recover a frozen Twitch clip and verify and extract the scored source frames."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urljoin


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def check_sha256(path, expected):
    actual = sha256(path)
    if actual != expected:
        raise ValueError(f"{path}: SHA-256 expected {expected}, got {actual}")


def recover(source, destination):
    if destination.exists():
        check_sha256(destination, source["media_sha256"])
        return

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        clip = Path(temp) / "clip.ts"
        segment_path = Path(temp) / "segment.ts"
        with clip.open("wb") as output:
            for segment in source["segments"]:
                subprocess.run(
                    ["curl", "--fail", "--silent", "--show-error", "--location",
                     "--retry", "2", "--max-time", "45",
                     "--output", str(segment_path),
                     urljoin(source["playlist_url"], segment)],
                    check=True,
                )
                with segment_path.open("rb") as segment_file:
                    shutil.copyfileobj(segment_file, output)
        check_sha256(clip, source["media_sha256"])
        destination.hardlink_to(clip)


def probe_media(source, clip):
    check_sha256(clip, source["media_sha256"])
    command = [
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_frames",
        "-show_entries", "stream=index,width,height,time_base,r_frame_rate:frame=best_effort_timestamp",
        "-of", "json", str(clip),
    ]
    result = json.loads(subprocess.check_output(command))
    stream, = result["streams"]
    values = (stream["index"], stream["width"], stream["height"], stream["time_base"])
    expected = (source["stream_index"], source["width"], source["height"], source["time_base"])
    if values != expected:
        raise ValueError(f"Video stream does not match the manifest: {values} != {expected}")
    if "frame_rate" in source and stream["r_frame_rate"] != source["frame_rate"]:
        raise ValueError("Source frame rate differs from the manifest")
    pts = [int(entry["best_effort_timestamp"]) for entry in result["frames"]]
    if len(pts) != source["frame_count"] or any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("Unexpected frame count or non-monotonic source PTS")
    if not pts or pts[0] != source["first_pts"]:
        raise ValueError("First source PTS differs from the manifest")
    return pts


def check_labels(manifest, pts):
    frames = sorted(manifest["frames"], key=lambda item: item["frame"])
    by_number = {item["frame"]: item for item in frames}
    if not frames or len(by_number) != len(frames):
        raise ValueError("Evidence frames must be nonempty and unique")
    for item in frames:
        number = item["frame"]
        if not 0 <= number < len(pts) or pts[number] != item["pts"]:
            raise ValueError(f"Frame {number}: source PTS differs from manifest PTS {item['pts']}")
    for case in manifest["cases"]:
        for start, end in case["scout_intervals"]:
            if not 0 <= start < end < len(pts) or start not in by_number or end not in by_number:
                raise ValueError(f"{case['id']}: scout interval needs evidence at both boundaries")
        for number in case["evidence_frames"]:
            if number not in by_number:
                raise ValueError(f"{case['id']}: missing evidence frame {number}")
        for number in case["self_frames"]:
            if number not in by_number or by_number[number]["view"] != "self":
                raise ValueError(f"{case['id']}: missing self-view evidence at frame {number}")
    return frames


def extract(clip, frames, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        temp = Path(temp)
        select = "+".join(fr"eq(n\,{item['frame']})" for item in frames)
        command = [
            "ffmpeg", "-hide_banner", "-v", "info", "-nostats", "-copyts", "-threads", "2",
            "-i", str(clip), "-map", "0:v:0", "-vf", f"select={select},showinfo",
            "-fps_mode", "passthrough", "-frames:v", str(len(frames)),
            "-threads", "2", "-start_number", "0", str(temp / "source-%03d.png"),
        ]
        result = subprocess.run(command, text=True, stderr=subprocess.PIPE)
        if result.returncode:
            raise ValueError(f"FFmpeg failed: {result.stderr.strip().splitlines()[-1:]}")
        decoded = [int(pts) for pts in re.findall(
            r"showinfo[^\n]*?\bn:\s*\d+\s+pts:\s*(-?\d+)", result.stderr
        )]
        if decoded != [item["pts"] for item in frames]:
            raise ValueError("FFmpeg decoded PTS differs from the evidence manifest")

        sources = [temp / f"source-{index:03d}.png" for index in range(len(frames))]
        for path, item in zip(sources, frames, strict=True):
            check_sha256(path, item["png_sha256"])
        output.mkdir(exist_ok=True)
        for path, item in zip(sources, frames, strict=True):
            output_path = output / f"frame-{item['frame']:06d}.png"
            if output_path.exists():
                check_sha256(output_path, item["png_sha256"])
            else:
                shutil.move(path, output_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("holdout.json"))
    commands = parser.add_subparsers(dest="command", required=True)
    restore = commands.add_parser("recover", help="Download and check the original MPEG-TS bytes")
    restore.add_argument("clip", type=Path)
    verify = commands.add_parser("verify", help="Check source SHA-256, frame PTS, and frame PNGs")
    verify.add_argument("clip", type=Path)
    verify.add_argument("evidence", type=Path)
    args = parser.parse_args()

    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        source = manifest["source"]
        if args.command == "recover":
            recover(source, args.clip)
            print(f"Verified source SHA-256 {source['media_sha256']} at {args.clip}")
        else:
            frames = check_labels(manifest, probe_media(source, args.clip))
            extract(args.clip, frames, args.evidence)
            print(f"Verified source SHA-256, {len(frames)} frame PTS and PNG hashes, "
                  f"and {len(manifest['cases'])} case references.")
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
