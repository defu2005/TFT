"""Root capture for individually pinned, operator-owned Android applications."""
import hashlib
from pathlib import PurePosixPath
import re
import shlex
import subprocess

from app_memory import scoped_device
from debug_reader import EXIT_REASONS, STREAM_METADATA_LIMIT
from mobile_pilot import PilotError
from owned_reader import receive_stream


PACKAGE_PIN = re.compile(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+)=([a-f0-9]{64})(.*)")
APK_PATH = re.compile(r"package:(/data/app/[A-Za-z0-9_./=+~-]+/(?:base|split_[A-Za-z0-9_.-]+)\.apk)")
SPLIT_PIN = re.compile(r"(split_[A-Za-z0-9_.-]+\.apk):([a-f0-9]{64})")
BINARY = "/data/local/tft-lab/root-app-reader"


def package_pins(entries):
    pins = {}
    for entry in entries:
        match = PACKAGE_PIN.fullmatch(entry)
        if not match or len(match[1]) > 255 or match[1] in pins:
            raise ValueError("Each root package needs one distinct package=SHA256 pin.")
        files = apk_pins(match[2] + match[3])
        pins[match[1]] = match[2] if len(files) == 1 else match[2] + match[3]
    return pins


def apk_pins(pin):
    base, *splits = pin.split(",")
    if not re.fullmatch(r"[a-f0-9]{64}", base) or len(splits) > 31:
        raise ValueError("Invalid base APK pin or split count.")
    files = {"base.apk": base}
    for entry in splits:
        match = SPLIT_PIN.fullmatch(entry)
        if not match or match[1] in files:
            raise ValueError("Each split needs one distinct split_name.apk:SHA256 pin.")
        files[match[1]] = match[2]
    return files


def installed_apks(listing, pinned):
    paths = []
    for row in listing.splitlines():
        match = APK_PATH.fullmatch(row)
        if not match or ".." in PurePosixPath(match[1]).parts:
            raise PilotError("Package Manager returned an unsupported APK path.")
        paths.append(PurePosixPath(match[1]))
    if (len(paths) != len(pinned) or {path.name for path in paths} != pinned.keys()
            or len({path.parent for path in paths}) != 1):
        raise PilotError("Tập base và split APK đã cài không khớp danh sách SHA-256 được duyệt.")
    return paths


