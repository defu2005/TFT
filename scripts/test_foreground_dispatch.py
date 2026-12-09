"""Deterministic owned desktop model; optional Windows Tk smoke, never a game window."""
import os
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from foreground_dispatch import Blocked, ForegroundCapture


class Desktop:
    def __init__(self):
        self.state = (11, 12, 13, "fixture", "owned", (100, 200, 200, 300))
        self.focus = True
        self.visible = True
        self.hit_ok = True
        self.pointer = (100, 200)
        self.events = []
        self.pressed = False
        self.now = 0.0
        self.on_down = lambda: None
        self.on_move = lambda: None
        self.frame = Image.new("RGB", (100, 100), "black")

    def snapshot(self, hwnd):
        assert hwnd == 10
        if not self.focus:
            raise Blocked("focus_lost")
        return self.state

    def clear(self, root, rect):
        return self.visible

    def hit(self, hwnd, point):
        return self.hit_ok

    def image(self, rect):
        return self.frame.copy()

    def cursor(self):
        return self.pointer

    def buttons_up(self):
        return not self.pressed

    def move(self, point):
        self.pointer = point
        self.events.append(("move", point))
        self.on_move()

    def button(self, down):
        self.pressed = down
        self.events.append(("down" if down else "up", self.pointer))
        if down:
            self.on_down()


def fixture():
    desktop = Desktop()
    return desktop, ForegroundCapture(10, 13, desktop=desktop, clock=lambda: desktop.now)


def gesture(drag=False):
    events = [{"event":"down", "at":[20, 30]}]
    if drag:
        events.append({"event":"move", "at":[50, 60]})
    events.append({"event":"up", "at":[50, 60] if drag else [20, 30]})
    return {"action":"position" if drag else "buy", "events":events, "executed":False}


@pytest.mark.parametrize("drag", [False, True])
def test_owned_click_drag_and_single_attempt(drag):
    desktop, capture = fixture()
    result = capture.dispatch(gesture(drag), lambda _: None, 100)
    assert result["status"] == "sent" and result["inputAttempted"]
    end = (150, 260) if drag else (120, 230)
    assert desktop.events == [("move", (120, 230)), ("down", (120, 230))] + (
        [("move", end)] if drag else []) + [("up", end)]
    assert not desktop.pressed
    prior = desktop.events[:]
    assert capture.dispatch(gesture(), lambda _: None, 100)["reason"] == "attempt_budget_exhausted"
    assert desktop.events == prior


@pytest.mark.parametrize("change,reason", [
    (lambda d: setattr(d, "focus", False), "focus_lost"),
    (lambda d: setattr(d, "visible", False), "occluded_or_offscreen"),
    (lambda d: setattr(d, "hit_ok", False), "target_hit_test_failed"),
    (lambda d: setattr(d, "state", (*d.state[:-1], (110,200,210,300))), "target_or_geometry_changed"),
    (lambda d: setattr(d, "state", (11,12,99,*d.state[3:])), "target_or_geometry_changed"),
    (lambda d: setattr(d, "pressed", True), "mouse_button_already_down"),
])
def test_guard_failure_sends_nothing(change, reason):
    desktop, capture = fixture()
    change(desktop)
    result = capture.dispatch(gesture(), lambda _: None, 100)
    assert result["reason"] == reason and not result["inputAttempted"]
    assert not desktop.events


def test_stale_plan_no_cursor_move():
    desktop, capture = fixture()
    assert capture.dispatch(gesture(), lambda _: "hud_changed", 100)["reason"] == "hud_changed"
    assert not desktop.events


def test_hud_changes_after_hover_no_press():
    desktop, capture = fixture()
    desktop.on_move = lambda: desktop.frame.putpixel((0,0), (255,0,0))
    result = capture.dispatch(gesture(), lambda im: "hud_changed" if im.getpixel((0,0))[0] else None, 100)
    assert result["reason"] == "hud_changed" and not result["inputAttempted"]
    assert desktop.events == [("move", (120,230))]


