"""Receive framed bytes from the project-owned Android fixture."""
from contextlib import contextmanager, nullcontext
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from mobile_pilot import Pilot, PilotError
from process_maps import MAP_ROW

STREAM_LIMIT = 1024 * 1024
TELEMETRY_MAGIC = b"TFT\x01"


def expected_telemetry(sequence):
    step = sequence - 1
    return TELEMETRY_MAGIC + bytes((step % 51, 100 - step // 2, 3 + step // 20,
                                    2 + step // 30, 1 + step % 6, step % 8, 8))


def device_catalog(pilot, *, timeout=5):
    """Return local USB candidates by ephemeral ADB transport ID."""
    host = Pilot(pilot.adb, pilot.model, ())
    rows = []
    for line in host.command("devices", "-l", timeout=timeout).splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[1] != "device":
            continue
        serial = fields[0]
        # Windows USB transports can omit the usb: field and return an unknown device path.
        if ":" in serial or serial.startswith("emulator-") or serial.endswith(("_adb-tls-connect._tcp", "_adb._tcp")):
            continue
        details = dict(field.split(":", 1) for field in fields[2:] if ":" in field)
        transport = details.get("transport_id", "")
        model = details.get("device")
        if model and (pilot.model is None or model == pilot.model) and transport.isascii() and transport.isdecimal() and len(transport) <= 10:
            rows.append(dict(id=int(transport), model=model, label=details.get("model", model).replace("_", " ")))
    return rows


def select_device(pilot, device_id, *, budget=None):
    timeout = budget or (lambda: 5)
    if device_id is None:
        serial = pilot.command("get-serialno", timeout=timeout())
        scoped = Pilot(pilot.adb, pilot.model, ("-s", serial))
    else:
        if not any(device["id"] == device_id for device in device_catalog(pilot, timeout=timeout())):
            raise PilotError("Thiết bị USB đã đổi hoặc ngắt. Hãy dò lại thiết bị.")
        scoped = Pilot(pilot.adb, pilot.model, ("-t", str(device_id)))
        serial = scoped.command("get-serialno", timeout=timeout())
    scoped.model = scoped.check_device(timeout=timeout() if budget is not None else 25)
    if (scoped.command("shell", "id", "-u", timeout=timeout()) != "2000"
            or scoped.command("shell", "uname", "-m", timeout=timeout()) != "aarch64"):
        raise PilotError("Cần đúng thiết bị Android ARM64 với ADB shell UID 2000.")
    return scoped, serial


@contextmanager
def prepare(pilot, binary, token, cancel, *, device_id=None, cleanup=None):
    if not binary.is_file():
        raise PilotError("Thiếu permission-probe-arm64 V2. Xem hướng dẫn build.")
    scoped, serial = select_device(pilot, device_id)
    remote = f"/data/local/tmp/tft-owned-v2-{token}"
    pending = cleanup.setdefault(serial, set()) if cleanup is not None else set()
    for path in sorted(pending):
        if cancel.is_set():
            break
        scoped.command("shell", "rm", "-f", path, timeout=3)
        pending.remove(path)
    try:
        if not cancel.is_set():
            pending.add(remote)
            scoped.command("push", binary, remote, timeout=10)
        if not cancel.is_set():
            scoped.command("shell", "chmod", "700", remote, timeout=5)
        yield scoped, remote
    finally:
        if remote in pending:
            try:
                scoped.command("shell", "rm", "-f", remote, timeout=3)
                pending.remove(remote)
            except PilotError:
                pass


def read_stream(pilot, remote, snapshot_id, sequence, deadline, cancel, progress=None):
    return receive_stream(pilot, ["exec", remote, "--stream-owned", snapshot_id, str(sequence)],
                          deadline, cancel, progress, STREAM_LIMIT)


def receive_stream(pilot, args, deadline, cancel, progress, limit, exit_reasons=None, *, spool_path=None):
    """Return the captured prefix even when the ADB shell is interrupted."""
    remaining = deadline - time.monotonic()
    if cancel.is_set() or remaining <= 0:
        return b"", "cancelled" if cancel.is_set() else "timeout"
    budget = min(60000, max(1, int(remaining * 1000)))
    with (TemporaryDirectory(prefix="tft-owned-stream-") if spool_path is None else nullcontext()) as staging:
        spool = Path(staging) / "stream" if spool_path is None else spool_path
        try:
            with spool.open("wb") as output, spool.open("rb") as received, subprocess.Popen(
                [pilot.adb, *pilot.selector, "shell", "-T", *args, str(budget)],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
            ) as worker:
                reason = None
                raw = bytearray()
                while worker.poll() is None:
                    if spool_path is None:
                        chunk = received.read(limit + 1 - len(raw))
                        raw.extend(chunk)
                        if progress and b"\n" in chunk and len(raw) <= limit:
                            progress(raw)
                    size = spool.stat().st_size if spool_path is not None else len(raw)
                    if spool_path is not None and progress:
                        progress(size)
                    remaining = deadline - time.monotonic()
                    if cancel.is_set() or remaining <= 0:
                        reason = "cancelled" if cancel.is_set() else "timeout"
                    elif size > limit:
                        reason = "read_failed"
                    if reason:
                        worker.kill()
                        break
                    cancel.wait(min(remaining, 0.025))
                code = worker.wait()
                if spool_path is None:
                    raw.extend(received.read(limit + 1 - len(raw)))
            if spool_path is not None and spool.stat().st_size > limit:
                with spool.open("r+b") as stream:
                    stream.truncate(limit)
                return b"", reason or "read_failed"
            if len(raw) > limit:
                return bytes(raw[:limit]), reason or "read_failed"
            reasons = {0: "completed", 124: "timeout", 142: "timeout", **(exit_reasons or {})}
            if reason is None and code not in reasons and isinstance(pilot, Pilot):
                try:
                    if pilot.command("get-state", timeout=2) != "device":
                        reason = "transport_lost"
                except PilotError:
                    reason = "transport_lost"
            return bytes(raw), reason or reasons.get(code, "read_failed")
        except OSError as exc:
            raise PilotError("Không khởi chạy được ADB worker.") from exc


def decode_stream(raw, snapshot_id, sequence, reason):
    # An incomplete line is never interpreted as captured memory.
    lines = [line.removesuffix(b"\r").decode("utf-8", errors="replace") for line in raw.split(b"\n")[:-1]]
    header = (re.fullmatch(r"(OWNED|OWNED-TELEMETRY) ([0-9a-f]{32}) ([1-9][0-9]{0,9}) (\d{1,5}) ([0-9a-f]{1,16})", lines[0])
              if lines else None)
    if not header or header[2] != snapshot_id:
        return {}, b"", [], "", reason if reason in {"cancelled", "timeout", "transport_lost"} else "read_failed", False
    pid, size, base = int(header[3]), int(header[4]), int(header[5], 16)
    if size not in (4096, 16384, 65536):
        raise ValueError("Unsupported fixture page size.")
    telemetry = header[1] == "OWNED-TELEMETRY"
    prefix = expected_telemetry(sequence) if telemetry else b""

    regions = []
    maps = []
    buffers = [bytearray(), bytearray()]
    region_errors = {}
    cursor = 0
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
        elif phase == "data" and (chunk := re.fullmatch(r"D ([0-9]{1,6}) ((?:[0-9a-f]{2}){1,1024})", line)):
            block = bytes.fromhex(chunk[2])
            if int(chunk[1]) != cursor or cursor + len(block) > 2 * size:
                reason = "read_failed"
                break
            first = min(len(block), max(0, size - cursor))
            expected = bytes([0x40 + sequence]) * first + bytes([0x41 + sequence]) * (len(block) - first)
            if cursor < len(prefix):
                override = prefix[cursor:cursor + len(block)]
                expected = override + expected[len(override):]
            if block != expected:
                reason = "read_failed"
                break
            buffers[0].extend(block[:first])
            buffers[1].extend(block[first:])
            cursor += len(block)
        elif phase == "data" and (error := re.fullmatch(r"E ([0-9]{1,6}) (permission_denied|read_failed)", line)):
            if int(error[1]) != cursor or cursor >= 2 * size:
                reason = "read_failed"
                break
            index = cursor // size
            region_errors[index] = error[2]
            cursor = (index + 1) * size
        elif phase == "data" and line == "DONE":
            phase = "done"
        elif phase == "maps":
            raise ValueError("Invalid owned-stream frame.")
        else:
            reason = "read_failed"
            break

    complete_inventory = phase != "maps"
    if reason == "completed":
        if phase != "done" or cursor != 2 * size:
            reason = "read_failed"
        elif region_errors:
            reason = "region_read_errors"
    inventory = {int(row["start"], 16): row for row in regions}
    captured_fixture = {base: ("rw-p", 0), base + size: ("r--p", 1)}
    guard = next((row for row in regions if int(row["start"], 16) <= base + 2 * size
                  and int(row["end"], 16) >= base + 3 * size), None)
    if complete_inventory and (
        any(address not in inventory or inventory[address]["size"] != size or inventory[address]["permissions"] != mode
            for address, (mode, _) in captured_fixture.items())
        or guard is None or guard["permissions"] != "---p"
    ):
        buffers = [bytearray(), bytearray()]
        region_errors.clear()
        reason = "mapping_changed"

    data = bytearray()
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
            sample = buffers[index]
            actual = len(sample)
            offset = len(data)
            data.extend(sample)
            missing_reason = region_errors.get(index, reason)
            row.update(eligible=True, requested_bytes=size, captured_bytes=actual,
                       payload_offset=offset if actual else None,
                       status="captured" if actual == size else "partial" if actual else missing_reason,
                       reason=None if actual == size else missing_reason)

    identity = dict(pid=pid, name="permission-probe-arm64", invocation=snapshot_id, page_size=size,
                    inventory_complete=complete_inventory)
    if telemetry:
        identity["telemetry_version"] = 1
        identity["telemetry_region"] = format(base, "x")
    return identity, bytes(data), regions, "\n".join(maps) + ("\n" if maps else ""), reason, bool(data)
