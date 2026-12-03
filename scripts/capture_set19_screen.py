"""Sample an explicit display or the primary screen and feed the guarded Set 19 engine."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import sys
from threading import Lock
import time

from PIL import ImageGrab

from hud_set19 import Set19HudReader
from set19_frame_detector import FrameDetector
from set19_replay_clock import wall_ms


def capture_frame(grab, size, clock):
    started = clock()
    try:
        image = grab()
    except OSError:
        return None, {"captureStartedAtMs": started}, "capture_unavailable"
    timing = {"captureStartedAtMs": started, "capturedAtMs": clock()}
    if image.size != size:
        return None, timing, "capture_size_changed"
    return image, timing, None


def write_record(stream, value):
    print(json.dumps(value, allow_nan=False), file=stream, flush=True)


def screen_outputs(stream):
    lock = Lock()

    def send(channel, record):
        with lock:
            write_record(stream, {"channel": channel, "record": record})

    return send


def stream_frames(args, reader, detector, send, *, grab, clock, start):
    size = args.width, args.height
    fps = args.fps
    count = args.seconds * fps
    time_base = [1, fps]
    skipped = 0
    pending = None

    def recognize(image, record):
        beginning = clock()
        hud = reader.read(image)
        send("ocr", {**hud, **record, "set": 19, "patch": reader.patch,
                     "recognitionLatencyMs": clock() - beginning})

    with ThreadPoolExecutor(max_workers=1) as ocr:
        for frame in range(count):
            media_ms = frame * 1000 / fps
            next_ms = (frame + 1) * 1000 / fps
            scheduled = start + media_ms
            deadline = start + next_ms
            while (remaining := scheduled - clock()) > 0:
                time.sleep(remaining / 1000)
            if clock() >= deadline:
                image, timing, reason = None, {}, "capture_late"
            else:
                image, timing, reason = capture_frame(grab, size, clock)
                if image is not None and clock() >= deadline:
                    image, reason = None, "capture_late"

            result = detector.lose_frame(reason) if reason else detector.observe(image.crop, frame)
            if result["type"] == "sample":
                result["type"] = "shopProgress"
            point = {"frame": frame, "pts": frame, "timeBase": time_base, "mediaTimeMs": media_ms, **timing}
            send("detector", {**result, **point, "detectedAtMs": clock(),
                              "pendingChange": result.get("pendingChange", False),
                              "nextMediaTimeMs": next_ms})
            if pending is not None and pending.done():
                pending.result()
                pending = None
            if frame % args.stride == 0:
                if image is None or pending is not None:
                    skipped += 1
                else:
                    pending = ocr.submit(recognize, image, {**point, "scheduledAtMs": scheduled,
                                                            "droppedFrames": skipped})
        media_end = count * 1000 / fps
        while (remaining := start + media_end - clock()) > 0:
            time.sleep(remaining / 1000)
        send("detector", {**detector.lose_frame("capture_ended"), "frame": count, "pts": count,
                          "timeBase": time_base, "mediaTimeMs": media_end, "detectedAtMs": clock(),
                          "pendingChange": False, "nextMediaTimeMs": None})
        if pending is not None:
            pending.result()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--display")
    source.add_argument("--primary", action="store_true")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--augment-profile", type=argparse.FileType("r"))
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--fps", type=int, required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--stride", type=int, required=True)
    args = parser.parse_args()
    if min(args.width, args.height, args.fps, args.seconds, args.stride) < 1 or args.fps > 60:
        parser.error("screen capture requires positive dimensions, duration, stride and fps up to 60")
    augment_profile = None
    if args.augment_profile:
        with args.augment_profile as source_file:
            augment_profile = json.load(source_file)
    reader = Set19HudReader(args.profile)
    try:
        reader.prepare_for_video()
        with FrameDetector(reader.profile, (args.width, args.height), track_economy=True,
                           track_bench=True, track_context=True, augment_profile=augment_profile) as detector:
            origin_wall, origin_ticks = wall_ms(), time.monotonic_ns()

            def clock():
                return origin_wall + (time.monotonic_ns() - origin_ticks) / 1_000_000

            ready = {"type": "ready", "firstPts": 0, "timeBase": [1, args.fps],
                     "screenGeometry": {"width": args.width, "height": args.height, "viewport": reader.profile["viewport"],
                                        "fps": args.fps, "slots": args.fps * args.seconds,
                                        "captureMode": "primary" if args.primary else "x11-display"}}
            send = screen_outputs(sys.stdout)
            send("ocr", ready)
            send("detector", ready)
            start = json.loads(sys.stdin.readline())["playbackStartMs"]
            if not isinstance(start, (int, float)) or not math.isfinite(start):
                raise ValueError("invalid shared capture start")
            grab = ImageGrab.grab if args.primary else lambda: ImageGrab.grab(xdisplay=args.display)
            stream_frames(args, reader, detector, send, grab=grab, clock=clock, start=start)
    finally:
        reader.close()


if __name__ == "__main__":
    main()
