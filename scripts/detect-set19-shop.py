#!/usr/bin/env python3
"""Feed every decoded source frame's five shop crops to one Rust process."""

import argparse
import json
import re
import subprocess

from PIL import Image

from hud_ocr import load_profile
from set19_board import BoardReader
from set19_frame_detector import FrameDetector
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--sync-playback", action="store_true")
    parser.add_argument("--track-economy", action="store_true", help="track visual gold, level and XP changes")
    parser.add_argument("--track-bench", action="store_true", help="track the configured bench vacancy")
    parser.add_argument("--track-context", action="store_true", help="track replay phase and player view on each frame")
    parser.add_argument("--scout-profile", type=argparse.FileType("r"), help="read calibrated board observations")
    args = parser.parse_args()
    profile = load_profile(args.profile)
    size, time_base, pts = probe_video(args.video)
    numerator, denominator = time_base
    if (args.track_economy or args.track_bench or args.track_context) and not args.sync_playback:
        parser.error("HUD tracking requires synchronized playback")
    if args.track_economy and "xp" not in profile:
        parser.error("--track-economy requires an XP crop in the profile")
    if args.scout_profile and not args.track_context:
        parser.error("--scout-profile requires --track-context")
    board = None
    if args.scout_profile:
        with args.scout_profile as source:
            board = BoardReader(json.load(source), size)
    detector = FrameDetector(profile, size, track_economy=args.track_economy,
                             track_bench=args.track_bench, track_context=args.track_context)
    left, top, right, bottom = detector.bounds
    if board and board.boxes:
        xs, ys, ends_x, ends_y = zip(detector.bounds, *board.boxes)
        left, top, right, bottom = min(xs), min(ys), max(ends_x), max(ends_y)
    width, height = right - left, bottom - top
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
               "-xerror", "-copyts", "-threads", "2", "-noautorotate", "-i", args.video,
               "-map", "0:v:0", "-vf", f"showinfo,crop={width}:{height}:{left}:{top}:exact=1,format=rgb24",
               "-fps_mode", "passthrough", "-threads", "2", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    decoder = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    nbytes = width * height * 3
    time_base_ms = numerator * 1000 / denominator
    pattern = re.compile(rb"showinfo.*\bn:\s*(\d+)\s+pts:\s*(-?\d+)")
    try:
        with detector:
            for frame, source_pts in enumerate(pts):
                raw = decoder.stdout.read(nbytes)
                if len(raw) != nbytes:
                    raise RuntimeError(f"decoder ended before source PTS {source_pts}")
                actual_pts = None
                for line in decoder.stderr:
                    match = pattern.search(line)
                    if match:
                        actual_pts = int(match.group(2))
                        break
                if actual_pts != source_pts:
                    raise RuntimeError(f"decoded PTS {actual_pts} does not match probe PTS {source_pts}")
                media_ms = (source_pts - pts[0]) * time_base_ms
                image = Image.frombytes("RGB", (width, height), raw)
                def crop(box):
                    x1, y1, x2, y2 = box
                    return image.crop((x1 - left, y1 - top, x2 - left, y2 - top))

                if frame > 0:
                    wait_until(start_ms + media_ms)
                result = detector.observe(crop, source_pts)
                if board:
                    result["boardObservation"] = board.observe(crop, result["context"], source_pts)
                if frame == 0:
                    # Rust has consumed the baseline and both decoders can now be ready.
                    start_ms = playback_start(args.sync_playback, pts[0], time_base)
                if args.sync_playback or result["type"] != "sample":
                    if frame == 0:
                        wait_until(start_ms)
                    if args.sync_playback:
                        # The next PTS is only a deadline for this observation. Its pixels
                        # will be processed and reported when that frame becomes due.
                        next_media_ms = ((pts[frame + 1] - pts[0]) * time_base_ms
                                         if frame + 1 < len(pts) else None)
                        if result["type"] == "sample":
                            result["type"] = "shopProgress"
                        result.update(pts=source_pts, nextMediaTimeMs=next_media_ms,
                                      pendingChange=result.get("pendingChange", False))
                    print(json.dumps({**result, "frame": frame, "timeBase": list(time_base), "mediaTimeMs": media_ms,
                                      "detectedAtMs": wall_ms()}), flush=True)
            if decoder.stdout.read(1) or decoder.wait():
                raise RuntimeError("decoder output did not match probed frame list")
    finally:
        if decoder.poll() is None:
            decoder.kill()
        decoder.wait()


if __name__ == "__main__":
    main()
