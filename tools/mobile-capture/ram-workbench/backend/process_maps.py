"""Inspect process identity and mappings on the connected test device."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import re
import time

from mobile_pilot import Pilot, PilotError

PROC_ROW = re.compile(r"\s*(\d+)\s+(.+?)\s*$")
MAP_ROW = re.compile(
    r"([0-9a-f]+)-([0-9a-f]+)\s+([r-][w-][x-][ps])\s+"
    r"([0-9a-f]+)\s+([0-9a-f]+:[0-9a-f]+)\s+(\d+)\s*(.*)"
)
SPECIAL = {"[heap]", "[stack]", "[vdso]", "[vvar]", "[vectors]"}
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024


def processes(pilot):
    pilot.check_device()
    rows = pilot.command("shell", "ps", "-A", "-o", "PID,NAME").splitlines()
    return [{"pid": int(match[1]), "name": match[2]} for row in rows if (match := PROC_ROW.fullmatch(row))]


def wait_for_uid(pilot, expected):
    for _ in range(14):
        try:
            if pilot.command("shell", "id", "-u") == expected:
                pilot.check_device()
                return
        except PilotError:
            pass
        time.sleep(0.5)
    raise PilotError("ADB chưa kết nối lại với quyền dự kiến trên K40.")


@contextmanager
def process_access(pilot, require_root=False):
    """Pin the USB serial and restore a shell ADB session after a root request."""
    if type(require_root) is not bool:
        raise ValueError("Lựa chọn quyền root không hợp lệ.")
    pilot.check_device()
    serial = pilot.command("get-serialno")
    if not serial or serial == "unknown":
        raise PilotError("Không xác định được thiết bị USB.")
    scoped = Pilot(pilot.adb, pilot.model, ("-s", serial))
    scoped.check_device()
    original_uid = scoped.command("shell", "id", "-u")
    if not original_uid.isdecimal():
        raise PilotError("Không xác định được quyền ADB hiện tại.")
    restore_shell = False
    try:
        if require_root and original_uid != "0":
            if original_uid != "2000":
                raise PilotError("Chỉ chuyển Rooted debugging từ phiên ADB shell UID 2000.")
            # Even a timed-out root command may have restarted adbd already.
            restore_shell = True
            reply = scoped.command("root")
            if "disabled" in reply.lower() or "cannot" in reply.lower():
                if scoped.command("shell", "id", "-u") == "2000":
                    restore_shell = False
                raise PilotError("Thiết bị chưa cho phép Rooted debugging. Quyền đọc RAM không thay đổi.")
            wait_for_uid(scoped, "0")
        yield scoped, 0 if require_root else int(original_uid)
    finally:
        if restore_shell:
            try:
                scoped.command("wait-for-device")
                scoped.check_device()
                scoped.command("unroot")
                wait_for_uid(scoped, "2000")
            except PilotError as exc:
                raise PilotError("Chưa xác nhận ADB đã về quyền shell. Hãy kiểm tra kết nối USB trên K40.") from exc


def process_identity(pilot, pid, name):
    """Identify a process incarnation, including when its PID is later reused."""
    if (type(pid) is not int or not 1 <= pid <= 4194304 or
            not isinstance(name, str) or not name or len(name) > 512 or
            any(character in name for character in "\x00\r\n")):
        raise ValueError("Hãy chọn một process hợp lệ.")
    target = {"pid": pid, "name": name}
    if target not in processes(pilot):
        raise ValueError("Process đã đổi hoặc đã thoát. Hãy làm mới danh sách.")
    stat = pilot.command("shell", "cat", f"/proc/{pid}/stat")
    try:
        prefix, fields = stat.rsplit(")", 1)
        if int(prefix.split("(", 1)[0].strip()) != pid:
            raise ValueError
        # The tail starts at field 3 (state); starttime is field 22.
        ticks = fields.split()[19]
        if not ticks.isascii() or not ticks.isdecimal():
            raise ValueError
    except (ValueError, IndexError) as exc:
        raise PilotError("Không đọc được định danh phiên chạy của process.") from exc
    return {**target, "start_time_ticks": str(int(ticks))}


def mapping_rows(text):
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        match = MAP_ROW.fullmatch(line)
        if not match:
            raise PilotError("Bản đồ nhớ có dòng không đọc được. Hãy tải lại vùng nhớ.")
        start, end, permissions, file_offset, device, inode, name = match.groups()
        first, last = int(start, 16), int(end, 16)
        if not 0 <= first < last <= 2 ** 64 - 1:
            raise PilotError("Địa chỉ trong bản đồ nhớ không hợp lệ.")
        if name in SPECIAL:
            kind = name
        elif name.startswith("/") or name.startswith("memfd:"):
            kind = "Tệp hoặc thiết bị"
        else:
            kind = "Ẩn danh"
        identity = f"{first:x}-{last:x} {permissions} {int(file_offset, 16):x} {device} {int(inode)} {name}"
        rows.append({
            "index": len(rows) + 1, "bytes": last - first,
            "permissions": permissions, "kind": kind,
            "start": hex(first), "end": hex(last),
            "pathname": name, "file_offset": hex(int(file_offset, 16)),
            "device": device, "inode": str(int(inode)),
            "mapping_id": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
        })
    return rows


def inspect(pilot, pid, name):
    def read_maps(scoped):
        before = process_identity(scoped, pid, name)
        text = scoped.command("shell", "cat", f"/proc/{pid}/maps")
        if process_identity(scoped, pid, name) != before:
            raise ValueError("Process đã đổi trong lúc đọc. Hãy tải lại vùng nhớ.")
        return before, text

    with process_access(pilot) as (scoped, uid):
        try:
            target, text = read_maps(scoped)
            access = "root" if uid == 0 else "shell"
        except PilotError:
            if uid != 2000:
                raise
            with process_access(scoped, require_root=True) as (rooted, _):
                target, text = read_maps(rooted)
                access = "root"
        rows = mapping_rows(text)
    return {
        **target, "access": access, "regions": rows,
        "counts": dict(Counter(row["permissions"] for row in rows)),
        "max_snapshot_bytes": MAX_SNAPSHOT_BYTES,
    }
