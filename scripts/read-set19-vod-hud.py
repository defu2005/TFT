#!/usr/bin/env python3
"""Stream Set 19 OCR records at 1×, with the original decoded-frame timestamps."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re
import subprocess
import time

from PIL import Image

from hud_set19 import Set19HudReader
from set19_replay_clock import playback_start, wait_until, wall_ms


def probe_video(filename):
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_streams",
               "-show_entries", "stream=width,height,time_base:frame=best_effort_timestamp", "-of", "json", filename]
    metadata = json.loads(subprocess.check_output(command))
    stream = metadata["streams"][0]
    pts = [int(frame["best_effort_timestamp"]) for frame in metadata["frames"]]
    if not pts or any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("source requires strictly increasing original frame timestamps")
    return (stream["width"], stream["height"]), tuple(map(int, stream["time_base"].split("/"))), pts


def read_verified_frame(decoder, nbytes, expected_pts):
    raw = decoder.stdout.read(nbytes)
    if len(raw) != nbytes:
        raise ValueError(f"decoder ended before expected source PTS {expected_pts}")
    for line in decoder.stderr:
        match = re.search(rb"showinfo.*\bn:\s*\d+\s+pts:\s*(-?\d+)", line)
        if match:
            actual_pts = int(match[1])
            if actual_pts != expected_pts:
                raise ValueError(f"decoded PTS {actual_pts} does not match probe PTS {expected_pts}")
            return raw
    raise ValueError("decoder did not report the frame PTS")


def video_records(reader, filename, stride, sync=False):
    size, (numerator, denominator), pts = probe_video(filename)
    (left, top, right, bottom), boxes = reader.video_crops(size)
    hud_size = right - left, bottom - top
    frames = list(range(0, len(pts), stride))
    media_ms = [(pts[index] - pts[0]) * numerator * 1000 / denominator for index in frames]
    filters = (f"select=not(mod(n\\,{stride})),showinfo,format=rgb24,"
               f"crop={hud_size[0]}:{hud_size[1]}:{left}:{top}:exact=1")
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
               "-xerror", "-copyts", "-threads", "2", "-noautorotate", "-i", filename,
               "-map", "0:v:0", "-vf", filters, "-fps_mode", "passthrough", "-threads", "2",
               "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as decoder, \
            ThreadPoolExecutor(max_workers=1) as prefetch:
        nbytes = hud_size[0] * hud_size[1] * 3

        def fetch(index):
            return prefetch.submit(read_verified_frame, decoder, nbytes, pts[frames[index]])

        dropped = 0
        startup = time.monotonic()
        pending = fetch(0)
        try:
            reader.prepare_for_video()
            pending.result()
            startup_ms = (time.monotonic() - startup) * 1000
            wall_started_ms = playback_start(sync, pts[0], (numerator, denominator))
            for i, (index, offset) in enumerate(zip(frames, media_ms)):
                scheduled = wall_started_ms + offset
                wait_until(scheduled)
                raw = pending.result()
                has_next = i + 1 < len(frames)
                if has_next:
                    pending = fetch(i + 1)
                    if wall_ms() >= wall_started_ms + media_ms[i + 1]:
                        dropped += 1
                        continue
                recognize_started = time.monotonic()
                hud = reader.read_crops(Image.frombytes("RGB", hud_size, raw), boxes)
                yield {
                    **hud, "set": 19, "patch": reader.patch, "frame": index, "pts": pts[index],
                    "timeBase": [numerator, denominator], "mediaTimeMs": offset,
                    "scheduledAtMs": scheduled,
                    "recognitionLatencyMs": (time.monotonic() - recognize_started) * 1000,
                    "startupMs": startup_ms, "droppedFrames": dropped,
                }
            if decoder.stdout.read(1) or decoder.wait():
                raise ValueError("decoder output does not match the sampled frame list")
        finally:
            if decoder.poll() is None:
                decoder.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--stride", type=int, default=15, help="read every Nth original frame")
    parser.add_argument("--sync-playback", action="store_true")
    args = parser.parse_args()
    if args.stride < 1:
        parser.error("--stride must be positive")
    reader = Set19HudReader(args.profile)
    try:
        for record in video_records(reader, args.video, args.stride, args.sync_playback):
            print(json.dumps(record, allow_nan=False), flush=True)
    finally:
        reader.close()


if __name__ == "__main__":
    main()
