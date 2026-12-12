"""Send a planned mouse gesture to the pinned foreground PBE gameplay window."""
from pathlib import Path
import time


PBE_GAME = Path("C:/Riot Games/League of Legends (PBE)/Game/League of Legends.exe")


LIVE_GAME = Path("C:/Riot Games/Teamfight Tactics/Live/TFT/Binaries/Win64/TFTClient-Win64-Shipping.exe")


class DispatchRefused(RuntimeError):
    """The gesture could not be sent with a verified foreground target."""


class PbeMouse:
    def __init__(self, capture, *, live_normal=False):
        import psutil
        import win32api
        import win32con

        self.capture = capture
        self.live_normal = live_normal
        self.api = win32api
        self.flags = win32con
        try:
            self.process = psutil.Process(capture.pid)
            expected = LIVE_GAME if live_normal else PBE_GAME
            if Path(self.process.exe()).resolve() != expected.resolve():
                name = "TFT Live Normal" if live_normal else "PBE"
                raise DispatchRefused(f"Expected the installed {name} gameplay executable")
        except psutil.Error as error:
            raise DispatchRefused("Could not verify the PBE process") from error

    def dispatch(self, plan, frame_size, *, press_seconds=.02):
        gesture = plan["gesture"]
        events = gesture["events"]
        sequence = tuple(event["event"] for event in events)
        if gesture["executed"] or sequence not in (("down", "up"), ("down", "move", "up")):
            raise DispatchRefused("Expected a fresh click or drag")
        capture, api, flags = self.capture, self.api, self.flags
        action = gesture.get("action")
        repeats = gesture.get("repeats", 1)
        if self.live_normal and repeats != 1:
            raise DispatchRefused("Live Normal requires one gesture per HUD receipt")
        if (type(repeats) is not int or not 1 <= repeats <= 8
                or (repeats != 1 and (action != "buy-xp" or sequence != ("down", "up")))):
            raise DispatchRefused("Only Buy XP supports a bounded repeated click")
        settle_before_down = action in ("buy-xp", "choose") or (action == "position" and "move" in sequence)
        if settle_before_down:
            press_seconds = max(press_seconds, .09)
        button = events[0].get("button", "left")
        if any(event.get("button", "left") != button for event in events):
            raise DispatchRefused("Mixed mouse buttons")
        if button == "right" and gesture["action"] == "walk" and sequence == ("down", "up"):
            mouse_down, mouse_up = flags.MOUSEEVENTF_RIGHTDOWN, flags.MOUSEEVENTF_RIGHTUP
        elif button == "left":
            mouse_down, mouse_up = flags.MOUSEEVENTF_LEFTDOWN, flags.MOUSEEVENTF_LEFTUP
        else:
            raise DispatchRefused("Right button is restricted to a walk click")
        hwnd, gui = capture.hwnd, capture.gui
        origin = gui.ClientToScreen(hwnd, (0, 0))
        width, height = frame_size

        def verify(point):
            x, y = point
            if (not self.process.is_running() or not capture.same_window()
                    or gui.GetForegroundWindow() != hwnd or gui.IsIconic(hwnd)
                    or gui.GetClientRect(hwnd) != (0, 0, width, height)
                    or gui.ClientToScreen(hwnd, (0, 0)) != origin):
                raise DispatchRefused("PBE focus, identity or geometry changed")
            if not (0 <= x < width and 0 <= y < height):
                raise DispatchRefused("Gesture target is outside the captured client")
            screen = origin[0] + x, origin[1] + y
            if gui.WindowFromPoint(screen) != hwnd:
                raise DispatchRefused("Gesture target is occluded")
            return screen

        points = [verify(event["at"]) for event in events]
        if any(api.GetAsyncKeyState(key) & 0x8000 for key in (flags.VK_LBUTTON, flags.VK_RBUTTON)):
            raise DispatchRefused("A mouse button is already held")
        held = False
        gesture["mouseDownSent"] = False
        try:
            for event, point in zip(events*repeats, points*repeats):
                verify(event["at"])
                api.SetCursorPos(point)
                if settle_before_down and event["event"] == "down":
                    time.sleep(.08)
                if verify(event["at"]) != api.GetCursorPos():
                    raise DispatchRefused("Mouse position changed")
                if event["event"] == "down":
                    api.mouse_event(mouse_down, 0, 0, 0, 0)
                    held = True
                    gesture["mouseDownSent"] = True
                elif event["event"] == "up":
                    api.mouse_event(mouse_up, 0, 0, 0, 0)
                    held = False
                time.sleep(press_seconds)
        finally:
            if held:
                api.mouse_event(mouse_up, 0, 0, 0, 0)
        gesture["executed"] = True
        if gesture.get("action") in ("buy", "buy-xp", "reroll"):
            # Clear the hover glow or tooltip before collecting receipt pixels.
            try:
                neutral = verify((round(width * .10), round(height * .09)))
                api.SetCursorPos(neutral)
                gesture["cursorParked"] = api.GetCursorPos() == neutral
            except (DispatchRefused, capture.error):
                gesture["cursorParked"] = False
