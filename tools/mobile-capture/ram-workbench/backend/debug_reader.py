"""Read an allowlisted Android debug package with the platform's run-as permission."""

from contextlib import contextmanager
import hashlib
import re
import shlex
from zlib import crc32

from mobile_pilot import PilotError
from owned_archive import MAX_DEBUG_PAYLOAD
from owned_reader import receive_stream, select_device
from process_maps import MAP_ROW

PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
DEFAULT_BUDGET = 256 * 1024
STREAM_METADATA_LIMIT = 4 * 1024 * 1024
EXIT_REASONS = {74: "read_failed", 75: "process_changed", 76: "mapping_changed", 77: "permission_denied", 78: "unsupported"}
PACKAGED_READER = "lib/arm64/libram_lab_reader.so"


def debug_uid(scoped, package, *, timeout=5):
    try:
        uid = int(scoped.command("shell", "-T", "run-as", package, "id", "-u", timeout=timeout))
    except (ValueError, PilotError) as exc:
        raise PilotError("Android run-as từ chối hoặc chưa xác nhận được UID của package debug.") from exc
    if uid < 10000:
        raise PilotError("Reader cần UID sandbox của package debug.")
    return uid


def packaged_reader(scoped, package, digest, *, relative_path=PACKAGED_READER, budget=None):
    """Use the installed, OS-executable helper when the APK includes it."""
    timeout = budget or (lambda: 5)
    listing = scoped.command("shell", "-T", "pm", "path", package, timeout=timeout())
    for line in listing.splitlines():
        if not re.fullmatch(r"package:/data/app/[A-Za-z0-9_./=+~-]+/base\.apk", line):
            continue
        remote = line.removeprefix("package:").rsplit("/", 1)[0] + "/" + relative_path
        try:
            result = scoped.command("shell", "-T", "run-as", package, "sha256sum", remote, timeout=timeout())
        except PilotError:
            return None
        if result.split(maxsplit=1)[0:1] != [digest]:
            raise PilotError("SHA-256 của helper đóng gói không khớp bản đã cấu hình.")
        return remote
    return None


@contextmanager
def prepare_debug(pilot, binary, token, cancel, config, cleanup):
    if binary is None or not binary.is_file() or binary.stat().st_size > 8 * 1024**2:
        raise PilotError("Thiếu binary debug reader ARM64 hợp lệ.")
    scoped, serial = select_device(pilot, config["device_id"])
    package = config["package"]
    command = ["run-as", package]
    debug_uid(scoped, package)
    local_bytes = binary.read_bytes()
    digest = hashlib.sha256(local_bytes).hexdigest()
    remote = f"./.tft-debug-reader-{token}"
    pending = cleanup.setdefault((serial, package), set())
    for path in sorted(pending):
        scoped.command("shell", "-T", *command, "rm", "-f", path, timeout=3)
        pending.remove(path)
    try:
        targets = []
        if not cancel.is_set():
            installed = packaged_reader(scoped, package, digest)
            if installed is not None:
                remote = installed
            else:
                pending.add(remote)
                install = f"umask 077; set -C; cat > {remote} && chmod 700 {remote}"
                scoped.command("shell", "-T", *command, "sh", "-c", shlex.quote(install),
                               input_data=local_bytes, timeout=10)
                actual = scoped.command("shell", "-T", *command, "sha256sum", remote, timeout=5)
                if actual.split(maxsplit=1)[0:1] != [digest]:
                    raise PilotError("SHA-256 của reader triển khai tạm không khớp.")
            try:
                version = scoped.command("shell", "-T", *command, remote, "--check", timeout=5)
            except PilotError as exc:
                raise PilotError("Android không chạy được reader. Kiểm tra helper đóng gói và quyền run-as.") from exc
            if version not in ("debug-reader-v1", "debug-reader-v2"):
                raise PilotError("Binary reader debug trả sai phiên bản giao thức.")
            if version == "debug-reader-v1" and config.get("byte_budget", DEFAULT_BUDGET) > DEFAULT_BUDGET:
                raise PilotError("Ngân sách trên 256 KiB cần debug reader v2.")
        for pid in config["pids"]:
            if cancel.is_set():
                break
            try:
                observed = scoped.command("shell", "-T", *command, remote, "--identify",
                                          str(pid), package, timeout=4)
                ticks = int(observed)
                if ticks < 1:
                    raise ValueError("Invalid process start time.")
            except (ValueError, PilotError):
                ticks = None
            targets.append((pid, ticks))
        yield scoped, remote, targets
    finally:
        if remote in pending:
            try:
                scoped.command("shell", "-T", *command, "rm", "-f", remote, timeout=3)
                pending.remove(remote)
            except PilotError:
                pass


def read_debug(pilot, remote, package, pid, ticks, identity, deadline, cancel, progress, *, budget=DEFAULT_BUDGET):
    args = ["run-as", package, remote, "--capture", str(pid), package, str(ticks), identity]
    if budget != DEFAULT_BUDGET:
        args.append(str(budget))
    return receive_stream(pilot, args, deadline, cancel, progress, STREAM_METADATA_LIMIT + 3 * budget, EXIT_REASONS)


