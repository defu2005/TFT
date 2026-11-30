"""Describe Android execution identities and discover debug capture targets."""

from app_memory import access_info, scoped_device, selinux_state, valid_package
from debug_reader import debug_uid
from mobile_pilot import PilotError
from process_maps import processes


def probe_root_identity(device, adb_uid, requested):
    """Only check an execution identity; never read memory or change device policy."""
    if adb_uid == 0:
        return {"method": "adb", "status": "verified", "uid": 0}
    if not requested:
        return {"method": None, "status": "not_requested", "uid": None}
    try:
        # Fixed command, explicitly requested by the operator. No PID or user command.
        value = device.command("shell", "su", "-c", "'id -u'", timeout=8)
    except PilotError:
        return {"method": "su", "status": "unconfirmed", "uid": None}
    if value == "0":
        return {"method": "su", "status": "verified", "uid": 0}
    return {"method": "su", "status": "unconfirmed", "uid": None}


def reader_access(pilot, request, debug_packages):
    if (set(request) not in ({"device_id"}, {"device_id", "probe_root"})
            or type(request.get("probe_root", False)) is not bool):
        raise ValueError("Chọn đúng một thiết bị USB và tùy chọn kiểm tra root hợp lệ.")
    device = scoped_device(pilot, request["device_id"])
    adb = access_info(device)
    try:
        build_debuggable = {"0": False, "1": True}.get(
            device.command("shell", "getprop", "ro.debuggable", timeout=3))
    except PilotError:
        build_debuggable = None
    root = adb["uid"] == 0
    root_probe = probe_root_identity(device, adb["uid"], request.get("probe_root", False))
    root_state = ("confirmed_by_adb" if root else
                  "confirmed_by_su" if root_probe["status"] == "verified" else "not_verified")
    return {
        "adb": {"uid": adb["uid"], "mode": adb["access"]},
        "root_probe": root_probe,
        "device": {"root": root_state,
                   "build_debuggable": build_debuggable, "selinux": selinux_state(device)},
        "modes": {
            "shell": {"execution_uid": 2000 if not root else None, "memory_access": "not_available",
                      "reason": "shell_raw_reader_unavailable"},
            "debug": {"execution_uid": None, "memory_access": "requires_target_probe" if debug_packages and not root
                      else "not_available",
                      "reason": "debug_requires_adb_shell" if root else
                      "no_authorized_debug_package" if not debug_packages else "select_debug_package"},
            "root": {"execution_uid": root_probe["uid"], "memory_access": "not_available",
                     "reason": "root_raw_reader_unavailable" if root_probe["status"] == "verified"
                     else "root_uid_not_observed"},
        },
    }


def debug_targets(pilot, request, debug_packages):
    if set(request) != {"device_id", "package"} or not valid_package(request["package"]):
        raise ValueError("Chọn đúng một package debug.")
    package = request["package"]
    if package not in debug_packages:
        raise ValueError("Package chưa được cấu hình cho reader debug trên máy chủ.")
    device = scoped_device(pilot, request["device_id"])
    if device.adb_uid != 2000:
        raise PilotError("Debug Reader cần ADB shell UID 2000.")
    uid = debug_uid(device, package)
    candidates = [row for row in processes(device) if row["name"] == package or row["name"].startswith(package + ":")]
    return {"package": package, "execution_uid": uid, "processes": candidates,
            "memory_access": "unverified_until_capture"}
