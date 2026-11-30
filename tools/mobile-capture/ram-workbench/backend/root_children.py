"""Bounded root acceptance adapter for direct children of the installed Lab helper."""

from contextlib import contextmanager
from dataclasses import dataclass
from queue import Empty, Full, Queue
import re
import shlex
import subprocess
from threading import Event, Thread
import time

from app_memory import scoped_device
from mobile_pilot import PilotError

BUFFER_BYTES = 4096
MAX_FRAME = 2 * BUFFER_BYTES + 128
MAX_CHILDREN = 4
ROOT_DIR = "/data/local/tft-lab"
ROOT_BINARY = ROOT_DIR + "/root-child-probe"
FAILURES = {"permission_denied", "read_failed", "unsupported", "process_changed",
            "timeout", "cancelled", "transport_lost"}


@dataclass(frozen=True)
class Child:
    index: int
    pid: int
    address: int


def decode_root_frame(child, token, sequence, line=None, failure=None):
    """Record only actual bytes; selected range is not a complete process inventory."""
    data = b""
    reason = failure or "read_failed"
    if failure is None and isinstance(line, bytes):
        match = re.fullmatch(rb"DATA ([0-3]) ([0-9]{1,3}) ((?:[0-9a-f]{2}){1,4096})", line)
        error = re.fullmatch(rb"ERROR ([0-3]) ([0-9]{1,3}) ([a-z_]+)", line)
        if match and (int(match[1]), int(match[2])) == (child.index, sequence):
            data = bytes.fromhex(match[3].decode("ascii"))
            expected = bytes([(17 * (child.index + 1) + sequence) & 255]) * len(data)
            reason = ("controlled_pattern_mismatch" if data != expected else
                      "completed" if len(data) == BUFFER_BYTES else "partial_read")
        elif error and (int(error[1]), int(error[2])) == (child.index, sequence):
            candidate = error[3].decode("ascii")
            if candidate in FAILURES:
                reason = candidate
    identity = dict(pid=child.pid, name="lab-owned-child", invocation=token,
                    child_index=child.index, execution_uid=0, inventory_complete=False,
                    inventory_kind="registered_buffer_only", reader="controlled_child",
                    controlled_data_verified=reason == "completed",
                    controlled_prefix_verified=reason in {"completed", "partial_read"})
    start, end = f"{child.address:x}", f"{child.address + BUFFER_BYTES:x}"
    region = dict(start=start, end=end, size=BUFFER_BYTES, permissions="rw-p",
                  pathname="[lab-owned-child-buffer]", backing="anonymous", sharing="private",
                  eligible=True, requested_bytes=BUFFER_BYTES, captured_bytes=len(data),
                  status="captured" if len(data) == BUFFER_BYTES else "partial" if data else
                  reason if reason in {"permission_denied", "read_failed", "unsupported", "timeout"}
                  else "not_attempted",
                  reason=None if reason == "completed" else reason,
                  payload_offset=0 if data else None)
    maps = f"{start}-{end} rw-p 00000000 00:00 0 [lab-owned-child-buffer]\n"
    return identity, data, [region], maps, reason, False


