"""Start the local scrcpy window for the USB device selected by the Lab."""
import os
from pathlib import Path
import shutil
import subprocess

from mobile_pilot import Pilot, PilotError

TITLE = "K40-Home"
PHONE_ACTIONS = {
    "power": ("input", "keyevent", "KEYCODE_POWER"),
    "power-menu": ("input", "keyevent", "--longpress", "KEYCODE_POWER"),
    "wake": ("input", "keyevent", "KEYCODE_WAKEUP"),
    "volume-up": ("input", "keyevent", "KEYCODE_VOLUME_UP"),
    "volume-down": ("input", "keyevent", "KEYCODE_VOLUME_DOWN"),
    "volume-mute": ("input", "keyevent", "KEYCODE_VOLUME_MUTE"),
    "home": ("input", "keyevent", "KEYCODE_HOME"),
    "back": ("input", "keyevent", "KEYCODE_BACK"),
    "recent": ("input", "keyevent", "KEYCODE_APP_SWITCH"),
    "notifications": ("cmd", "statusbar", "expand-notifications"),
    "quick-settings": ("cmd", "statusbar", "expand-settings"),
}


def send_phone_action(pilot, action):
    if not isinstance(action, str) or action not in PHONE_ACTIONS:
        raise ValueError("Nút điều khiển không được hỗ trợ.")
    # Resolve through USB, then send only to that device serial.
    serial = pilot.command("get-serialno", timeout=5)
    if not serial:
        raise PilotError("Không tìm thấy điện thoại qua USB.")
    device = Pilot(pilot.adb, pilot.model, ("-s", serial))
    device.check_device()
    device.command("shell", *PHONE_ACTIONS[action], timeout=5)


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

        pilot.check_device()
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
        if pilot.model == "ares":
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
