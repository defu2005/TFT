#!/usr/bin/env python3
"""Read-only, pinned-window Set 19 evidence for the one-card smoke producer."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from PIL import ImageGrab

from hud_set19 import Set19HudReader
from set19_replay_context import FrameIdentity, NEGATIVE, ReplayContext


class ClientCapture:
    def __init__(self, window, layout, gui, process, user, grab):
        self.window, self.layout = window, layout
        self.gui, self.process, self.user, self.grab = gui, process, user, grab

    def check(self):
        hwnd = self.window["hwnd"]
        if (not self.gui.IsWindow(hwnd) or not self.gui.IsWindowVisible(hwnd)
                or self.gui.IsIconic(hwnd) or self.gui.GetForegroundWindow() != hwnd
                or self.gui.GetWindowText(hwnd) != self.window["title"]
                or self.process.GetWindowThreadProcessId(hwnd)[1] != self.window["pid"]):
            raise ValueError("window_identity_or_focus_changed")
        _, _, width, height = self.gui.GetClientRect(hwnd)
        x, y = self.gui.ClientToScreen(hwnd, (0, 0))
        if ([width, height] != self.layout["clientSizePx"] or [x, y] != self.layout["clientOriginPx"]
                or self.user.GetDpiForWindow(hwnd) * 100 != self.layout["dpiScalePercent"] * 96):
            raise ValueError("window_geometry_or_dpi_changed")
        for point in ((x, y), (x + width - 1, y), (x, y + height - 1),
                      (x + width - 1, y + height - 1), (x + width // 2, y + height // 2)):
            if self.user.GetAncestor(self.gui.WindowFromPoint(point), 2) != hwnd:
                raise ValueError("client_region_occluded")
        return x, y, x + width, y + height

    def read(self):
        box = self.check()
        started = time.time_ns()
        image = self.grab(bbox=box, all_screens=True)
        captured = time.time_ns()
        capture_tick = time.monotonic_ns()
        if self.check() != box or tuple(image.size) != tuple(self.layout["clientSizePx"]):
            raise ValueError("window_geometry_changed")
        if image.convert("L").resize((1, 1)).getpixel((0, 0)) < 8:
            raise ValueError("black_capture")
        return image, started, captured, capture_tick


def pinned_file(config_dir, entry):
    path = (config_dir / entry["path"]).resolve()
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise ValueError("profile SHA-256 mismatch")
    return data


def main(config_path):
    if os.name != "nt":
        raise ValueError("Windows capture requires Windows")
    import win32gui
    import win32process

    config_path = Path(config_path).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    approval = config["profileApproval"]
    layout = approval["layout"]
    if (not isinstance(approval["reference"], str) or not approval["reference"].strip()
            or layout["backend"] != "screen" or layout["patch"] != config["decision"]["patch"]
            or layout["uiScalePercent"] <= 0 or layout["dpiScalePercent"] <= 0):
        raise ValueError("approved layout and capture backend required")
    hud_data = pinned_file(config_path.parent, approval["hud"])
    context_data = pinned_file(config_path.parent, approval["context"])
    profile = json.loads(context_data)
    if not set(NEGATIVE) <= profile.keys():
        raise ValueError("context profile is missing negative groups")
    context = ReplayContext(profile, layout["clientSizePx"])
    user = ctypes.windll.user32
    user.SetThreadDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
    user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    if not user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)):
        raise ValueError("dpi_context_failed")
    user.GetDpiForWindow.argtypes = (wintypes.HWND,)
    user.GetDpiForWindow.restype = wintypes.UINT
    user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user.GetAncestor.restype = wintypes.HWND
    window = ClientCapture(config["window"], layout, win32gui, win32process, user, ImageGrab.grab)
    stream = uuid4().hex
    origin = time.monotonic_ns()
    epoch = time.time_ns() - origin
    # Use the pinned bytes even if someone edits the source profile during setup.
    with TemporaryDirectory(prefix="tft-buy-profile-") as directory:
        snapshot = Path(directory) / "hud.json"
        snapshot.write_bytes(hud_data)
        reader = Set19HudReader(snapshot)
    try:
        frame, past_pts = 0, -1
        while True:
            print('{"type":"captureStarted"}', flush=True)
            image, started, captured, monotonic = window.read()
            if started > captured or abs(captured - monotonic - epoch) > 30_000_000:
                raise ValueError("capture_clock_adjusted")
            pts = (monotonic - origin) // 1_000_000
            if pts <= past_pts:
                raise ValueError("capture_time_did_not_advance")
            past_pts = pts
            identity = FrameIdentity(stream, frame, pts, (1, 1000), image.size)
            observed_context = context.observe(image.crop, identity)
            hud = reader.read(image) if observed_context["eligible"] else {}
            window.check()
            print(json.dumps({
                "source": "screen", "streamId": stream, "frame": frame, "pts": pts, "timeBase": [1, 1000],
                "geometry": {"window": config["window"], "size": list(image.size), "origin": layout["clientOriginPx"]},
                "captureStartedAtMs": started // 1_000_000, "capturedAtMs": captured // 1_000_000,
                "hud": {**hud, "set": 19, "patch": layout["patch"]},
                "context": {**observed_context, "frame": frame, "pts": pts},
            }), flush=True)
            frame += 1
            time.sleep(0.1)
    finally:
        reader.close()


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (IndexError, OSError, ValueError, KeyError, TypeError, ImportError) as error:
        sys.exit(f"BUY capture: {error}")
