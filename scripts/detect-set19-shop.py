#!/usr/bin/env python3
"""Feed every decoded source frame's five shop crops to one Rust process."""

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

from PIL import Image


def probe_video(filename):
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_streams",
               "-show_entries", "stream=width,height,time_base:frame=best_effort_timestamp", "-of", "json", filename]
    metadata = json.loads(subprocess.check_output(command))
    stream = metadata["streams"][0]
    pts = [int(frame["best_effort_timestamp"]) for frame in metadata["frames"]]
    if not pts or any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("source requires strictly increasing original frame timestamps")
    return (stream["width"], stream["height"]), tuple(map(int, stream["time_base"].split("/"))), pts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True)
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    with open(args.profile, encoding="utf8") as source:
        profile = json.load(source)
    size, time_base, pts = probe_video(args.video)
    numerator, denominator = time_base
    lefts = [round(box[0] * size[0]) for box in profile["shop"]]
    tops = [round(box[1] * size[1]) for box in profile["shop"]]
    rights = [round(box[2] * size[0]) for box in profile["shop"]]
    bottoms = [round(box[3] * size[1]) for box in profile["shop"]]
    left, top, right, bottom = min(lefts), min(tops), max(rights), max(bottoms)
    width, height = right - left, bottom - top
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
               "-xerror", "-copyts", "-threads", "2", "-noautorotate", "-i", args.video,
               "-map", "0:v:0", "-vf", f"showinfo,crop={width}:{height}:{left}:{top}:exact=1,format=rgb24",
               "-fps_mode", "passthrough", "-threads", "2", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    root = Path(__file__).resolve().parent.parent
    binary = root / "rust/shop-change/target/release/shop-change"
    if not binary.is_file():
        raise RuntimeError("build the persistent detector first: cargo build --release --manifest-path rust/shop-change/Cargo.toml")
    rust = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=root)
    decoder = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    nbytes = width * height * 3
    time_base_ms = numerator * 1000 / denominator
    wall_start = time.monotonic()
    pattern = re.compile(rb"showinfo.*\bn:\s*(\d+)\s+pts:\s*(-?\d+)")
    try:
        for frame, source_pts in enumerate(pts):
            raw = decoder.stdout.read(nbytes)
            if len(raw) != nbytes:
                raise RuntimeError(f"decoder ended before source PTS {source_pts}")
            actual_pts = None
            while actual_pts is None:
                line = decoder.stderr.readline()
                match = pattern.search(line)
                if match:
                    actual_pts = int(match.group(2))
            if actual_pts != source_pts:
                raise RuntimeError(f"decoded PTS {actual_pts} does not match probe PTS {source_pts}")
            media_ms = (source_pts - pts[0]) * time_base_ms
            time.sleep(max(0, wall_start + media_ms / 1000 - time.monotonic()))
            image = Image.frombytes("RGB", (width, height), raw)
            pixels = bytearray()
            for x1, y1, x2, y2 in zip(lefts, tops, rights, bottoms):
                crop = image.crop((x1 - left, y1 - top, x2 - left, y2 - top))
                pixels.extend(crop.resize((16, 16), Image.Resampling.BOX).convert("L").tobytes())
            rust.stdin.write(source_pts.to_bytes(8, "little", signed=True) + pixels)
            rust.stdin.flush()
            result = json.loads(rust.stdout.readline())
            if result["type"] == "shopChange":
                print(json.dumps({**result, "frame": frame, "timeBase": list(time_base), "mediaTimeMs": media_ms,
                                  "detectedAtMs": time.time_ns() / 1_000_000}), flush=True)
        if decoder.stdout.read(1) or decoder.wait():
            raise RuntimeError("decoder output did not match probed frame list")
    finally:
        if rust.stdin and not rust.stdin.closed:
            rust.stdin.close()
        decoder.kill() if decoder.poll() is None else None
        if rust.poll() is None:
            try:
                rust.wait(timeout=5)
            except subprocess.TimeoutExpired:
                rust.kill()
                rust.wait()
    if rust.returncode != 0:
        raise RuntimeError(f"Rust shop detector exited with status {rust.returncode}")


if __name__ == "__main__":
    main()