def test_refresh_deadline_at_equality():
    desktop, capture = fixture()
    def validate(_):
        desktop.now += 0.125
    result = capture.dispatch(gesture(), validate, 125)
    assert result["reason"] == "refresh_expired" and not desktop.events


@pytest.mark.parametrize("change", [lambda d: setattr(d, "focus", False),
                                    lambda d: setattr(d, "visible", False),
                                    lambda d: setattr(d, "hit_ok", False)])
def test_partial_drag_releases_without_moving_elsewhere(change):
    desktop, capture = fixture()
    desktop.on_down = lambda: change(desktop)
    result = capture.dispatch(gesture(True), lambda _: None, 100)
    assert result["status"] == "uncertain" and result["inputAttempted"] and result["cleanupRelease"]
    assert desktop.events == [("move", (120,230)), ("down", (120,230)), ("up", (120,230))]
    assert not desktop.pressed
    assert capture.dispatch(gesture(), lambda _: None, 100)["reason"] == "attempt_budget_exhausted"


def test_bounds_and_pid_mismatch():
    desktop, capture = fixture()
    with pytest.raises(Blocked, match="target_pid_mismatch"):
        ForegroundCapture(10, 99, desktop=desktop)
    plan = gesture()
    plan["events"][0]["at"] = [100, 0]
    assert capture.dispatch(plan, lambda _: None, 100)["reason"] == "point_out_of_bounds"
    assert not desktop.events


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("TFT_OWNED_CURSOR_SMOKE") != "1",
                    reason="requires explicitly enabled isolated Windows desktop with owned Tk window")
def test_native_owned_tk_click():
    import tkinter as tk
    root = tk.Tk()
    try:
        root.title("Owned foreground adapter smoke")
        root.geometry("240x180+100+100")
        canvas = tk.Canvas(root, bg="white", highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        events = []
        canvas.bind("<ButtonPress-1>", lambda e: events.append(("down", e.x, e.y)))
        canvas.bind("<ButtonRelease-1>", lambda e: events.append(("up", e.x, e.y)))
        root.update()
        try:
            capture = ForegroundCapture(canvas.winfo_id(), os.getpid())
        except Blocked as exc:
            pytest.skip(f"Owned fixture not foreground/unobstructed: {exc}")
        result = capture.dispatch(gesture(), lambda _: None, 1000)
        root.update()
        assert result["status"] == "sent", result
        assert events == [("down",20,30), ("up",20,30)]
    finally:
        root.destroy()


def test_windows_z_order_model_blocks_intersecting_top_level():
    from types import SimpleNamespace
    from foreground_dispatch import WindowsDesktop
    desktop = WindowsDesktop.__new__(WindowsDesktop)
    desktop.api = SimpleNamespace(GetSystemMetrics=lambda i: {76:0,77:0,78:1000,79:1000}[i])
    desktop.con = SimpleNamespace(GW_HWNDNEXT=2)
    rects = {9:(300,300,400,400), 11:(100,200,200,300)}
    desktop.gui = SimpleNamespace(GetTopWindow=lambda _:9, GetWindow=lambda *_:11,
        IsWindowVisible=lambda _:True, IsIconic=lambda _:False, GetWindowRect=lambda h:rects[h])
    assert desktop.clear(11, rects[11])
    rects[9] = (150,250,250,350)
    assert not desktop.clear(11, rects[11])
    assert not desktop.clear(11, (-1,200,100,300))


def test_native_down_exception_still_releases():
    desktop, capture = fixture()
    def fail():
        raise OSError("down outcome unknown")
    desktop.on_down = fail
    result = capture.dispatch(gesture(), lambda _:None, 100)
    assert result["status"] == "uncertain" and result["cleanupRelease"]
    assert desktop.events[-1][0] == "up" and not desktop.pressed
