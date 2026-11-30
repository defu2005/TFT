"""Exercise the real local process transport; no device or live debugger required."""
from pathlib import Path
import subprocess
import sys
import time
from threading import Event, Timer
import unittest
from unittest.mock import patch

from offline_evidence import MAX_REPORT, MAX_TOOL_STDERR, run_tool


class ToolTransportTests(unittest.TestCase):
    def run_python(self, program):
        return run_tool(Path(sys.executable), "-c", program)

    def test_stdout_and_stderr_are_drained(self):
        self.assertEqual(self.run_python("import sys; sys.stderr.write('e'*32000); print('ok')"), "ok\n")

    def test_exact_stdout_cap(self):
        self.assertEqual(len(self.run_python(f"import sys; sys.stdout.write('a'*{MAX_REPORT})")), MAX_REPORT)

    def test_stdout_overflow_stops_running_child(self):
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, "exceeded stdout/stderr"):
            self.run_python(f"import sys,time; sys.stdout.write('a'*{MAX_REPORT+1}); sys.stdout.flush(); time.sleep(10)")
        self.assertLess(time.monotonic() - start, 5)

    def test_stderr_overflow_stops_running_child(self):
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, "exceeded stdout/stderr"):
            self.run_python(f"import sys,time; sys.stderr.write('a'*{MAX_TOOL_STDERR+1}); sys.stderr.flush(); time.sleep(10)")
        self.assertLess(time.monotonic() - start, 5)

    def test_timeout(self):
        start = time.monotonic()
        with patch("offline_evidence.TOOL_TIMEOUT", 0.2), self.assertRaises(subprocess.TimeoutExpired):
            self.run_python("import time; time.sleep(10)")
        self.assertLess(time.monotonic() - start, 5)

    def test_cancel_stops_tool(self):
        cancel = Event()
        timer = Timer(.2, cancel.set)
        timer.start()
        start = time.monotonic()
        try:
            with self.assertRaises(InterruptedError):
                run_tool(Path(sys.executable), "-c", "import time; time.sleep(10)", cancel=cancel)
        finally:
            timer.cancel()
        self.assertLess(time.monotonic() - start, 5)

    def test_nonzero_exit_and_stderr(self):
        with self.assertRaisesRegex(ValueError, r"Tool failed \(7\): failed"):
            self.run_python("import sys; sys.stderr.write('failed'); sys.exit(7)")

    def test_invalid_utf8_rejected(self):
        with self.assertRaises(UnicodeDecodeError):
            self.run_python("import sys; sys.stdout.buffer.write(bytes([255]))")


if __name__ == "__main__":
    unittest.main()
