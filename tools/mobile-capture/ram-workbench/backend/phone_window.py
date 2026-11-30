"""Start the local scrcpy window for the USB device selected by the Lab."""
import os
from pathlib import Path
import shutil
import subprocess

from mobile_pilot import PilotError

TITLE = "RAM Snapshot Lab — Android"


def default_scrcpy(local: Path):
    portable = local / "Programs/tft-mobile-capture"
    matches = sorted(portable.glob("scrcpy-*/scrcpy-*/scrcpy.exe"), reverse=True)
    return str(matches[0]) if matches else "scrcpy"


class PhoneWindow:
    def __init__(self, executable, log_path):
        self.executable = executable
        self.log_path = log_path
        self.process = None

    def connect(self, pilot):
        if self.process is not None and self.process.poll() is None:
            return {"title": TITLE, "already_open": True}

        model = pilot.check_device()
        serial = pilot.command("get-serialno")
        executable = shutil.which(self.executable)
        adb = shutil.which(pilot.adb)
        if executable is None or adb is None:
            raise PilotError("Không tìm thấy scrcpy hoặc ADB. Xem cách khai báo đường dẫn trong README.")
        command = [
            executable, "--serial", serial, "--display-id=0", "--no-audio",
            "--hwdec=disabled", "--render-driver=software",
            "--video-encoder=c2.android.avc.encoder", "--max-size=1280", "--max-fps=30",
            "--window-title", TITLE,
        ]
        if model == "ares":
            command.append("--turn-screen-off")

        try:
            with self.log_path.open("wb") as log:
                self.process = subprocess.Popen(
                    command, cwd=Path(executable).parent, env={**os.environ, "ADB": adb},
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                return {"title": TITLE, "already_open": False}
        except OSError as exc:
            raise PilotError("Không mở được scrcpy trên laptop.") from exc
        raise PilotError("scrcpy đã thoát khi mở kết nối. Kiểm tra USB và log scrcpy của Lab.")