class RootChildren:
    def __init__(self, worker, token):
        self.worker, self.token = worker, token
        self.children = []
        self.execution_method = None
        self.selinux_context = None
        self.broken = False
        self.lines = Queue(maxsize=16)
        self.closed = Event()
        self.thread = Thread(target=self._pump, daemon=True)
        self.thread.start()

    @property
    def targets(self):
        return [(child.pid, child.index) for child in self.children]

    def _publish(self, value):
        while not self.closed.is_set():
            try:
                self.lines.put(value, timeout=0.1)
                return
            except Full:
                pass

    def _pump(self):
        try:
            while not self.closed.is_set():
                line = self.worker.stdout.readline(MAX_FRAME + 1)
                if not line or len(line) > MAX_FRAME or not line.endswith(b"\n"):
                    break
                self._publish(line.rstrip(b"\r\n"))
        except OSError:
            pass
        finally:
            self._publish(None)

    def _receive(self, deadline, cancel):
        while not cancel.is_set() and time.monotonic() < deadline:
            try:
                line = self.lines.get(timeout=min(0.05, max(0.001, deadline - time.monotonic())))
                if line is None:
                    return None, "transport_lost"
                return line, None
            except Empty:
                pass
        return None, "cancelled" if cancel.is_set() else "timeout"

    def initialize(self, count, deadline, cancel):
        line, failure = self._receive(deadline, cancel)
        if not failure and line.startswith(b"ROOT_CONTEXT "):
            context = line.removeprefix(b"ROOT_CONTEXT ")
            if context and not re.fullmatch(rb"[A-Za-z0-9_:,.-]{1,160}", context):
                raise PilotError("Root child helper returned an invalid SELinux context.")
            self.selinux_context = context.decode("ascii") or None
            line, failure = self._receive(deadline, cancel)
        if failure or line != f"HELLO {self.token} {count}".encode():
            raise PilotError("Root child helper did not authenticate its session.")
        for index in range(count):
            line, failure = self._receive(deadline, cancel)
            match = re.fullmatch(rb"CHILD ([0-3]) ([1-9][0-9]{0,9}) ([0-9a-f]{1,16}) 4096",
                                 line or b"")
            if failure or not match or int(match[1]) != index:
                raise PilotError("Root child helper returned invalid process identity.")
            pid, address = int(match[2]), int(match[3], 16)
            if (pid > 4194304 or pid in {child.pid for child in self.children}
                    or not 0 < address <= 2**64 - BUFFER_BYTES or address % BUFFER_BYTES):
                raise PilotError("Root child helper returned invalid range identity.")
            self.children.append(Child(index, pid, address))
        line, failure = self._receive(deadline, cancel)
        if failure or line != b"READY":
            raise PilotError("Root child helper did not complete initialization.")

    def capture(self, index, sequence, deadline, cancel):
        child = self.children[index]
        failure = ("cancelled" if cancel.is_set() else "timeout" if time.monotonic() >= deadline
                   else "transport_lost" if self.broken else None)
        line = None
        if failure is None:
            try:
                self.worker.stdin.write(f"SNAP {index} {sequence}\n".encode())
                self.worker.stdin.flush()
                line, failure = self._receive(deadline, cancel)
            except (OSError, ValueError):
                failure = "transport_lost"
            if failure:
                self.broken = True  # Do not consume a late response as the next capture.
        result = decode_root_frame(child, self.token, sequence, line, failure)
        if self.execution_method:
            result[0].update(execution_method=self.execution_method, selinux_context=self.selinux_context)
        if not failure and result[4] == "read_failed":
            if line != f"ERROR {index} {sequence} read_failed".encode():
                self.broken = True
        return result

    def close(self):
        self.closed.set()
        try:
            if not self.broken and self.worker.poll() is None:
                self.worker.stdin.write(b"QUIT\n")
                self.worker.stdin.flush()
        except (OSError, ValueError):
            pass
        finally:
            try:
                self.worker.stdin.close()
            except OSError:
                pass
        try:
            self.worker.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.worker.kill()
            self.worker.wait(timeout=2)
        self.thread.join(timeout=0.5)
        self.worker.stdout.close()


@contextmanager
def prepare_root_children(pilot, digest, token, config, cancel):
    """Use only a preinstalled, root-owned helper pinned by the operator's SHA-256."""
    count = config["child_count"]
    if (not re.fullmatch(r"[0-9a-f]{64}", digest or "")
            or not re.fullmatch(r"[0-9a-f]{32}", token)
            or type(count) is not int or not 1 <= count <= MAX_CHILDREN):
        raise PilotError("Invalid root child helper configuration.")
    if cancel.is_set():
        raise PilotError("Root child capture cancelled before start.")
    device = scoped_device(pilot, config["device_id"])
    if device.command("shell", "uname", "-m", timeout=5) != "aarch64":
        raise PilotError("Root child helper requires Android ARM64.")
    # All interpolated values are validated constants, a digest, nonce or child count.
    # No API-supplied command, path, package, PID or address is accepted.
    command = (
        "set -e; [ \"$(id -u)\" = 0 ]; "
        "[ ! -L /data/local ]; [ ! -L " + ROOT_DIR + " ]; "
        "case \"$(stat -c '%u:%a' /data/local)\" in "
        "0:700|0:710|0:711|0:750|0:751|0:755) ;; *) exit 77;; esac; "
        "[ -d " + ROOT_DIR + " ]; "
        "[ \"$(stat -c '%u:%a' " + ROOT_DIR + ")\" = 0:700 ]; "
        "[ -f " + ROOT_BINARY + " ]; [ ! -L " + ROOT_BINARY + " ]; "
        "case \"$(stat -c '%u:%a' " + ROOT_BINARY + ")\" in 0:500|0:700) ;; *) exit 77;; esac; "
        "actual=$(sha256sum " + ROOT_BINARY + "); "
        "[ \"${actual%% *}\" = " + digest + " ]; "
        "printf 'ROOT_CONTEXT %s\\n' \"$(id -Z 2>/dev/null || true)\"; "
        "exec " + ROOT_BINARY + " --session " + token + " " + str(count)
    )
    shell = "sh" if device.adb_uid == 0 else "su"
    try:
        worker = subprocess.Popen([device.adb, *device.selector, "shell", "-T", shell,
                                   "-c", shlex.quote(command)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, bufsize=0)
    except OSError as exc:
        raise PilotError("Cannot start the installed root child helper.") from exc
    session = RootChildren(worker, token)
    session.execution_method = "adb" if device.adb_uid == 0 else "su"
    session.model = device.model
    try:
        session.initialize(count, time.monotonic() + 10, cancel)
        yield session
    finally:
        session.close()