class RootAppReader:
    def __init__(self, pilot, device_id, package, pins, binary_digest, *, registered_uid=None):
        if package not in pins or not binary_digest:
            raise ValueError("Package chưa được ghim SHA-256 cho Root App Reader.")
        self.device = scoped_device(pilot, device_id)
        self.package = package
        self.failures = {}
        self.inventories = {}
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
        if registered_uid is not None and self.uid != registered_uid:
            raise PilotError("UID ứng dụng đã đổi, hãy xác minh và đăng ký lại.")
        unique = self.device.command("shell", "cmd", "package", "list", "packages", "-U",
                                     "--user", "0", "--uid", self.uid, timeout=4)
        if unique != match[0]:
            raise PilotError("Root App Reader yêu cầu một package duy nhất cho UID đích.")
        listing = self.device.command("shell", "-T", "pm", "path", "--user", "0", package, timeout=4)
        pinned = apk_pins(pins[package])
        paths = installed_apks(listing, pinned)
        listing_digest = hashlib.sha256("\n".join(listing.splitlines()).encode("ascii")).hexdigest()
        self.apk_digest = (pinned["base.apk"] if len(pinned) == 1 else hashlib.sha256(
            "\n".join(f"{name}:{digest}" for name, digest in sorted(pinned.items())).encode("ascii")).hexdigest())
        prefix = (
            '[ "$(id -u)" = 0 ] && [ "$(id -Z)" = "$1" ] && '
            '[ ! -L /data/local ] && [ ! -L /data/local/tft-lab ] && '
            'case "$(stat -c "%u:%a" /data/local)" in 0:700|0:710|0:711|0:750|0:751|0:755) true;; *) false;; esac && '
            '[ "$(stat -c "%u:%a" /data/local/tft-lab)" = 0:700 ] && '
            '[ -f "$2" ] && [ ! -L "$2" ] && '
            'case "$(stat -c "%u:%a" "$2")" in 0:500|0:700) true;; *) false;; esac && '
            'paths=$(printf "%s" "$(pm path --user 0 "$5")" | sha256sum) && [ "${paths%% *}" = "$4" ] && '
            '[ "$(cmd package list packages -U --user 0 --uid "$6")" = "package:$5 uid:$6" ] && '
            'helper=$(sha256sum "$2") && [ "${helper%% *}" = "$3" ] || exit 77; '
            'binary=$2; count=$7; shift 7; '
            'while [ "$count" -gt 0 ]; do '
            'apk=$(sha256sum "$1") && [ "${apk%% *}" = "$2" ] || exit 77; '
            'shift 2; count=$((count - 1)); done; exec "$binary" "$@"'
        )
        self.command = ("sh", "-c", shlex.quote(prefix), "sh", self.context, BINARY,
                        binary_digest, listing_digest, self.package, str(self.uid), str(len(paths)),
                        *(value for path in paths for value in (shlex.quote(str(path)), pinned[path.name])))
        try:
            version = self.device.command("shell", "-T", *self.command, "--check", timeout=5)
        except PilotError as exc:
            raise PilotError("Không xác minh được SHA-256 helper root-app-reader-v3, bộ APK hoặc danh tính thực thi.") from exc
        if version in {"root-app-reader-v1", "root-app-reader-v2"}:
            raise PilotError(f"Root App Reader cần root-app-reader-v3. Phiên bản trên thiết bị: {version}.")
        if version != "root-app-reader-v3":
            raise PilotError("Không xác minh được giao thức helper root-app-reader-v3.")
        self.version = version

    def targets(self):
        listing = self.device.command("shell", "ps", "-A", "-o", "PID,UID,NAME", timeout=5)
        targets = []
        for line in listing.splitlines():
            row = re.fullmatch(r"\s*([1-9][0-9]{0,9})\s+([0-9]{1,10})\s+(\S+)\s*", line)
            if row and (row[3] == self.package or row[3].startswith(self.package + ":")):
                targets.append(dict(pid=int(row[1]), uid=int(row[2]), name=row[3],
                                    role="main" if row[3] == self.package else "secondary"))
        return targets

    def _command(self, pid, operation, *args):
        return (*self.command, str(self.uid), operation, str(pid), self.package, *map(str, args))

    def probe(self, pid, expected_ticks=None):
        self.inventories.pop(pid, None)
        ticks = None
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
            if ticks is None:
                return None, "target_unverified"
            try:
                current = self.device.command("shell", "-T", *self._command(pid, "--identify"), timeout=5)
            except PilotError:
                return None, "target_unverified"
            return (int(ticks), "timeout") if current == ticks else (None, "process_changed")
        if result.returncode == 0:
            metadata = re.fullmatch(rb"readable ([0-9]{1,5}) ([0-9]{1,20}) ([0-9]{1,20})", result.stdout.strip())
            if metadata:
                count, mapped, readable = map(int, metadata.groups())
                if not 0 < count <= 12000 or not 0 <= readable <= mapped < 2**64:
                    return int(ticks), "read_failed"
                self.inventories[pid] = dict(mappings=count, mapped_bytes=mapped, readable_bytes=readable)
                return int(ticks), "readable"
            return int(ticks), "read_failed"
        if result.returncode in {77, 78}:
            # An explicit denial or unsupported reader is terminal, not advisory.
            return None, EXIT_REASONS[result.returncode]
        if result.returncode in {74, 76}:
            # Only inconclusive probe results may be advisory for an authorized target.
            # Reconfirm process identity before any subsequent capture.
            try:
                current = self.device.command("shell", "-T", *self._command(pid, "--identify"), timeout=5)
            except PilotError:
                return None, "target_unverified"
            if current != ticks:
                return None, "process_changed"
            return int(ticks), EXIT_REASONS.get(result.returncode, "read_failed")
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

    def capture_to(self, pid, ticks, snapshot_id, deadline, cancel, wire, budget, progress):
        wire.touch()
        if self.version != "root-app-reader-v3":
            return "unsupported"
        _, reason = receive_stream(self.device, self._command(pid, "--capture-full", ticks, snapshot_id, budget),
                                   deadline, cancel, progress, STREAM_METADATA_LIMIT + 3 * budget,
                                   EXIT_REASONS, spool_path=wire)
        return reason
