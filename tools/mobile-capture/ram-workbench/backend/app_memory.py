"""Read Android's package memory statistics; never dump process memory bytes."""
from collections import Counter
from datetime import datetime, timezone
import re

from mobile_pilot import Pilot, PilotError
from owned_reader import device_catalog
from process_maps import mapping_rows

PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*")
HEADER = re.compile(r"^\s*\*\* MEMINFO in pid ([1-9][0-9]*) \[([^\]\r\n]+)\] \*\*\s*$", re.MULTILINE)


def valid_package(value):
    return isinstance(value, str) and len(value) <= 255 and PACKAGE.fullmatch(value) is not None


def scoped_device(pilot, device_id):
    if type(device_id) is not int or not 1 <= device_id <= 4294967295:
        raise ValueError("Hãy chọn thiết bị USB hợp lệ.")
    if not any(row["id"] == device_id for row in device_catalog(pilot)):
        raise PilotError("Thiết bị USB đã đổi hoặc ngắt. Hãy dò lại.")
    scoped = Pilot(pilot.adb, pilot.model, ("-t", str(device_id)))
    if (scoped.command("shell", "getprop", "ro.product.device", timeout=5) != pilot.model
            or scoped.command("shell", "id", "-u", timeout=5) != "2000"):
        raise PilotError("Cần thiết bị phù hợp với ADB shell UID 2000.")
    return scoped


def installed_packages(scoped):
    output = scoped.command("shell", "pm", "list", "packages", timeout=10)
    packages = set()
    for line in output.splitlines():
        name = line.strip().removeprefix("package:")
        if line.strip().startswith("package:") and valid_package(name):
            packages.add(name)
    if not packages:
        raise PilotError("Không nhận được danh sách package từ Android.")
    return sorted(packages)


def package_catalog(pilot, request):
    if set(request) != {"device_id"}:
        raise ValueError("Yêu cầu danh sách app không hợp lệ.")
    return {"packages": installed_packages(scoped_device(pilot, request["device_id"]))}


def number(pattern, text):
    match = re.search(pattern, text, re.MULTILINE)
    return int(match[1]) if match else None


def parse_meminfo(text):
    """Parse each Android-reported process; unknown metrics stay null."""
    headers = list(HEADER.finditer(text))
    if not headers:
        if re.search(r"no process found", text, re.IGNORECASE):
            return []
        raise PilotError("Android không trả báo cáo meminfo theo process.")
    rows = []
    seen = set()
    for index, header in enumerate(headers):
        pid = int(header[1])
        if pid in seen:
            raise PilotError("Báo cáo meminfo chứa PID trùng.")
        seen.add(pid)
        block = text[header.end():headers[index + 1].start() if index + 1 < len(headers) else len(text)]
        pss = number(r"\bTOTAL PSS:\s*([0-9]+)\b", block)
        if pss is None:
            pss = number(r"^\s*TOTAL:\s*([0-9]+)\b", block)
        rss = number(r"\bTOTAL RSS:\s*([0-9]+)\b", block)
        swap = number(r"\bTOTAL SWAP PSS:\s*([0-9]+)\b", block)
        rows.append({"pid": pid, "name": header[2], "pss_kb": pss, "rss_kb": rss, "swap_pss_kb": swap,
                     "status": "measured" if pss is not None else "unavailable"})
    return rows


def app_profile(pilot, request):
    if set(request) != {"device_id", "package"} or not valid_package(request.get("package")):
        raise ValueError("Hãy chọn package hợp lệ từ danh sách.")
    return read_profile(scoped_device(pilot, request["device_id"]), request["package"], request["device_id"])


def read_profile(scoped, package, device_id):
    if package not in installed_packages(scoped):
        raise ValueError("Package không còn trong danh sách app. Hãy làm mới.")
    started = datetime.now(timezone.utc).isoformat()
    text = scoped.command("shell", "dumpsys", "meminfo", "-s", package, timeout=15)
    rows = parse_meminfo(text)
    known = [row["pss_kb"] for row in rows if row["pss_kb"] is not None]
    return {
        "kind": "app_memory_statistics", "package": package, "device_id": device_id,
        "source": "android_dumpsys_meminfo", "scope": "android_reported_processes",
        "started_at": started, "finished_at": datetime.now(timezone.utc).isoformat(),
        "processes": rows, "reported_process_count": len(rows), "measured_pss_count": len(known),
        "reported_pss_sum_kb": sum(known) if known else None,
        "raw_memory_bytes": False,
    }


def app_maps(pilot, request):
    """Metadata only, scoped to one Android-reported process and existing shell rights."""
    if (set(request) != {"device_id", "package", "pid", "name"}
            or not valid_package(request.get("package"))
            or type(request.get("pid")) is not int or not 1 <= request["pid"] <= 4194304
            or not isinstance(request.get("name"), str) or not request["name"] or len(request["name"]) > 512):
        raise ValueError("Hãy chọn process trong báo cáo ứng dụng.")
    scoped = scoped_device(pilot, request["device_id"])
    report = read_profile(scoped, request["package"], request["device_id"])
    target = next((row for row in report["processes"] if
                   row["pid"] == request["pid"] and row["name"] == request["name"]), None)
    if target is None:
        raise ValueError("Process đã đổi hoặc thoát. Hãy đo lại ứng dụng.")
    try:
        text = scoped.command("shell", "cat", f"/proc/{target['pid']}/maps", timeout=5)
    except PilotError as exc:
        raise PilotError("Không xem được metadata vùng nhớ với quyền ADB shell hiện tại.") from exc
    after = scoped.command("shell", "ps", "-A", "-o", "PID,NAME", timeout=5)
    if not any(line.strip().split(maxsplit=1) == [str(target["pid"]), target["name"]]
               for line in after.splitlines()):
        raise ValueError("Process đã đổi hoặc thoát khi đọc metadata. Hãy đo lại.")
    rows = mapping_rows(text)
    if not rows:
        raise PilotError("Không nhận được metadata vùng nhớ.")
    return {"kind": "mapping_metadata", "pid": target["pid"], "name": target["name"],
            "access": "shell", "regions": rows,
            "counts": dict(Counter(row["permissions"] for row in rows)),
            "raw_memory_bytes": False}
