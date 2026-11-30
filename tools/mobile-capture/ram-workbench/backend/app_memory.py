"""Read Android's package memory statistics; never dump process memory bytes."""
from collections import Counter
from datetime import datetime, timezone
import re
import time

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
    observed = scoped.command("shell", "getprop", "ro.product.device", timeout=5)
    if not observed or (pilot.model is not None and observed != pilot.model):
        raise PilotError("Thiết bị không khớp model.")
    scoped.model = observed
    uid = scoped.command("shell", "id", "-u", timeout=5)
    if uid not in {"0", "2000"}:
        raise PilotError("ADB phải đang chạy với UID shell hoặc root.")
    scoped.adb_uid = int(uid)
    return scoped


def access_info(scoped):
    uid = scoped.adb_uid
    return {"uid": uid, "access": "root" if uid == 0 else "shell",
            "raw_app_capture_supported": False}


def selinux_state(scoped):
    try:
        value = scoped.command("shell", "getenforce", timeout=3)
    except PilotError:
        return "unknown"
    return value if value in {"Enforcing", "Permissive", "Disabled"} else "unknown"


def installed_packages(scoped, *flags):
    output = scoped.command("shell", "pm", "list", "packages", *flags, timeout=10)
    packages = set()
    for line in output.splitlines():
        name = line.strip().removeprefix("package:")
        if line.strip().startswith("package:") and valid_package(name):
            packages.add(name)
    if not packages and "-s" not in flags:
        raise PilotError("Không nhận được danh sách package từ Android.")
    return sorted(packages)


def package_catalog(pilot, request):
    if set(request) != {"device_id"}:
        raise ValueError("Yêu cầu danh sách app không hợp lệ.")
    scoped = scoped_device(pilot, request["device_id"])
    return {"packages": installed_packages(scoped), "device_access": {
        **access_info(scoped), "selinux": selinux_state(scoped)}}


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
        "raw_memory_bytes": False, "device_access": access_info(scoped),
    }


def mapping_summary(rows, input_count):
    """Sizes represent virtual mappings, not resident or externally readable bytes."""
    mapped = sum(row["bytes"] for row in rows)
    readable = [row for row in rows if row["permissions"].startswith("r")]
    return {"observed_mappings": len(rows), "unparsed_lines": input_count - len(rows),
            "readable_flag_mappings": len(readable), "mapped_bytes": mapped,
            "readable_flag_bytes": sum(row["bytes"] for row in readable),
            "nonreadable_flag_bytes": mapped - sum(row["bytes"] for row in readable),
            "inventory_complete": len(rows) == input_count and bool(rows),
            "captured_bytes": None, "byte_capture_coverage": None}


def read_mapping_metadata(scoped, target, timeout=5):
    try:
        text = scoped.command("shell", "cat", f"/proc/{target['pid']}/maps", timeout=timeout)
    except PilotError as exc:
        raise PilotError("Không xem được metadata vùng nhớ với quyền ADB hiện tại.") from exc
    after = scoped.command("shell", "ps", "-A", "-o", "PID,NAME", timeout=timeout)
    if not any(line.strip().split(maxsplit=1) == [str(target["pid"]), target["name"]]
               for line in after.splitlines()):
        raise ValueError("Process đã đổi hoặc thoát khi đọc metadata. Hãy đo lại.")
    rows = mapping_rows(text)
    if not rows:
        raise PilotError("Không nhận được metadata vùng nhớ.")
    return {"kind": "mapping_metadata", "pid": target["pid"], "name": target["name"],
            "access": access_info(scoped)["access"], "regions": rows,
            "counts": dict(Counter(row["permissions"] for row in rows)),
            "summary": mapping_summary(rows, sum(bool(line.strip()) for line in text.splitlines())),
            "raw_memory_bytes": False}


def app_maps(pilot, request):
    """Metadata only, using current ADB rights; no elevation or raw byte reads."""
    keys = set(request)
    all_processes = keys == {"device_id", "package"}
    if (keys not in ({"device_id", "package"}, {"device_id", "package", "pid", "name"})
            or not valid_package(request.get("package"))
            or (not all_processes and (
                type(request.get("pid")) is not int or not 1 <= request["pid"] <= 4194304
                or not isinstance(request.get("name"), str) or not request["name"] or len(request["name"]) > 512))):
        raise ValueError("Hãy chọn process trong báo cáo ứng dụng.")
    scoped = scoped_device(pilot, request["device_id"])
    report = read_profile(scoped, request["package"], request["device_id"])
    if not all_processes:
        target = next((row for row in report["processes"] if
                       row["pid"] == request["pid"] and row["name"] == request["name"]), None)
        if target is None:
            raise ValueError("Process đã đổi hoặc thoát. Hãy đo lại ứng dụng.")
        return read_mapping_metadata(scoped, target)

    # Bound the metadata pass; preserve successful reports and mark every unvisited target.
    deadline = time.monotonic() + 30
    results = []
    for target in report["processes"]:
        identity = {"pid": target["pid"], "name": target["name"]}
        remaining = deadline - time.monotonic()
        if remaining < 1:
            results.append(dict(identity, status="not_attempted", reason="metadata_time_budget"))
            continue
        try:
            result = read_mapping_metadata(scoped, target, timeout=min(5, remaining / 2))
            results.append(dict(result, status="observed" if result["summary"]["inventory_complete"] else "partial"))
        except ValueError:
            results.append(dict(identity, status="unavailable", reason="process_changed"))
        except PilotError:
            results.append(dict(identity, status="unavailable", reason="metadata_unavailable"))
    return {"kind": "app_mapping_metadata", "package": request["package"],
            "device_access": access_info(scoped), "processes": results,
            "reported_process_count": len(results),
            "observed_process_count": sum("regions" in row for row in results),
            "complete_process_count": sum(row["status"] == "observed" for row in results),
            "raw_memory_bytes": False}
