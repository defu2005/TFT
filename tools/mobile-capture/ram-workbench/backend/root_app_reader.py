"""Root capture for individually pinned, operator-owned Android applications."""
import re
import shlex
import subprocess

from app_memory import scoped_device
from debug_reader import EXIT_REASONS, STREAM_METADATA_LIMIT
from mobile_pilot import PilotError
from owned_reader import receive_stream
from process_maps import processes


PACKAGE_PIN = re.compile(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+)=([a-f0-9]{64})")
APK_PATH = re.compile(r"package:(/data/app/[A-Za-z0-9_./=+~-]+/base\.apk)")
BINARY = "/data/local/tft-lab/root-app-reader"


def package_pins(entries):
    pins = {}
    for entry in entries:
        match = PACKAGE_PIN.fullmatch(entry)
        if not match or len(match[1]) > 255 or match[1] in pins:
            raise ValueError("Each root package needs one distinct package=SHA256 pin.")
        pins[match[1]] = match[2]
    return pins


class RootAppReader:
    def __init__(self, pilot, device_id, package, pins, binary_digest):
        if package not in pins or not binary_digest:
            raise ValueError("Package chưa được ghim SHA-256 cho Root App Reader.")
        self.device = scoped_device(pilot, device_id)
        self.package = package
        self.failures = {}
        if self.device.adb_uid != 0:
            raise PilotError("Root App Reader cần ADB UID 0 đã được người vận hành cấp.")
        if self.device.command("shell", "uname", "-m", timeout=3) != "aarch64":
            raise PilotError("Root App Reader cần Android ARM64.")
        self.context = self.device.command("shell", "id", "-Z", timeout=3)
        if not re.fullmatch(r"[A-Za-z0-9_:,.-]{1,160}", self.context):
            raise PilotError("Không xác minh được SELinux context của Root App Reader.")
        listing = self.device.command("shell", "cmd", "package", "list", "packages", "-U",
                                      "--user", "0", package, timeout=4)
        match = next((m for row in listing.splitlines()
                      if (m := re.fullmatch(r"package:" + re.escape(package) + r" uid:([0-9]+)", row))), None)
        if not match or not 10000 <= int(match[1]) <= 19999:
            raise PilotError("Không xác minh được UID ứng dụng Android user 0.")
        self.uid = int(match[1])
        unique = self.device.command("shell", "cmd", "package", "list", "packages", "-U",
                                     "--user", "0", "--uid", self.uid, timeout=4)
        if unique != match[0]:
            raise PilotError("Root App Reader yêu cầu một package duy nhất cho UID đích.")
        listing = self.device.command("shell", "pm", "path", "--user", "0", package, timeout=4)
        apk = APK_PATH.fullmatch(listing)
        if not apk:
            raise PilotError("Root App Reader cần một APK base ghim digest, không có split.")
        self.apk_digest = pins[package]
        prefix = (
            '[ "$(id -u)" = 0 ] && [ "$(id -Z)" = "$1" ] && '
            '[ ! -L /data/local ] && [ ! -L /data/local/tft-lab ] && '
            'case "$(stat -c "%u:%a" /data/local)" in 0:700|0:710|0:711|0:750|0:751|0:755) true;; *) false;; esac && '
            '[ "$(stat -c "%u:%a" /data/local/tft-lab)" = 0:700 ] && '
            '[ -f "$2" ] && [ ! -L "$2" ] && '
            'case "$(stat -c "%u:%a" "$2")" in 0:500|0:700) true;; *) false;; esac && '
            '[ "$(pm path --user 0 "$6")" = "package:$4" ] && '
            '[ "$(cmd package list packages -U --user 0 --uid "$7")" = "package:$6 uid:$7" ] && '
            'helper=$(sha256sum "$2") && [ "${helper%% *}" = "$3" ] && '
            'apk=$(sha256sum "$4") && [ "${apk%% *}" = "$5" ] || exit 77; '
            'binary=$2; shift 7; exec "$binary" "$@"'
        )
        self.command = ("sh", "-c", shlex.quote(prefix), "sh", self.context, BINARY,
                        binary_digest, shlex.quote(apk[1]), self.apk_digest, self.package, str(self.uid))
        try:
            version = self.device.command("shell", "-T", *self.command, "--check", timeout=5)
        except PilotError as exc:
            raise PilotError("Không xác minh được helper root, APK ghim SHA-256 hoặc danh tính thực thi.") from exc
        if version != "root-app-reader-v1":
            raise PilotError("Root App Reader helper/version could not be verified.")

    def targets(self):
        rows = processes(self.device)
        return [row for row in rows if row["name"] == self.package or row["name"].startswith(self.package + ":")]

    def _command(self, pid, operation, *args):
        return (*self.command, str(self.uid), operation, str(pid), self.package, *map(str, args))

    def probe(self, pid, expected_ticks=None):
        try:
            ticks = self.device.command("shell", "-T", *self._command(pid, "--identify"), timeout=5)
            if not ticks.isascii() or not ticks.isdecimal() or not 0 < int(ticks) < 2**64:
                return None, "target_unverified"
            if expected_ticks is not None and int(ticks) != expected_ticks:
                return None, "process_changed"
            result = subprocess.run([self.device.adb, *self.device.selector, "shell", "-T",
                                     *self._command(pid, "--probe", ticks)],
                                    capture_output=True, timeout=6)
        except (PilotError, OSError):
            return None, "target_unverified"
        except subprocess.TimeoutExpired:
            return None, "timeout"
        if result.returncode == 0 and result.stdout.strip() == b"readable":
            return int(ticks), "readable"
        if result.returncode not in EXIT_REASONS:
            try:
                if self.device.command("get-state", timeout=2) != "device":
                    return None, "transport_lost"
            except PilotError:
                return None, "transport_lost"
        return None, EXIT_REASONS.get(result.returncode, "read_failed")

    def capture(self, pid, ticks, snapshot_id, deadline, cancel, progress, budget):
        return receive_stream(self.device, self._command(pid, "--capture", ticks, snapshot_id, budget),
                              deadline, cancel, progress, STREAM_METADATA_LIMIT + 3 * budget, EXIT_REASONS)
