"""Record visible Android screen output as a local session artifact."""
from datetime import datetime, timezone
import math
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from threading import Event, Thread

from mobile_pilot import PilotError


WINDOWS_INTERRUPT = """
import ctypes
import sys

console = ctypes.WinDLL("kernel32", use_last_error=True)
console.FreeConsole()
if not console.AttachConsole(int(sys.argv[1])):
    raise ctypes.WinError(ctypes.get_last_error())
if not console.SetConsoleCtrlHandler(None, True):
    raise ctypes.WinError(ctypes.get_last_error())
if not console.GenerateConsoleCtrlEvent(0, 0):
    raise ctypes.WinError(ctypes.get_last_error())
"""


def timestamp():
    return datetime.now(timezone.utc).astimezone().isoformat()


class ScreenRecording:
    def __init__(self, executable, device, folder, duration):
        scrcpy = shutil.which(executable)
        adb = shutil.which(device.adb)
        if not scrcpy or not adb:
            raise PilotError("Không tìm thấy scrcpy hoặc ADB để quay màn hình.")
        serial = device.command("get-serialno", timeout=4)
        if not serial or serial.isspace() or len(serial.split()) != 1:
            raise PilotError("Không xác minh được thiết bị để quay màn hình.")

        self.video = folder / "screen.mkv"
        self.log = folder / "screen-recording.log"
        self.started_at = None
        self.finished_at = None
        self.completed = False
        self.ready = Event()
        startup = {}
        if os.name == "nt":
            info = subprocess.STARTUPINFO()
            info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            info.wShowWindow = subprocess.SW_HIDE
            # An isolated console lets us interrupt only this recorder.
            startup = dict(creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=info)
        with self.log.open("wb"):
            pass
        self.process = subprocess.Popen(
            [scrcpy, "--serial", serial, "--no-playback", "--no-control", "--no-audio",
             "--max-size=1280", "--max-fps=30", "--video-bit-rate=2M",
             f"--time-limit={math.ceil(duration) + 10}", f"--record={self.video}"],
            cwd=Path(scrcpy).parent, env={**os.environ, "ADB": adb},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **startup,
        )
        self.monitor = Thread(target=self._monitor, daemon=True)
        self.monitor.start()

    def _monitor(self):
        try:
            with self.process.stdout as lines, self.log.open("ab") as log:
                for line in lines:
                    if b"Recording started" in line:
                        self.started_at = timestamp()
                        self.ready.set()
                    elif b"Recording complete" in line:
                        self.finished_at = timestamp()
                        self.completed = True
                    log.write(line)
        finally:
            if self.started_at and not self.finished_at:
                self.finished_at = timestamp()
            self.ready.set()

    def finish(self):
        interrupted = False
        if self.process.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run([sys.executable, "-B", "-c", WINDOWS_INTERRUPT, str(self.process.pid)],
                                   check=True, timeout=3, capture_output=True,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    self.process.send_signal(signal.SIGINT)
                self.process.wait(timeout=5)
            except (OSError, subprocess.SubprocessError):
                interrupted = True
                if self.process.poll() is None:
                    self.process.kill()
                    self.process.wait(timeout=3)
        self.monitor.join(timeout=2)
        size = self.video.stat().st_size if self.video.is_file() else 0
        status = "completed" if self.completed and size and not interrupted else "failed"
        return dict(status=status, file=self.video.name if size else None, bytes=size,
                    started_at=self.started_at, finished_at=self.finished_at, log=self.log.name)
