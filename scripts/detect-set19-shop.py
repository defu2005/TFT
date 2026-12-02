#!/usr/bin/env python3
"""Feed every decoded source frame's five shop crops to one Rust process."""

import argparse
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageChops

from hud_ocr import load_profile, pixel_box
from hud_set19 import decode_signature, matches_signature
from set19_replay_clock import playback_start, wait_until, wall_ms
from set19_replay_context import ReplayContext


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
    args = parser.parse_args()
    profile = load_profile(args.profile)
    size, time_base, pts = probe_video(args.video)
    numerator, denominator = time_base
    boxes = []
    for box in profile["shop"]:
        x1, y1, x2, y2 = pixel_box(box, size)
        # Keep the label in view when its card lifts above the OCR crop.
        margin = (y2 - y1) // 2
        boxes.append((x1, max(0, y1 - 3 * (y2 - y1)), x2, min(size[1], y2 + margin)))
    if (args.track_economy or args.track_bench or args.track_context) and not args.sync_playback:
        parser.error("HUD tracking requires synchronized playback")
    view_x, view_y, view_right, view_bottom = pixel_box(profile["viewport"], size)
    viewport_size = view_right - view_x, view_bottom - view_y

    def hud_box(box):
        x1, y1, x2, y2 = pixel_box(box, viewport_size)
        return x1 + view_x, y1 + view_y, x2 + view_x, y2 + view_y

    economy_boxes = []
    if args.track_economy:
        if "xp" not in profile:
            parser.error("--track-economy requires an XP crop in the profile")
        economy_boxes = [hud_box(profile[field]) for field in ("gold", "level", "xp")]
    bench_box = None
    bench = profile.get("bench_empty") if args.track_bench else None
    if bench is not None:
        bench_box = hud_box(bench["box"])
        bench_signature = decode_signature(bench["signature"])
    crops = boxes + economy_boxes + ([bench_box] if bench_box is not None else [])
    context = ReplayContext(profile.get("replay_context"), size) if args.track_context else None
    if context is not None:
        crops.extend(context.boxes)
    left = min(box[0] for box in crops)
    top = min(box[1] for box in crops)
    right = max(box[2] for box in crops)
    bottom = max(box[3] for box in crops)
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
    pattern = re.compile(rb"showinfo.*\bn:\s*(\d+)\s+pts:\s*(-?\d+)")
    previous_economy = []
    try:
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
            pixels = bytearray()
            for x1, y1, x2, y2 in boxes:
                crop = image.crop((x1 - left, y1 - top, x2 - left, y2 - top))
                pixels.extend(crop.resize((16, 16), Image.Resampling.BOX).convert("L").tobytes())
            if frame > 0:
                wait_until(start_ms + media_ms)
            rust.stdin.write(source_pts.to_bytes(8, "little", signed=True) + pixels)
            rust.stdin.flush()
            result = json.loads(rust.stdout.readline())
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
                    if economy_boxes:
                        economy = [image.crop((x1-left, y1-top, x2-left, y2-top)).convert("L")
                                   for x1, y1, x2, y2 in economy_boxes]
                        # Ignore small codec fluctuations. A material change in any of
                        # the HUD crops makes earlier OCR unsafe for an XP decision.
                        result["economyChanged"] = any(
                            sum(ImageChops.difference(before, after).histogram()[35:])
                            >= max(4, after.width * after.height * .02)
                            for before, after in zip(previous_economy, economy))
                        previous_economy = economy
                    if bench_box is not None:
                        x1, y1, x2, y2 = bench_box
                        region = image.crop((x1 - left, y1 - top, x2 - left, y2 - top))
                        vacancy = matches_signature(region, bench_signature, max_error=24, min_correlation=0.97)
                        result["benchFreeSlot"] = bench["slot"] if vacancy else None
                    if context is not None:
                        def crop_context(box):
                            x1, y1, x2, y2 = box
                            return image.crop((x1 - left, y1 - top, x2 - left, y2 - top))

                        result["context"] = context.observe(crop_context)
                print(json.dumps({**result, "frame": frame, "timeBase": list(time_base), "mediaTimeMs": media_ms,
                                  "detectedAtMs": wall_ms()}), flush=True)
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
