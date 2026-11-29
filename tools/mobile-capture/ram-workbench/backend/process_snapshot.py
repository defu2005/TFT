"""Capture one selected process mapping through normal process_vm_readv access."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import time
import uuid

from mobile_pilot import PilotError
from process_maps import mapping_rows, process_access, process_identity

MAX_BYTES = 64 * 1024 * 1024
MAX_ADDRESS = (1 << 64) - 1
HEX_ADDRESS = re.compile(r"0x[0-9a-fA-F]{1,16}\Z")
DECIMAL = re.compile(r"(?:0|[1-9][0-9]*)\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def validate_request(request):
    """Reject malformed or oversized ranges before contacting the device."""
    if not isinstance(request, dict) or request.get("kind") != "process":
        raise ValueError("Yêu cầu cần là snapshot của một process.")
    pid, name = request.get("pid"), request.get("name")
    if type(pid) is not int or not 1 <= pid <= 4194304:
        raise ValueError("PID của process không hợp lệ.")
    if not isinstance(name, str) or not name or len(name) > 512 or any(c in name for c in "\0\r\n"):
        raise ValueError("Tên process không hợp lệ.")
    ticks = request.get("start_time_ticks")
    if not isinstance(ticks, str) or not DECIMAL.fullmatch(ticks) or int(ticks) > MAX_ADDRESS:
        raise ValueError("Thiếu định danh phiên process. Hãy tải lại bản đồ vùng nhớ.")
    identifier = request.get("mapping_id")
    if not isinstance(identifier, str) or not SHA256.fullmatch(identifier):
        raise ValueError("Định danh vùng nhớ không hợp lệ. Hãy tải lại bản đồ.")
    addresses = []
    for key in ("start", "end"):
        value = request.get(key)
        if not isinstance(value, str) or not HEX_ADDRESS.fullmatch(value):
            raise ValueError("Địa chỉ vùng nhớ không hợp lệ.")
        addresses.append(int(value, 16))
    start, end = addresses
    offset, length = request.get("offset"), request.get("length")
    if (start >= end or type(offset) is not int or type(length) is not int or
            offset < 0 or not 1 <= length <= MAX_BYTES or offset >= end - start or length > end - start - offset):
        raise ValueError("Khoảng chụp phải nằm trong vùng đã chọn và dài từ 1 byte đến 64 MiB.")
    use_root = request.get("use_root", False)
    if type(use_root) is not bool:
        raise ValueError("Lựa chọn Rooted debugging cần là true hoặc false.")
    return {
        "kind": "process", "pid": pid, "name": name, "start_time_ticks": ticks,
        "mapping_id": identifier, "start": hex(start), "end": hex(end),
        "offset": offset, "length": length, "address": hex(start + offset), "use_root": use_root,
    }


def selected_mapping(pilot, request):
    text = pilot.command("shell", "cat", f"/proc/{request['pid']}/maps")
    rows = mapping_rows(text)
    selected = next((row for row in rows if row.get("mapping_id") == request["mapping_id"]), None)
    if selected is None or selected.get("start") != request["start"] or selected.get("end") != request["end"]:
        raise ValueError("Vùng nhớ đã đổi hoặc biến mất. Hãy tải lại bản đồ rồi chọn lại vùng.")
    if not selected.get("permissions", "").startswith("r"):
        raise ValueError("Vùng được chọn không có cờ đọc. Hãy chọn vùng có quyền r.")
    return selected


@contextmanager
def deploy(pilot, binary):
    folder = f"/data/local/tmp/tft-process-snapshot-{uuid.uuid4().hex}"
    program, snapshot = f"{folder}/reader", f"{folder}/snapshot.bin"
    pilot.command("shell", "mkdir", "-m", "700", folder)
    try:
        pilot.command("push", binary, program)
        pilot.command("shell", "chmod", "700", program)
        yield program, snapshot
    finally:
        pilot.command("shell", "rm", "-f", program, snapshot)
        pilot.command("shell", "rmdir", folder)


def helper_report(text, request):
    """Validate offsets and counts before interpreting a helper's packed file."""
    try:
        if len(text) > 16 * 1024 * 1024:
            raise ValueError("oversized report")
        report = json.loads(text)
        if (not isinstance(report, dict) or type(report.get("format_version")) is not int or report["format_version"] != 1 or
                report.get("reader") != "process_vm_readv" or report.get("pid") != request["pid"] or
                report.get("start_time_ticks") != request["start_time_ticks"] or
                report.get("address") != request["address"] or report.get("non_atomic") is not True):
            raise ValueError("unexpected report identity")
        top_error = report.get("error")
        if top_error is not None and (not isinstance(top_error, str) or not re.fullmatch(r"[A-Z_]+", top_error)):
            raise ValueError("invalid capture error")
        length = request["length"]
        for key in ("requested_bytes", "bytes", "missing_bytes"):
            if type(report.get(key)) is not int or not 0 <= report[key] <= length:
                raise ValueError("invalid byte count")
        if report["requested_bytes"] != length or report["missing_bytes"] != length - report["bytes"]:
            raise ValueError("inconsistent totals")
        rows = report.get("segments")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_BYTES // 512 + 2:
            raise ValueError("invalid segment list")
        address, file_offset = int(request["address"], 16), 0
        for row in rows:
            if not isinstance(row, dict) or row.get("address") != hex(address):
                raise ValueError("noncontiguous virtual range")
            for key in ("requested_bytes", "bytes", "file_offset"):
                if type(row.get(key)) is not int:
                    raise ValueError("invalid segment count")
            if not 1 <= row["requested_bytes"] <= length or not 0 <= row["bytes"] <= row["requested_bytes"]:
                raise ValueError("invalid segment size")
            if row["file_offset"] != file_offset:
                raise ValueError("noncontiguous file offset")
            error = row.get("error")
            if error is not None and (not isinstance(error, str) or not re.fullmatch(r"[A-Z_]+", error)):
                raise ValueError("invalid segment error")
            if row["bytes"] < row["requested_bytes"] and error is None:
                raise ValueError("missing bytes without error")
            address += row["requested_bytes"]
            file_offset += row["bytes"]
        if address != int(request["address"], 16) + length or file_offset != report["bytes"]:
            raise ValueError("segments do not cover the request")
        for key in ("identity_before", "identity_after"):
            value = report.get(key)
            if value is not None and (not isinstance(value, str) or not DECIMAL.fullmatch(value)):
                raise ValueError("invalid process identity")
        verified = report.get("identity_before") == request["start_time_ticks"] == report.get("identity_after")
        if report.get("identity_verified") is not verified:
            raise ValueError("inconsistent identity verification")
        if report.get("status") not in ("complete", "partial", "failed"):
            raise ValueError("invalid capture status")
        if report["status"] == "complete" and (report["bytes"] != length or not verified or report.get("error") or
                                                any(row.get("error") or row["bytes"] != row["requested_bytes"] for row in rows)):
            raise ValueError("invalid complete capture")
        if report["status"] == "partial" and (not verified or not 0 < report["bytes"] < length):
            raise ValueError("invalid partial capture")
        return report
    except (TypeError, ValueError, KeyError) as exc:
        raise PilotError("Bộ đọc process trả báo cáo không hợp lệ; không thể diễn giải snapshot.") from exc


