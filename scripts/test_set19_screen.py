import unittest

from PIL import Image

from capture_set19_screen import capture_frame


class Set19ScreenTests(unittest.TestCase):
    def test_capture_records_start_and_finish_and_retains_an_exact_size_frame(self):
        frame = Image.new("RGB", (16, 12))
        ticks = iter((900, 907))
        observed, timing, reason = capture_frame(lambda: frame, (16, 12), lambda: next(ticks))
        self.assertIs(observed, frame)
        self.assertEqual(timing, {"captureStartedAtMs": 900, "capturedAtMs": 907})
        self.assertIsNone(reason)

    def test_lost_display_or_changed_size_is_closed(self):
        def disconnected():
            raise OSError("display lost")
        for grab, reason in ((disconnected, "capture_unavailable"),
                             (lambda: Image.new("RGB", (17, 12)), "capture_size_changed")):
            with self.subTest(reason=reason):
                observed, _, failure = capture_frame(grab, (16, 12), lambda: 900)
                self.assertIsNone(observed)
                self.assertEqual(failure, reason)


if __name__ == "__main__":
    unittest.main()