def decode_debug(raw, snapshot_id, reason, *, package, pid, ticks, budget=DEFAULT_BUDGET,
                 payload_file=None, progress=None, metadata_limit=STREAM_METADATA_LIMIT,
                 attempt_all_mappings=False):
    identity = dict(pid=pid, name=package, start_ticks=ticks, inventory_complete=False, reader="process_vm_readv")
    if ticks is None:
        return identity, b"", [], "", "target_unverified", False
    def complete_lines():
        if payload_file is not None:
            while line := raw.readline(16384):
                if not line.endswith(b"\n"):
                    if len(line) == 16384:
                        yield "!invalid frame"
                    break
                yield line[:-1].removesuffix(b"\r").decode("utf-8", errors="replace")
            return
        offset = 0
        while (end := raw.find(b"\n", offset)) >= 0:
            yield raw[offset:end].removesuffix(b"\r").decode("utf-8", errors="replace")
            offset = end + 1

    lines = complete_lines()
    if next(lines, None) != f"EXTERNAL {snapshot_id} {pid} {ticks}":
        return identity, b"", [], "", reason if reason != "completed" else "read_failed", False

    maps, regions = [], []
    metadata_size = 0
    line = next(lines, None)
    while line is not None and line.startswith("M "):
        metadata_size += len(line.encode("utf-8")) + 1
        if metadata_size > metadata_limit or len(regions) == 12000:
            return identity, b"", [], "", "read_failed", False
        match = MAP_ROW.fullmatch(line[2:])
        if not match:
            return identity, b"", [], "", "read_failed", False
        first, last, permissions, name = match.groups()
        start, end = int(first, 16), int(last, 16)
        if end <= start or start < (int(regions[-1]["end"], 16) if regions else 0):
            return identity, b"", [], "", "read_failed", False
        maps.append(line[2:])
        regions.append(dict(start=first, end=last, permissions=permissions, pathname=name, size=end-start,
                            backing="file" if name.startswith(("/", "memfd:")) else "anonymous",
                            sharing="private" if permissions[3] == "p" else "shared",
                            readable_flag=permissions.startswith("r"),
                            eligible=attempt_all_mappings or permissions.startswith("r"),
                            captured_bytes=0, payload_offset=None, attempted=False))
        line = next(lines, None)
    inventory = bool(regions and line == "MAPS_END")
    identity["inventory_complete"] = inventory
    errors = {}
    payload = bytearray()
    received_bytes = 0
    last_index = -1
    terminal = None
    if inventory:
        for line in lines:
            frame = re.fullmatch(r"F ([0-9]{1,5}) ([0-9]{1,10}) ([0-9a-f]{8}) ([0-9a-f]{2,8192})", line)
            if frame and payload_file is not None:
                operation, index, value = "F", int(frame[1]), frame[4]
                if len(value) % 2 or int(frame[2]) != received_bytes or crc32(bytes.fromhex(value)) != int(frame[3], 16):
                    reason = "read_failed"
                    break
            elif match := re.fullmatch(r"(A|D|E) ([0-9]{1,5})(?: ([0-9a-f]{2,8192}|read_failed|permission_denied|mapping_fault))?", line):
                operation, index, value = match[1], int(match[2]), match[3]
            else:
                operation = None
            if operation is None:
                if line in {"DONE", "LIMIT"} and terminal is None:
                    terminal = line
                    continue
                reason = "read_failed"
                break
            if (terminal or index < last_index or index >= len(regions) or index in errors
                    or not regions[index]["eligible"]):
                reason = "read_failed"
                break
            if any(regions[skipped]["eligible"] for skipped in range(last_index + 1, index)):
                reason = "read_failed"
                break
            if index > last_index >= 0 and (last_index not in errors
                                               and regions[last_index]["captured_bytes"] != regions[last_index]["size"]):
                reason = "read_failed"
                break
            row = regions[index]
            if operation == "A":
                if value is not None or index == last_index:
                    reason = "read_failed"
                    break
                row["attempted"] = True
                last_index = index
                continue
            row["attempted"] = True
            last_index = index
            if operation == "E" and value in {"read_failed", "permission_denied", "mapping_fault"} and row["captured_bytes"] < row["size"]:
                errors[index] = value
                continue
            if (operation != ("F" if payload_file is not None else "D") or not value
                    or len(value) % 2 or value in {"read_failed", "permission_denied", "mapping_fault"}):
                reason = "read_failed"
                break
            block = bytes.fromhex(value)
            if row["captured_bytes"] + len(block) > row["size"] or received_bytes + len(block) > budget:
                reason = "read_failed"
                break
            if row["payload_offset"] is None:
                row["payload_offset"] = received_bytes
            row["captured_bytes"] += len(block)
            received_bytes += len(block)
            if payload_file is None:
                payload.extend(block)
            else:
                payload_file.write(block)
                if progress:
                    progress(received_bytes, index + 1, len(regions))
    if reason == "completed":
        uncaptured = any(row["eligible"] and row["captured_bytes"] < row["size"] and i not in errors
                         for i, row in enumerate(regions))
        if terminal == "LIMIT" and received_bytes == budget:
            reason = "byte_budget" if uncaptured else "region_read_errors" if errors else "completed"
        elif not inventory or terminal != "DONE" or not received_bytes and not errors or uncaptured:
            reason = "read_failed"
        elif errors:
            reason = "region_read_errors"
    for index, row in enumerate(regions):
        requested = row["size"] if row["eligible"] else 0
        if not row["eligible"]:
            state, detail = "not_eligible", "no_read_permission"
        elif row["captured_bytes"] == requested:
            state, detail = "captured", None
        else:
            detail = errors.get(index, reason) if inventory else "incomplete_inventory"
            state = ("partial" if row["captured_bytes"] else detail
                     if (index in errors or index == last_index) and
                     detail in {"permission_denied", "unsupported", "timeout", "read_failed", "transport_lost", "mapping_fault"}
                     else "not_attempted")
        row.update(requested_bytes=requested, status=state, reason=detail)
    return identity, payload, regions, "\n".join(maps) + ("\n" if maps else ""), reason, False