def capture_process_snapshot(pilot, binary: Path, destination: Path, request: dict):
    selection = validate_request(request)
    if not binary.is_file():
        raise PilotError("Thiếu bộ đọc process ARM64. Hãy build process_snapshot.c theo README.")
    if not destination.is_dir():
        raise ValueError("Cần thư mục đích đã tạo cho lượt chụp.")
    snapshot = destination / "snapshot.bin"
    if snapshot.exists():
        raise ValueError("Tệp snapshot đã tồn tại; cần thư mục mới cho mỗi lượt chụp.")
    expected_identity = {key: selection[key] for key in ("pid", "name", "start_time_ticks")}
    with process_access(pilot, require_root=selection["use_root"]) as (scoped, uid):
        if scoped.command("shell", "uname", "-m") != "aarch64":
            raise PilotError("Bộ đọc process hiện cần Android ARM64.")
        identity = process_identity(scoped, selection["pid"], selection["name"])
        if identity != expected_identity:
            raise ValueError("Phiên process đã đổi. Hãy tải lại bản đồ vùng nhớ.")
        mapping = selected_mapping(scoped, selection)
        identity_after_verified, mapping_verified = True, True
        after_error = None
        with deploy(scoped, binary) as (program, remote):
            start = time.perf_counter()
            raw = scoped.command("shell", program, selection["pid"], selection["start_time_ticks"],
                                 selection["address"], selection["length"], remote)
            run_ms = (time.perf_counter() - start) * 1000
            captured = helper_report(raw, selection)
            try:
                identity_after = process_identity(scoped, selection["pid"], selection["name"])
                identity_after_verified = identity_after == expected_identity
                if not identity_after_verified:
                    after_error = "PROCESS_CHANGED"
            except (ValueError, PilotError):
                identity_after_verified = False
                after_error = "PROCESS_UNAVAILABLE"
            if identity_after_verified:
                try:
                    mapping_after = selected_mapping(scoped, selection)
                    mapping_verified = mapping_after["mapping_id"] == mapping["mapping_id"]
                    if not mapping_verified:
                        after_error = after_error or "MAPPING_CHANGED"
                except (ValueError, PilotError):
                    mapping_verified = False
                    after_error = after_error or "MAPPING_CHANGED"
            else:
                mapping_verified = False
            checksum = scoped.command("shell", "sha256sum", remote).split()
            if not checksum or not SHA256.fullmatch(checksum[0]):
                raise PilotError("Không lấy được SHA-256 hợp lệ trên thiết bị.")
            device_digest = checksum[0]
            start = time.perf_counter()
            scoped.command("pull", remote, snapshot)
            pull_ms = (time.perf_counter() - start) * 1000

    with snapshot.open("rb") as stream:
        preview = stream.read(32).hex(" ")
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    file_bytes = snapshot.stat().st_size
    verified_file = digest == device_digest and file_bytes == captured["bytes"]
    identity_verified = captured["identity_verified"] and identity_after_verified
    error = after_error or captured.get("error")
    if not verified_file:
        error = "TRANSFER_MISMATCH"
    status = captured["status"] if identity_verified and mapping_verified and verified_file else "failed"
    return {
        "format_version": 1, "kind": "process", "reader": "process_vm_readv",
        "process": expected_identity, "mapping": mapping,
        "address": selection["address"], "offset": selection["offset"], "length": selection["length"],
        "uid": uid, "bytes": captured["bytes"], "file_bytes": file_bytes,
        "requested_bytes": selection["length"], "missing_bytes": captured["missing_bytes"],
        "status": status, "error": error, "capture_error": captured.get("error"),
        "identity_verified": identity_verified, "mapping_verified": mapping_verified,
        "identity_before": captured["identity_before"], "identity_after": captured["identity_after"],
        "non_atomic": True, "verified_file": verified_file,
        "sha256": digest, "device_sha256": device_digest, "run_ms": run_ms, "pull_ms": pull_ms,
        "segments": captured["segments"], "preview": preview,
    }
