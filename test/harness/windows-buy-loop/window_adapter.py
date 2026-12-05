"""Bounded input and client-region capture for an explicitly selected Windows window."""

import ctypes
import sys
from ctypes import wintypes


class WindowLost(Exception):
    """Window identity, geometry, visibility or focus changed."""


class InputUncertain(Exception):
    """Windows did not accept the complete input operation."""


class MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class InputData(ctypes.Union):
    _fields_ = [("mouse", MouseInput)]


class Input(ctypes.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("kind", wintypes.DWORD), ("data", InputData)]


class WindowsWindow:
    def __init__(self, config):
        if sys.platform != "win32":
            raise WindowLost("windows_required")
        import win32api
        import win32con
        import win32gui
        import win32process
        import win32ui
        from PIL import Image, ImageGrab, ImageStat

        self.gui = win32gui
        self.process = win32process
        self.ui = win32ui
        self.image, self.stat = Image, ImageStat
        self.grab = ImageGrab.grab
        self.backend = config.get("capture", "window")
        self.hwnd = config["hwnd"]
        self.pid = config["pid"]
        self.title = config["title"]
        self.size = tuple(config["clientSize"])
        self.point = tuple(config["slotCenter"])
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.SetThreadDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        self.user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        if not self.user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)):
            raise WindowLost("dpi_context_failed")
        self.user.PrintWindow.argtypes = (wintypes.HWND, wintypes.HDC, wintypes.UINT)
        self.user.PrintWindow.restype = wintypes.BOOL
        self.user.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int)
        self.user.SendInput.restype = wintypes.UINT
        self.user.GetSystemMetrics.argtypes = (ctypes.c_int,)
        self.user.GetSystemMetrics.restype = ctypes.c_int
        self.user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
        self.user.GetAncestor.restype = wintypes.HWND
        handle = win32api.OpenProcess(win32con.SYNCHRONIZE, False, self.pid)
        # Hold a process handle so a recycled PID cannot satisfy this case.
        self.handle = handle
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        self.kernel.WaitForSingleObject.restype = wintypes.DWORD
        self.bounds = None
        self.focus_lost = False
        callback_type = ctypes.WINFUNCTYPE(
            None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
            wintypes.LONG, wintypes.DWORD, wintypes.DWORD,
        )
        self.user.SetWinEventHook.argtypes = (
            wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, callback_type,
            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        )
        self.user.SetWinEventHook.restype = wintypes.HANDLE
        self.user.UnhookWinEvent.argtypes = (wintypes.HANDLE,)
        self.user.UnhookWinEvent.restype = wintypes.BOOL

        def foreground_changed(_hook, _event, hwnd, *_):
            if hwnd != self.hwnd:
                self.focus_lost = True

        self.foreground_callback = callback_type(foreground_changed)
        self.hook = self.user.SetWinEventHook(3, 3, None, self.foreground_callback, 0, 0, 0)
        if not self.hook:
            self.handle.Close()
            raise WindowLost("foreground_watch_failed")

    def close(self):
        self.user.UnhookWinEvent(self.hook)
        self.handle.Close()

    def check(self):
        try:
            self.gui.PumpWaitingMessages()
            if (self.focus_lost or self.kernel.WaitForSingleObject(int(self.handle), 0) != 258
                    or not self.gui.IsWindow(self.hwnd) or not self.gui.IsWindowVisible(self.hwnd)
                    or self.gui.IsIconic(self.hwnd) or self.gui.GetForegroundWindow() != self.hwnd
                    or self.process.GetWindowThreadProcessId(self.hwnd)[1] != self.pid
                    or self.gui.GetWindowText(self.hwnd) != self.title):
                raise WindowLost("window_identity_or_focus_changed")
            _, _, width, height = self.gui.GetClientRect(self.hwnd)
            if (width, height) != self.size:
                raise WindowLost("client_size_changed")
            x, y = self.gui.ClientToScreen(self.hwnd, (0, 0))
            bounds = (x, y, x + width, y + height)
            if self.bounds is not None and bounds != self.bounds:
                raise WindowLost("client_moved")
            self.bounds = bounds
            return bounds
        except WindowLost:
            raise
        except Exception as exc:
            raise WindowLost("window_query_failed") from exc

    def capture(self):
        bounds = self.check()
        if self.backend == "window":
            image = self.capture_client()
        else:
            left, top, right, bottom = bounds
            for point in ((left, top), (right - 1, top), (left, bottom - 1),
                          (right - 1, bottom - 1), ((left + right) // 2, (top + bottom) // 2)):
                if self.user.GetAncestor(self.gui.WindowFromPoint(point), 2) != self.hwnd:
                    raise WindowLost("capture_region_occluded")
            image = self.grab(bbox=bounds, all_screens=True)
        self.check()
        if image.size != self.size:
            raise WindowLost("capture_size_changed")
        if self.stat.Stat(image.convert("L")).mean[0] < 8:
            raise WindowLost("black_capture_frame")
        return image

    def capture_client(self):
        # Same client-only PrintWindow capture as #49, with the selected HWND.
        width, height = self.size
        dc = self.gui.GetDC(self.hwnd)
        source = target = bitmap = previous = None
        try:
            source = self.ui.CreateDCFromHandle(dc)
            target = source.CreateCompatibleDC()
            bitmap = self.ui.CreateBitmap()
            bitmap.CreateCompatibleBitmap(source, width, height)
            previous = target.SelectObject(bitmap)
            if not self.user.PrintWindow(self.hwnd, target.GetSafeHdc(), 3):
                raise WindowLost("capture_unavailable")
            return self.image.frombytes("RGB", self.size, bitmap.GetBitmapBits(True), "raw", "BGRX", 0, 1)
        finally:
            if previous is not None:
                target.SelectObject(previous)
            if target is not None:
                target.DeleteDC()
            if bitmap is not None:
                self.gui.DeleteObject(bitmap.GetHandle())
            if source is not None:
                source.Detach()
            self.gui.ReleaseDC(self.hwnd, dc)

    def buy(self, verify_pending, check_deadline):
        verify_pending()
        x, y, _, _ = self.check()
        point = (x + self.point[0], y + self.point[1])
        if self.user.GetAncestor(self.gui.WindowFromPoint(point), 2) != self.hwnd:
            raise WindowLost("pointer_target_mismatch")
        left, top, width, height = (self.user.GetSystemMetrics(metric) for metric in (76, 77, 78, 79))
        dx, dy = point[0] - left, point[1] - top
        if not 0 <= dx < width or not 0 <= dy < height:
            raise WindowLost("pointer_outside_virtual_desktop")
        operations = (Input * 3)()
        # Move to the centre of the target pixel in Win32's absolute coordinate space.
        operations[0].mouse.dx = (dx * 65536 + 32768) // width
        operations[0].mouse.dy = (dy * 65536 + 32768) // height
        operations[0].mouse.dwFlags = 0x8000 | 0x4000 | 0x0001
        operations[1].mouse.dwFlags = 0x0002
        operations[2].mouse.dwFlags = 0x0004
        self.check()
        if self.user.GetAncestor(self.gui.WindowFromPoint(point), 2) != self.hwnd:
            raise WindowLost("pointer_target_mismatch")
        check_deadline()
        count = self.user.SendInput(len(operations), operations, ctypes.sizeof(Input))
        if count != len(operations):
            raise InputUncertain("windows_input_incomplete")
