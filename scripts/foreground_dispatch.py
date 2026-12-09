"""Opt-in, one-attempt foreground cursor adapter; no window activation or hooks."""
import math
import time


class Blocked(RuntimeError):
    pass


class WindowsDesktop:
    def __init__(self):
        import ctypes
        import win32api
        import win32con
        import win32gui
        import win32process
        from PIL import ImageGrab
        self.api, self.con, self.gui = win32api, win32con, win32gui
        self.owner = win32process.GetWindowThreadProcessId
        self.grab = ImageGrab.grab
        # Capture and cursor must use the same physical pixel coordinates.
        if not ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)):
            raise Blocked("dpi_context_unavailable")

    def snapshot(self, hwnd):
        g = self.gui
        if not g.IsWindow(hwnd) or not g.IsWindowVisible(hwnd) or not g.IsWindowEnabled(hwnd):
            raise Blocked("target_unavailable")
        root = g.GetAncestor(hwnd, 2)  # GA_ROOT
        if not root or g.IsIconic(root) or not g.IsWindowVisible(root):
            raise Blocked("target_unavailable")
        thread, pid = self.owner(hwnd)
        if self.owner(root)[1] != pid:
            raise Blocked("root_owner_changed")
        if g.GetForegroundWindow() != root:
            raise Blocked("focus_lost")
        left, top, right, bottom = g.GetClientRect(hwnd)
        if (left, top) != (0, 0) or right <= 0 or bottom <= 0:
            raise Blocked("invalid_geometry")
        origin = g.ClientToScreen(hwnd, (0, 0))
        end = g.ClientToScreen(hwnd, (right, bottom))
        if end != (origin[0]+right, origin[1]+bottom):
            raise Blocked("invalid_geometry")
        return (root, thread, pid, g.GetClassName(hwnd), g.GetWindowText(hwnd),
                (*origin, *end))

    def clear(self, root, rect):
        # Conservative: any visible top-level window above the root whose bounds
        # intersect the client is treated as occlusion, even if transparent.
        g, a = self.gui, self.api
        x, y, r, b = rect
        sx, sy, sw, sh = (a.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        if not (sx <= x < r <= sx+sw and sy <= y < b <= sy+sh):
            return False
        above = g.GetTopWindow(0)
        seen = set()
        while above and above != root:
            if above in seen:
                return False
            seen.add(above)
            if g.IsWindowVisible(above) and not g.IsIconic(above):
                l, t, rr, bb = g.GetWindowRect(above)
                if max(x, l) < min(r, rr) and max(y, t) < min(b, bb):
                    return False
            above = g.GetWindow(above, self.con.GW_HWNDNEXT)
        return above == root

    def hit(self, hwnd, point):
        hit = self.gui.WindowFromPoint(point)
        return hit == hwnd or bool(hit and self.gui.IsChild(hwnd, hit)
                                   and self.owner(hit)[1] == self.owner(hwnd)[1])

    def image(self, rect):
        return self.grab(bbox=rect, all_screens=True).convert("RGB")

    def cursor(self):
        return self.api.GetCursorPos()

    def buttons_up(self):
        return not any(self.api.GetAsyncKeyState(k) & 0x8000 for k in (1, 2, 4, 5, 6))

    def move(self, point):
        self.api.SetCursorPos(point)

    def button(self, down):
        self.api.mouse_event(self.con.MOUSEEVENTF_LEFTDOWN if down else self.con.MOUSEEVENTF_LEFTUP,
                             0, 0, 0, 0)


class ForegroundCapture:
    """Pinned physical screen capture plus one attempted gesture per session."""
    def __init__(self, hwnd, expected_pid, *, desktop=None, clock=time.perf_counter):
        if type(expected_pid) is not int or expected_pid <= 0 or not hwnd:
            raise Blocked("explicit_target_required")
        self.hwnd, self.pid = hwnd, expected_pid
        self.desktop = desktop if desktop is not None else WindowsDesktop()
        self.clock = clock
        self.bound = self.desktop.snapshot(hwnd)
        if self.bound[2] != expected_pid:
            raise Blocked("target_pid_mismatch")
        self.reason = None
        self.lost = False
        self.attempted = False
        self.last_verified = None
        self.check()

    def check(self, points=()):
        if self.desktop.snapshot(self.hwnd) != self.bound:
            raise Blocked("target_or_geometry_changed")
        root, _, _, _, _, rect = self.bound
        if not self.desktop.clear(root, rect):
            raise Blocked("occluded_or_offscreen")
        x, y, r, b = rect
        for p in (*points, (x,y), (r-1,y), (x,b-1), (r-1,b-1)):
            if not self.desktop.hit(self.hwnd, p):
                raise Blocked("target_hit_test_failed")

    def same_window(self):
        try:
            self.check()
            return True
        except Exception as exc:
            self.reason = str(exc) if isinstance(exc, Blocked) else "desktop_validation_failed"
            return False

    def read(self):
        try:
            self.check()
            rect = self.bound[-1]
            image = self.desktop.image(rect)
            self.check()
            if image.size != (rect[2]-rect[0], rect[3]-rect[1]):
                raise Blocked("capture_geometry_changed")
            self.reason = None
            return image
        except Exception as exc:
            self.reason = str(exc) if isinstance(exc, Blocked) else "desktop_capture_failed"
            return None

    def dispatch(self, gesture, validate, max_age_ms):
        """validate(image) returns a rejection reason or None; never retries input."""
        if self.attempted:
            return {"status":"blocked", "reason":"attempt_budget_exhausted", "inputAttempted":False}
        self.attempted = True
        trace = {"status":"blocked", "inputAttempted":False, "events":[]}
        pressed = False
        try:
            if not math.isfinite(max_age_ms) or max_age_ms <= 0:
                raise Blocked("invalid_refresh_age")
            action, events = gesture["action"], gesture["events"]
            expected = ["down", "move", "up"] if action == "position" else ["down", "up"]
            if (action not in ("buy", "buy-xp", "reroll", "position")
                    or gesture.get("executed") is not False
                    or [e["event"] for e in events] != expected
                    or any(e.get("button", "left") != "left" for e in events)):
                raise Blocked("unsupported_gesture")
            x, y, r, b = self.bound[-1]
            points = []
            for event in events:
                a, c = event["at"]
                if type(a) is not int or type(c) is not int or not (0 <= a < r-x and 0 <= c < b-y):
                    raise Blocked("point_out_of_bounds")
                points.append((x+a, y+c))
            if points[-1] != points[-2] or (action == "position" and points[0] == points[-1]):
                raise Blocked("invalid_gesture_endpoints")

            def fresh():
                started = self.clock()
                self.check(points)
                image = self.read()
                if image is None:
                    raise Blocked(self.reason or "capture_unavailable")
                reason = validate(image)
                if reason:
                    raise Blocked(reason)
                self.check(points)
                if (self.clock()-started)*1000 >= max_age_ms:
                    raise Blocked("refresh_expired")
                self.last_verified = image
                return started

            def guard(point, started):
                self.check(points)
                if (self.clock()-started)*1000 >= max_age_ms:
                    raise Blocked("refresh_expired")
                if self.desktop.cursor() != point:
                    raise Blocked("cursor_moved")

            fresh()  # stale plans must not even move the pointer
            if not self.desktop.buttons_up():
                raise Blocked("mouse_button_already_down")
            self.check(points)
            self.desktop.move(points[0])
            trace["events"].append({"event":"move", "screen":list(points[0])})
            started = fresh()  # hover may change the HUD; revalidate before down
            guard(points[0], started)
            if not self.desktop.buttons_up():
                raise Blocked("mouse_button_already_down")
            guard(points[0], started)
            trace["validatedAt"] = started
            trace["inputAttempted"] = True
            pressed = True  # release even if the native down call raises
            self.desktop.button(True)
            trace["events"].append({"event":"down", "screen":list(points[0])})
            if action == "position":
                guard(points[0], started)
                self.desktop.move(points[1])
                trace["events"].append({"event":"move", "screen":list(points[1])})
            guard(points[-1], started)
            self.desktop.button(False)
            pressed = False
            trace["events"].append({"event":"up", "screen":list(points[-1])})
            self.check(points)
            trace["status"] = "sent"
        except (Exception, KeyboardInterrupt) as exc:
            trace.update(status="uncertain" if trace["inputAttempted"] else "blocked",
                         reason=str(exc) if isinstance(exc, Blocked) else
                         "interrupted" if isinstance(exc, KeyboardInterrupt) else "desktop_dispatch_failed")
        finally:
            if pressed:
                try:
                    self.desktop.button(False)  # release only; never reposition after failure
                    trace["cleanupRelease"] = True
                except Exception:
                    trace["cleanupRelease"] = False
            trace["finishedAt"] = self.clock()
        return trace
