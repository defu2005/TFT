"""Windows integration test for client capture with a real local HWND."""
import importlib.util
import os
from pathlib import Path
import unittest


@unittest.skipUnless(os.name == "nt", "Windows GDI capture required")
class CaptureTests(unittest.TestCase):
    def test_pinned_capture_does_not_switch_to_another_window(self):
        import tkinter as tk
        import win32gui
        from uuid import uuid4
        spec = importlib.util.spec_from_file_location("hud_reader", Path(__file__).with_name("hud-reader.py"))
        reader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reader)
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.title("TFT Coach capture fixture")
        game = tk.Toplevel(root)
        title = f"Capture fixture {uuid4()}"
        game.title(title)
        game.geometry("192x108")
        game.configure(background="#123456")
        root.update()
        hwnd = win32gui.FindWindow(None, title)
        capture = reader.WindowCapture("window", hwnd)
        frame = capture.read()
        self.assertEqual(frame.size, (192,108))
        self.assertEqual(frame.getpixel((96,54)), (18,52,86))
        game.withdraw()
        root.update()
        self.assertIsNone(capture.read())
        game.deiconify()
        root.update()
        self.assertIsNotNone(capture.read())
        game.destroy()
        root.update()
        self.assertIsNone(capture.read())
        self.assertTrue(capture.lost)
        self.assertIsNone(capture.read())
