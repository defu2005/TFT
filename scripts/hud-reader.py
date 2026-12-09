#!/usr/bin/env python3
"""Read the TFT HUD from the Windows client, an image, or a paced video replay."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
import hashlib
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageGrab

from hud_ocr import HudReader


def find_tft_hwnd(win32gui):
    candidates = []

    def inspect_window(handle, _):
        if (win32gui.IsWindowVisible(handle) and
                win32gui.GetWindowText(handle).strip().casefold() in {"tft", "teamfight tactics"}):
            candidates.append(handle)

    win32gui.EnumWindows(inspect_window, None)
    return candidates[0] if len(candidates) == 1 else None


class WindowCapture:
    def __init__(self, backend, window_handle=None):
        if os.name != "nt":
            raise ValueError("live window capture requires Windows; use --image or --video here")
        import win32gui
        import pywintypes

        self.gui = win32gui
        self.error = pywintypes.error
        import win32process
        self.owner = win32process.GetWindowThreadProcessId
        self.hwnd = window_handle
        self.pid = None
        self.lost = False
        if window_handle is not None:
            if not self.gui.IsWindow(window_handle):
                raise ValueError("Selected window does not exist")
            self.pid = self.owner(window_handle)[1]
        self.backend = backend
        # Use physical client pixels on monitors with different DPI settings.
        user32 = ctypes.windll.user32
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        self.print_window = user32.PrintWindow
        self.print_window.argtypes = (wintypes.HWND, wintypes.HDC, wintypes.UINT)
        self.print_window.restype = wintypes.BOOL
        self.get_dibits = ctypes.windll.gdi32.GetDIBits
        self.get_dibits.argtypes = (wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                                    ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT)
        self.get_dibits.restype = ctypes.c_int

    def read(self):
        if self.backend == "screen":
            # The pilot may request screen capture from a worker thread.
            ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        try:
            return self.capture_client()
        except self.error as exc:
            raise OSError(f"TFT client capture failed: {exc}") from exc

    def same_window(self):
        if not self.gui.IsWindow(self.hwnd) or self.owner(self.hwnd)[1] != self.pid:
            self.lost = True
            return False
        return True

    def capture_client(self):
        if self.lost:
            return None
        if self.hwnd is None:
            self.hwnd = find_tft_hwnd(self.gui)
            if self.hwnd is None:
                return None
            self.pid = self.owner(self.hwnd)[1]
        hwnd = self.hwnd
        if not self.same_window():
            return None
        if not self.gui.IsWindowVisible(hwnd) or self.gui.IsIconic(hwnd):
            return None
        left, top, width, height = self.gui.GetClientRect(hwnd)
        if width <= 0 or height <= 0:
            return None
        if self.backend == "screen":
            if hwnd != self.gui.GetForegroundWindow():
                return None
            origin = self.gui.ClientToScreen(hwnd, (left, top))
            extent = self.gui.ClientToScreen(hwnd, (width, height))
            frame = ImageGrab.grab(bbox=(*origin, *extent), all_screens=True)
            return frame if self.same_window() and hwnd == self.gui.GetForegroundWindow() else None

        window_dc = self.gui.GetDC(hwnd)
        target = bitmap = previous = None
        try:
            target = self.gui.CreateCompatibleDC(window_dc)
            bitmap = self.gui.CreateCompatibleBitmap(window_dc, width, height)
            previous = self.gui.SelectObject(target, bitmap)
            if not self.print_window(hwnd, target, 3):  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
                return None
            self.gui.SelectObject(target, previous)
            previous = None
            # BITMAPINFOHEADER with a negative height requests top-down BGRX rows.
            header = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
            pixels = ctypes.create_string_buffer(width*height*4)
            info = ctypes.create_string_buffer(header)
            if self.get_dibits(window_dc, int(bitmap), 0, height, pixels, info, 0) != height:
                return None
            if not self.same_window():
                return None
            return Image.frombytes("RGB", (width,height), pixels.raw, "raw", "BGRX")
        finally:
            if previous is not None:
                self.gui.SelectObject(target, previous)
            if target is not None:
                self.gui.DeleteDC(target)
            if bitmap is not None:
                self.gui.DeleteObject(bitmap)
            self.gui.ReleaseDC(hwnd, window_dc)


def publish(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        staged = Path(tmp.name)
        try:
            json.dump(record, tmp, ensure_ascii=False, allow_nan=False)
            tmp.close()
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)


def sample(recognize, capture, source, index, scheduled, interval, dropped, *, source_size=None, session_start=None):
    start = time.perf_counter()
    capture_started_at = time.time_ns() // 1_000_000
    error = None
    try:
        image = capture()
    except OSError as exc:
        if source != "window":
            raise
        image = None
        error = str(exc)
    captured = time.perf_counter()
    captured_at = time.time_ns() // 1_000_000
    data = {"hudDetected": False, "gold": None, "level": None, "shop": None,
            "shopSlots": [None] * 5}
    if image is not None:
        try:
            data = recognize(image)
        except (subprocess.SubprocessError, OSError) as exc:
            error = f"OCR failed: {exc}"
    elif source == "window" and error is None:
        error = "TFT client frame unavailable"
    finished = time.perf_counter()
    latency = lambda seconds: round(seconds * 1000, 2)
    if session_start is not None:
        pts = round((captured - session_start) * 1_000_000)
    else:
        # Output timeline of the fps filter, or time zero for a still image.
        pts = round(index * interval * 1_000_000) if source == "video" else 0
    return {
        "hudSchema": 2, "set": 18, "source": source, "frame": index,
        "capturedAtMs": captured_at,
        **({"captureStartedAtMs": capture_started_at} if source == "window" else {}),
        "pts": pts, "timeBase": [1, 1_000_000], "mediaTimeMs": pts / 1000,
        "resolution": list(source_size or image.size) if image is not None else None,
        "captureLatencyMs": latency(captured - start),
        "recognitionLatencyMs": latency(finished - captured),
        "processingLatencyMs": latency(finished - start),
        "scheduleLagMs": latency(start - scheduled),
        "endToEndLatencyMs": latency(finished - scheduled),
        "deadlineMissed": finished - scheduled > interval,
        "droppedFrames": dropped,
        "error": error,
        **data,
    }


def full_frame_reader(reader, unit_panel, shop_controls=False):
    if not (unit_panel or shop_controls):
        return reader.read
    from tft_hud_ocr.unit_panel import read_unit_panel
    from tft_hud_ocr.shop_controls import mark_empty_offers, read_shop_controls
    from tft_hud_ocr.player_hp import read_player_hp
    def read(image):
        hud = dict(reader.read(image))
        if unit_panel:
            hud['selectedUnit'] = read_unit_panel(image, reader)
        if shop_controls and hud.get('hudDetected'):
            hud.update(read_shop_controls(image, reader))
            hud["shopSlots"] = mark_empty_offers(image, hud["shopSlots"])
            if hud.get('hp') is None:
                hud['hp'] = read_player_hp(image, reader)
        return hud
    return read


def window_records(reader, interval, backend, *, unit_panel=False, shop_controls=False, window_handle=None):
    recognize = full_frame_reader(reader, unit_panel, shop_controls)
    window = WindowCapture(backend, window_handle)
    scheduled = time.perf_counter()
    started = scheduled
    index = dropped = 0
    while True:
        time.sleep(max(0, scheduled - time.perf_counter()))
        record = sample(recognize, window.read, "window", index, scheduled, interval, dropped, session_start=started)
        yield {**record, "captureBackend": backend, "windowHandle": window.hwnd,
               "windowPid": window.pid, "windowLost": window.lost}
        scheduled += interval
        index += 1
        # Accept a late sample instead of bursting through obsolete deadlines.
        skipped = max(0, math.floor((time.perf_counter() - scheduled) / interval))
        scheduled += skipped * interval
        index += skipped
        dropped += skipped


def video_records(reader, filename, interval, *, unit_panel=False, shop_controls=False):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "json", filename], capture_output=True, check=True,
    )
    streams = json.loads(result.stdout)["streams"]
    if not streams:
        raise ValueError("input has no video stream")
    stream = streams[0]
    size = stream["width"], stream["height"]
    (left, top, right, bottom), boxes = reader.video_crops(size)
    if unit_panel or shop_controls:
        left, top, right, bottom = 0, 0, *size
    hud_size = right - left, bottom - top
    frame_bytes = hud_size[0] * hud_size[1] * 3
    # Crop only after converting to RGB so subsampled chroma yields the same
    # boundary pixels as decoding the full frame to RGB before cropping.
    filters = f"fps={1 / interval:.9f}:start_time=0,format=rgb24,crop={hud_size[0]}:{hud_size[1]}:{left}:{top}:exact=1"

    def recognize(image):
        return reader.read_crops(image, boxes)

    if unit_panel or shop_controls:
        recognize = full_frame_reader(reader, unit_panel, shop_controls)

    command = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-noautorotate", "-i", filename,
               "-map", "0:v:0", "-vf", filters, "-threads", "2",
               "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as decoder, ThreadPoolExecutor(max_workers=1) as prefetch:
        def read_frame():
            data = decoder.stdout.read(frame_bytes)
            if data and len(data) != frame_bytes:
                raise ValueError("video decoder returned an incomplete frame")
            return data

        first_scheduled = time.perf_counter()
        pending = prefetch.submit(read_frame)

        def take_frame():
            nonlocal pending
            data = pending.result()
            if data:
                # Keep just the next frame moving through the pipe during OCR.
                pending = prefetch.submit(read_frame)
            return data

        def capture():
            data = take_frame()
            return Image.frombytes("RGB", hud_size, data) if data else None

        try:
            # Initialize Tesseract while FFmpeg decodes the first frame. The
            # first scheduled tick still includes initialization and decoding.
            reader.prepare_for_video()
            first = sample(recognize, capture, "video", 0, first_scheduled, interval, 0, source_size=size)
            if first["resolution"] is None:
                if decoder.wait():
                    raise ValueError("ffmpeg could not decode the video")
                return
            # Record cold-start latency on sample zero. Pace the rest once
            # the first result is available so decoder startup cannot skip it.
            started = time.perf_counter()
            yield first
            index, dropped = 1, 0
            while True:
                skipped = max(0, math.floor((time.perf_counter() - started) / interval) - index)
                if skipped:
                    for _ in range(min(skipped, 8)):
                        if not take_frame():
                            if decoder.wait():
                                raise ValueError("ffmpeg could not decode the video")
                            return
                        index += 1
                        dropped += 1
                    continue
                scheduled = started + index * interval
                time.sleep(max(0, scheduled - time.perf_counter()))
                record = sample(recognize, capture, "video", index, scheduled, interval, dropped, source_size=size)
                if record["resolution"] is None:
                    break
                yield record
                index += 1
            if decoder.wait():
                raise ValueError("ffmpeg could not decode the video")
        finally:
            if decoder.poll() is None:
                decoder.terminate()


def _load_cached_hud_reader():
    hud_ocr_pkg = Path(__file__).resolve().parents[1] / "packages" / "hud-ocr"
    if hud_ocr_pkg.is_dir() and str(hud_ocr_pkg) not in sys.path:
        sys.path.insert(0, str(hud_ocr_pkg))
    try:
        from tft_hud_ocr.roi_cache import CachedHudReader
    except ImportError:
        return None
    return CachedHudReader


def _load_apply_calibrated_threshold():
    hud_ocr_pkg = Path(__file__).resolve().parents[1] / "packages" / "hud-ocr"
    if hud_ocr_pkg.is_dir() and str(hud_ocr_pkg) not in sys.path:
        sys.path.insert(0, str(hud_ocr_pkg))
    try:
        import apply_calibrated_threshold as threshold_cfg
    except ImportError:
        return None
    return threshold_cfg


def _resolve_min_confidence(min_confidence=None, threshold_config=None):
    if min_confidence is not None and threshold_config is not None:
        raise ValueError("Specify either min_confidence or threshold_config, not both")
    if min_confidence is not None:
        if isinstance(min_confidence, bool) or type(min_confidence) is not int or not 1 <= min_confidence <= 100:
            raise ValueError("--min-confidence must be an integer in [1, 100]")
        return min_confidence
    if threshold_config is not None:
        threshold_cfg = _load_apply_calibrated_threshold()
        if threshold_cfg is None:
            raise ValueError("apply_calibrated_threshold is unavailable to load --threshold-config")
        resolution = threshold_cfg.load_set19_confidence_threshold(threshold_config=Path(threshold_config))
        if resolution.source != "threshold_config":
            raise ValueError(
                f"Invalid --threshold-config ({threshold_config}): {resolution.fallback_reason or resolution.source}"
            )
        return resolution.threshold
    return None


def build_reader(profile, language, tesseract, *, use_roi_cache=True, min_confidence=None, threshold_config=None):
    """Instantiate HudReader, wrapping with CachedHudReader when enabled and available."""
    resolved_min_conf = _resolve_min_confidence(min_confidence=min_confidence, threshold_config=threshold_config)
    kwargs = {"min_confidence": resolved_min_conf} if resolved_min_conf is not None else {}
    reader_cls = HudReader
    if profile and json.loads(Path(profile).read_text(encoding="utf-8")).get("catalog"):
        package = str(Path(__file__).resolve().parents[1] / "packages/hud-ocr")
        if package not in sys.path:
            sys.path.insert(0, package)
        from tft_hud_ocr.hud_ocr import HudReader as CatalogReader
        reader_cls = CatalogReader
    reader = reader_cls(profile, language, tesseract, **kwargs)
    if use_roi_cache:
        cache_cls = _load_cached_hud_reader()
        if cache_cls is not None:
            return cache_cls(reader)
    return reader


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    media = parser.add_mutually_exclusive_group()
    media.add_argument("--image", type=Path)
    media.add_argument("--video")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--language", default="eng", help="installed Tesseract language")
    parser.add_argument("--tesseract", default="tesseract", help="path to the Tesseract executable")
    parser.add_argument("--capture", choices=("window", "screen"), default="window",
                        help="Windows capture backend; screen requires TFT in foreground")
    parser.add_argument("--window-handle", type=lambda value: int(value, 0),
                        help="pin Windows capture to this decimal or hexadecimal HWND for the session")
    parser.add_argument("--interval", type=float, default=0.25, help="seconds between samples")
    parser.add_argument("--shop-controls", action="store_true", help="read XP, reroll cost and the expanded HP badge on the English 16:9 Set 19 HUD")
    parser.add_argument("--unit-panel", action="store_true", help="read the selected unit title on a full Set 19 frame")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--no-roi-cache", action="store_true",
                        help="disable per-ROI pixel-diff caching across consecutive frames")
    threshold_group = parser.add_mutually_exclusive_group()
    threshold_group.add_argument("--min-confidence", type=int,
                                 help="override OCR acceptance confidence threshold (1-100)")
    threshold_group.add_argument("--threshold-config", type=Path,
                                 help="path to validated tft.hud_ocr.threshold.v1 JSON config")
    parser.add_argument("--output", type=Path, help="write the latest HUD atomically")
    args = parser.parse_args()
    if args.window_handle is not None and (args.window_handle <= 0 or args.video or args.image):
        parser.error("--window-handle requires a positive HWND in window capture mode")
    if not math.isfinite(args.interval) or args.interval <= 0:
        parser.error("--interval must be positive and finite")
    if shutil.which(args.tesseract) is None:
        parser.error("Tesseract is required; install it or pass --tesseract")
    if args.video and any(shutil.which(command) is None for command in ("ffmpeg", "ffprobe")):
        parser.error("--video requires ffmpeg and ffprobe")
    if (args.video or args.image) and args.capture != "window":
        parser.error("--capture screen is only for a live window")
    reader = None
    try:
        reader = build_reader(
            args.profile,
            args.language,
            args.tesseract,
            use_roi_cache=not args.no_roi_cache,
            min_confidence=args.min_confidence,
            threshold_config=args.threshold_config,
        )
        if (args.unit_panel or args.shop_controls) and reader.profile.get('set') != 19:
            parser.error('--unit-panel and --shop-controls require a Set 19 profile')
        if args.image:
            with args.image.open('rb') as stream, Image.open(stream) as image:
                records = [sample(full_frame_reader(reader, args.unit_panel, args.shop_controls), image.copy, "image", 0, time.perf_counter(), args.interval, 0)]
                if args.shop_controls:
                    stream.seek(0)
                    records[0]["imageSha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        elif args.video:
            records = video_records(reader, args.video, args.interval, unit_panel=args.unit_panel, shop_controls=args.shop_controls)
        else:
            args.output = args.output or Path("captures/hud-live.json")
            records = window_records(reader, args.interval, args.capture, unit_panel=args.unit_panel,
                                     shop_controls=args.shop_controls, window_handle=args.window_handle)

        try:
            for record in records:
                if "set" in reader.profile:
                    record["set"] = reader.profile["set"]
                if args.output:
                    started = time.perf_counter()
                    publish(args.output, record)
                    # Report publication timing on stdout, after replacing the file.
                    record["publishLatencyMs"] = round((time.perf_counter() - started) * 1000, 2)
                print(json.dumps(record, ensure_ascii=True), flush=True)
                if args.once:
                    break
        finally:
            if hasattr(records, "close"):
                records.close()
    except KeyboardInterrupt:
        return
    except (ValueError, OSError, ImportError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"HUD reader: {exc}\n")
    finally:
        if reader is not None:
            reader.close()


if __name__ == "__main__":
    main()
