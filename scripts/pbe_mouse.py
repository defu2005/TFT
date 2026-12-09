"""Send a planned mouse gesture to the pinned foreground PBE gameplay window."""
from pathlib import Path
import time


PBE_GAME = Path("C:/Riot Games/League of Legends (PBE)/Game/League of Legends.exe")


class DispatchRefused(RuntimeError):
    """The gesture could not be sent with a verified foreground target."""


class PbeMouse:
    def __init__(self, capture):
        import psutil
        import win32api
        import win32con

        self.capture = capture
        self.api = win32api
        self.flags = win32con
        try:
            self.process = psutil.Process(capture.pid)
            if Path(self.process.exe()).resolve() != PBE_GAME.resolve():
                raise DispatchRefused("Expected the installed PBE gameplay executable")
        except psutil.Error as error:
            raise DispatchRefused("Could not verify the PBE process") from error

    def dispatch(self, plan, frame_size):
        gesture = plan["gesture"]
        events = gesture["events"]
        sequence = tuple(event["event"] for event in events)
        if gesture["executed"] or sequence not in (("down", "up"), ("down", "move", "up")):
            raise DispatchRefused("Expected a fresh click or drag")
        if any(event.get("button", "left") != "left" for event in events):
            raise DispatchRefused("Expected a left-button gesture")
        capture, api, flags = self.capture, self.api, self.flags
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
        if api.GetAsyncKeyState(flags.VK_LBUTTON) & 0x8000:
            raise DispatchRefused("Left button is already held")
        held = False
        gesture["mouseDownSent"] = False
        try:
            for event, point in zip(events, points):
                verify(event["at"])
                api.SetCursorPos(point)
                if verify(event["at"]) != api.GetCursorPos():
                    raise DispatchRefused("Mouse position changed")
                if event["event"] == "down":
                    api.mouse_event(flags.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                    held = True
                    gesture["mouseDownSent"] = True
                elif event["event"] == "up":
                    api.mouse_event(flags.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                    held = False
                time.sleep(0.02)
        finally:
            if held:
                api.mouse_event(flags.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        gesture["executed"] = True
