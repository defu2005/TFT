"""Inspect mapping metadata on the connected test device."""
from collections import Counter
import re
import time

from mobile_pilot import Pilot, PilotError

PROC_ROW = re.compile(r"\s*(\d+)\s+(.+?)\s*$")
MAP_ROW = re.compile(r"([0-9a-f]+)-([0-9a-f]+)\s+([r-][w-][x-][ps])\s+\S+\s+\S+\s+\d+\s*(.*)")
SPECIAL = {"[heap]", "[stack]", "[vdso]", "[vvar]", "[vectors]"}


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


def mapping_rows(text):
    rows = []
    for line in text.splitlines():
        match = MAP_ROW.fullmatch(line)
        if not match:
            continue
        start, end, permissions, name = match.groups()
        if name in SPECIAL:
            kind = name
        elif name.startswith("/") or name.startswith("memfd:"):
            kind = "Tệp hoặc thiết bị"
        else:
            kind = "Ẩn danh"
        rows.append({
            "index": len(rows) + 1, "bytes": int(end, 16) - int(start, 16),
            "permissions": permissions, "kind": kind,
        })
    return rows


def inspect(pilot, pid, name):
    if type(pid) is not int or not 1 <= pid <= 4194304 or not isinstance(name, str):
        raise ValueError("Hãy chọn một process hợp lệ.")
    target = {"pid": pid, "name": name}
    if target not in processes(pilot):
        raise ValueError("Process đã đổi hoặc đã thoát. Hãy làm mới danh sách.")
    serial = pilot.command("get-serialno")
    scoped = Pilot(pilot.adb, pilot.model, ("-s", serial))
    scoped.check_device()

    def read_maps():
        if target not in processes(scoped):
            raise ValueError("Process đã đổi hoặc đã thoát. Hãy làm mới danh sách.")
        return scoped.command("shell", "cat", f"/proc/{pid}/maps")

    uid = scoped.command("shell", "id", "-u")
    access = "root" if uid == "0" else "shell"
    try:
        text = read_maps()
    except PilotError as original:
        if uid != "2000":
            raise
        restore_shell = True
        try:
            root_reply = scoped.command("root")
            if "disabled" in root_reply.lower() or "cannot" in root_reply.lower():
                restore_shell = False
                raise PilotError(
                    "Android chặn danh sách vùng cho ADB shell. Hãy bật Rooted debugging trên K40 để xem metadata."
                ) from original
            wait_for_uid(scoped, "0")
            text = read_maps()
            access = "root"
        finally:
            if restore_shell:
                try:
                    scoped.command("wait-for-device")
                    scoped.check_device()
                    scoped.command("unroot")
                    wait_for_uid(scoped, "2000")
                except PilotError as exc:
                    raise PilotError("Chưa xác nhận ADB đã về quyền shell. Hãy kiểm tra kết nối USB trên K40.") from exc
    rows = mapping_rows(text)
    return {
        **target, "access": access, "regions": rows,
        "counts": dict(Counter(row["permissions"] for row in rows)),
    }
