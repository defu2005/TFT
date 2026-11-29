"""Receive framed bytes from the project-owned Android fixture."""
from contextlib import contextmanager
import re
import subprocess
from tempfile import TemporaryFile
import time

from mobile_pilot import Pilot, PilotError
from process_maps import MAP_ROW

STREAM_LIMIT = 1024 * 1024


@contextmanager
def prepare(pilot, binary, token, cancel):
    if not binary.is_file():
        raise PilotError("Thiếu permission-probe-arm64 V2. Xem hướng dẫn build.")
    serial = pilot.command("get-serialno", timeout=5)
    scoped = Pilot(pilot.adb, pilot.model, ("-s", serial))
    if (scoped.command("shell", "getprop", "ro.product.device", timeout=5) != pilot.model
            or scoped.command("shell", "id", "-u", timeout=5) != "2000"
            or scoped.command("shell", "uname", "-m", timeout=5) != "aarch64"):
        raise PilotError("Cần đúng thiết bị Android ARM64 với ADB shell UID 2000.")
    remote = f"/data/local/tmp/tft-owned-v2-{token}"
    try:
        if not cancel.is_set():
            scoped.command("push", binary, remote, timeout=10)
        if not cancel.is_set():
            scoped.command("shell", "chmod", "700", remote, timeout=5)
        yield scoped, remote
    finally:
        try:
            scoped.command("shell", "rm", "-f", remote, timeout=3)
        except PilotError:
            # The UUID path can be cleaned once this same device reconnects.
            pass


def read_stream(pilot, remote, snapshot_id, sequence, deadline, cancel):
    """Return the captured prefix even when the ADB shell is interrupted."""
    remaining = deadline - time.monotonic()
    if cancel.is_set() or remaining <= 0:
        return b"", "cancelled" if cancel.is_set() else "timeout"
    budget = min(60000, max(1, int(remaining * 1000)))
    with TemporaryFile() as output:
        try:
            with subprocess.Popen(
                [pilot.adb, *pilot.selector, "shell", "-T", "exec", remote,
                 "--stream-owned", snapshot_id, str(sequence), str(budget)],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
            ) as worker:
                reason = None
                while worker.poll() is None:
                    remaining = deadline - time.monotonic()
                    if cancel.is_set() or remaining <= 0:
                        reason = "cancelled" if cancel.is_set() else "timeout"
                    elif output.tell() > STREAM_LIMIT:
                        reason = "read_failed"
                    if reason:
                        worker.kill()
                        break
                    cancel.wait(min(remaining, 0.025))
                code = worker.wait()
            output.seek(0)
            raw = output.read(STREAM_LIMIT + 1)
            if len(raw) > STREAM_LIMIT:
                return raw[:STREAM_LIMIT], reason or "read_failed"
            return raw, reason or {0: "completed", 124: "timeout", 142: "timeout"}.get(code, "read_failed")
        except OSError as exc:
            raise PilotError("Không khởi chạy được ADB worker.") from exc


def decode_stream(raw, snapshot_id, sequence, reason):
    # An incomplete line is never interpreted as captured memory.
    lines = [line.removesuffix(b"\r").decode("utf-8", errors="replace") for line in raw.split(b"\n")[:-1]]
    header = (re.fullmatch(r"OWNED ([0-9a-f]{32}) ([1-9][0-9]{0,9}) (\d{1,5}) ([0-9a-f]{1,16})", lines[0])
              if lines else None)
    if not header or header[1] != snapshot_id:
        return {}, b"", [], "", reason if reason in {"cancelled", "timeout"} else "read_failed", False
    pid, size, base = int(header[2]), int(header[3]), int(header[4], 16)
    if size not in (4096, 16384, 65536):
        raise ValueError("Unsupported fixture page size.")

    regions = []
    maps = []
    data = bytearray()
    phase = "maps"
    for line in lines[1:]:
        if phase == "maps" and line.startswith("M "):
            match = MAP_ROW.fullmatch(line[2:])
            if not match:
                raise ValueError("Invalid mapping line.")
            first, last, permissions, path = match.groups()
            start, end = int(first, 16), int(last, 16)
            if end <= start or (regions and start < int(regions[-1]["end"], 16)):
                raise ValueError("Invalid mapping bounds.")
            maps.append(line[2:])
            regions.append(dict(start=first, end=last, size=end - start, permissions=permissions,
                                pathname=path, backing="file" if path.startswith(("/", "memfd:")) else "anonymous",
                                sharing="private" if permissions[3] == "p" else "shared"))
        elif phase == "maps" and line == "MAPS_END":
            phase = "data"
        elif phase == "data" and (chunk := re.fullmatch(r"D ([0-9]{1,6}) ([0-9a-f]{2,2048})", line)):
            block = bytes.fromhex(chunk[2])
            if int(chunk[1]) != len(data) or len(data) + len(block) > 2 * size:
                raise ValueError("Invalid frame offset or size.")
            data.extend(block)
        elif phase == "data" and line == "DONE":
            phase = "done"
        else:
            raise ValueError("Invalid owned-stream frame.")

    complete_inventory = phase != "maps"
    if reason == "completed" and (phase != "done" or len(data) != 2 * size):
        reason = "read_failed"
    inventory = {int(row["start"], 16): row for row in regions}
    captured_fixture = {base: ("rw-p", 0), base + size: ("r--p", 1)}
    guard = next((row for row in regions if int(row["start"], 16) <= base + 2 * size
                  and int(row["end"], 16) >= base + 3 * size), None)
    if complete_inventory and (
        any(address not in inventory or inventory[address]["size"] != size or inventory[address]["permissions"] != mode
            for address, (mode, _) in captured_fixture.items())
        or guard is None or guard["permissions"] != "---p"
    ):
        data.clear()
        reason = "mapping_changed"

    verified = True
    for row in regions:
        start = int(row["start"], 16)
        row.update(eligible=False, captured_bytes=0, payload_offset=None, requested_bytes=0,
                   status="not_eligible", reason="outside_owned_buffers")
        if row is guard:
            row.update(reason="no_read_permission")
        if start in captured_fixture and reason == "mapping_changed":
            row.update(status="mapping_changed", reason="mapping_changed")
        elif start in captured_fixture and not complete_inventory:
            row.update(status="not_attempted", reason="incomplete_inventory")
        elif start in captured_fixture:
            _, index = captured_fixture[start]
            offset = index * size
            sample = data[offset:offset + size]
            actual = len(sample)
            verified &= sample == bytes([0x40 + sequence + index]) * actual
            row.update(eligible=True, requested_bytes=size, captured_bytes=actual,
                       payload_offset=offset if actual else None,
                       status="captured" if actual == size else "partial" if actual else reason,
                       reason=None if actual == size else reason)

    if not verified:
        raise ValueError("Bytes received disagree with the project's fixture.")
    identity = dict(pid=pid, name="permission-probe-arm64", invocation=snapshot_id, page_size=size,
                    inventory_complete=complete_inventory)
    return identity, bytes(data), regions, "\n".join(maps) + ("\n" if maps else ""), reason, bool(data)
