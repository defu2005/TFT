from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = spec_from_file_location("buy_capture", SCRIPTS / "capture-set19-buy-smoke.py")
capture = module_from_spec(spec)
spec.loader.exec_module(capture)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.foreground = 17
        self.pid = 25
        self.calls = 0
        gui = SimpleNamespace(
            IsWindow=lambda _: True, IsWindowVisible=lambda _: True, IsIconic=lambda _: False,
            GetForegroundWindow=lambda: self.foreground, GetWindowText=lambda _: "TFT",
            GetClientRect=lambda _: (0, 0, 24, 16), ClientToScreen=lambda *_: (10, 20),
            WindowFromPoint=lambda _: 17,
        )
        user = SimpleNamespace(GetDpiForWindow=lambda _: 96, GetAncestor=lambda hwnd, _: hwnd)
        self.window = capture.ClientCapture(
            {"hwnd": 17, "pid": 25, "title": "TFT"},
            {"clientSizePx": [24, 16], "clientOriginPx": [10, 20], "dpiScalePercent": 100},
            gui, SimpleNamespace(GetWindowThreadProcessId=lambda _: (1, self.pid)), user, self.grab,
        )

    def grab(self, *, bbox, all_screens):
        self.calls += 1
        self.assertEqual(bbox, (10, 20, 34, 36))
        self.assertTrue(all_screens)
        return Image.new("RGB", (24, 16), (90, 90, 90))

    def test_same_window_produces_one_image_and_capture_clock(self):
        image, started, captured, tick = self.window.read()
        self.assertEqual((image.size, self.calls), ((24, 16), 1))
        self.assertLessEqual(started, captured)
        self.assertGreater(tick, 0)

    def test_wrong_hwnd_and_pid_are_rejected_before_read(self):
        for field, bad, good in (("foreground", 18, 17), ("pid", 26, 25)):
            with self.subTest(field=field):
                setattr(self, field, bad)
                with self.assertRaisesRegex(ValueError, "window_identity_or_focus_changed"):
                    self.window.read()
                setattr(self, field, good)
        self.assertEqual(self.calls, 0)

    def test_focus_loss_during_grab_discards_image(self):
        def changed_focus(**kwargs):
            image = self.grab(**kwargs)
            self.foreground = 18
            return image

        self.window.grab = changed_focus
        with self.assertRaisesRegex(ValueError, "window_identity_or_focus_changed"):
            self.window.read()
