"""Stream all initially readable mappings into one self-describing ZIP64 file."""
from contextlib import ExitStack
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import time
import zipfile

from mobile_pilot import PilotError
from process_maps import mapping_rows, process_access, process_identity
from process_snapshot import DECIMAL, MAX_ADDRESS, SHA256, deploy, helper_report

CHUNK_BYTES = 16 * 1024 * 1024
COPY_BYTES = 1024 * 1024
DISK_RESERVE = 48 * 1024 * 1024
MAX_MANIFEST_BYTES = 32 * 1024 * 1024
METADATA_MARGIN = 512 * 1024
GLOBAL_ERRORS = {"EPERM", "EACCES", "ESRCH", "ENOSYS", "EINVAL", "ENOMEM", "READ_ERROR",
                 "WRITE_ERROR", "TIME_LIMIT", "EINTR", "IDENTITY_MISMATCH", "IDENTITY_CHANGED",
                 "IDENTITY_UNAVAILABLE"}


def validate_full_request(request):
    """Validate selection before a server starts an asynchronous job."""
    if not isinstance(request, dict) or request.get("kind") != "process_full":
        raise ValueError("Yêu cầu cần là bản chụp toàn bộ các vùng đọc được của process.")
    pid, name, ticks = request.get("pid"), request.get("name"), request.get("start_time_ticks")
    if type(pid) is not int or not 1 <= pid <= 4194304:
        raise ValueError("PID của process không hợp lệ.")
    if not isinstance(name, str) or not name or len(name) > 512 or any(c in name for c in "\0\r\n"):
        raise ValueError("Tên process không hợp lệ.")
    if not isinstance(ticks, str) or not DECIMAL.fullmatch(ticks) or int(ticks) > MAX_ADDRESS:
        raise ValueError("Thiếu định danh phiên process. Hãy làm mới danh sách vùng nhớ.")
    use_root = request.get("use_root", False)
    if type(use_root) is not bool:
        raise ValueError("Lựa chọn Rooted debugging cần là true hoặc false.")
    result = {"kind": "process_full", "pid": pid, "name": name,
              "start_time_ticks": ticks, "use_root": use_root}
    for key in ("id", "time", "device"):
        if key in request:
            value = request[key]
            if not isinstance(value, str) or not value or len(value) > 512 or "\0" in value:
                raise ValueError("Metadata của lượt chụp không hợp lệ.")
            result[key] = value
    return result


def now():
    return datetime.now().astimezone().isoformat()


def json_size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(COPY_BYTES):
            digest.update(block)
    return digest.hexdigest()


def current_maps(pilot, pid):
    text = pilot.command("shell", "cat", f"/proc/{pid}/maps")
    rows = mapping_rows(text)
    previous_end = 0
    for row in rows:
        if int(row["start"], 16) < previous_end:
            raise PilotError("Bản đồ nhớ không có thứ tự hoặc có vùng giao nhau.")
        previous_end = int(row["end"], 16)
    return text, rows


def capture_full_process_snapshot(pilot, binary: Path, destination: Path, request: dict, *, progress=None, cancel=None):
    """Produce snapshot.tftsnap; only verified, packed bytes enter memory.bin.

    Data buffers stay at one copy block; the device/local temporary files are
    at most one chunk each. Metadata is capped separately, not total RAM size.
    """
    selection = validate_full_request(request)
    if not binary.is_file():
        raise PilotError("Thiếu bộ đọc process ARM64. Hãy build process_snapshot.c theo README.")
    if not destination.is_dir():
        raise ValueError("Cần thư mục đích mới cho lượt chụp.")
    target = destination / "snapshot.tftsnap"
    pending = destination / ".snapshot.tftsnap.part"
    temporary = destination / ".process-chunk.bin"
    if any(path.exists() for path in (target, pending, temporary)):
        raise ValueError("Thư mục đã có dữ liệu snapshot; cần một thư mục mới.")
    expected = {key: selection[key] for key in ("pid", "name", "start_time_ticks")}
    captured_at = now()
    regions, segments, chunks = [], [], []
    memory_hash = hashlib.sha256()
    memory_preview = bytearray()
    state = {"bytes": 0, "requested_bytes": 0, "completed_regions": 0, "readable_regions": 0,
             "error": None, "stop": None, "identity_verified": True, "mapping_verified": True,
             "verified_file": True, "cancelled": False, "metadata_bytes": 0, "metadata_limit": 0}
    archive = None
    maps_before = maps_after = ""
    after_error = None
    identity_after = None
    uid = None

    def emit(phase, row=None, address=None):
        if progress:
            progress({"phase": phase, "requested_bytes": state["requested_bytes"], "bytes": state["bytes"],
                      "completed_regions": state["completed_regions"], "total_regions": state["readable_regions"],
                      "current_address": address, "current_region": row["index"] if row else None})

    def stop(code, detail=None):
        state["stop"] = code
        state["error"] = code
        if detail:
            state["error_detail"] = detail

    def add_segment(row, address, requested, actual, offset, error, error_number=0):
        item = {"mapping_index": row["index"], "address": hex(address), "requested_bytes": requested,
                "bytes": actual, "file_offset": offset, "error": error, "errno": error_number}
        previous = segments[-1] if segments else None
        if (previous and previous["mapping_index"] == item["mapping_index"] and previous["error"] == error and
                previous["errno"] == error_number and int(previous["address"], 16) + previous["requested_bytes"] == address and
                previous["file_offset"] + previous["bytes"] == offset and
                ((previous["bytes"] == previous["requested_bytes"] and actual == requested) or
                 (previous["bytes"] == 0 and actual == 0))):
            state["metadata_bytes"] -= json_size(previous)
            previous["requested_bytes"] += requested
            previous["bytes"] += actual
            state["metadata_bytes"] += json_size(previous)
        else:
            segments.append(item)
            state["metadata_bytes"] += json_size(item) + 1
        row["_covered"] += requested
        row["captured_bytes"] += actual
        if error and not row["error"]:
            row["error"] = error

    def skip_remaining(row, error):
        remaining = row["requested_bytes"] - row["_covered"]
        if remaining:
            add_segment(row, int(row["start"], 16) + row["_covered"], remaining, 0, state["bytes"], error)

    def record_chunk(row, info):
        chunks.append(info)
        state["metadata_bytes"] += json_size(info) + 1

    def capture_chunk(scoped, program, remote, output, row, address, length):
        """Return False when the rest of this mapping is no longer safe to read."""
        request = {"pid": expected["pid"], "start_time_ticks": expected["start_time_ticks"],
                   "address": hex(address), "length": length}
        info = {"index": len(chunks) + 1, "mapping_index": row["index"], "address": hex(address),
                "requested_bytes": length, "bytes": 0, "captured_bytes": 0, "file_offset": state["bytes"],
                "sha256": None, "device_sha256": None, "verified_file": False, "error": None}
        result = None
        try:
            scoped.command("shell", "rm", "-f", remote)
            started = time.perf_counter()
            raw = scoped.command("shell", program, expected["pid"], expected["start_time_ticks"],
                                 hex(address), length, remote)
            info["run_ms"] = (time.perf_counter() - started) * 1000
            row["_attempted"] += length
            result = helper_report(raw, request)
            info["captured_bytes"] = result["bytes"]
            if not result["identity_verified"] or process_identity(scoped, expected["pid"], expected["name"]) != expected:
                state["identity_verified"] = False
                info["error"] = "PROCESS_CHANGED"
                stop("PROCESS_CHANGED")
                return False
            _, after_rows = current_maps(scoped, expected["pid"])
            if row["mapping_id"] not in {item["mapping_id"] for item in after_rows}:
                state["mapping_verified"] = False
                row["mapping_verified"] = False
                info["error"] = "MAPPING_CHANGED"
                state["error"] = state["error"] or "MAPPING_CHANGED"
                return False
            checksum = scoped.command("shell", "sha256sum", remote).split()
            if not checksum or not SHA256.fullmatch(checksum[0]):
                raise PilotError("Không lấy được SHA-256 hợp lệ của chunk trên thiết bị.")
            info["device_sha256"] = checksum[0]
            started = time.perf_counter()
            scoped.command("pull", remote, temporary, timeout=120)
            info["pull_ms"] = (time.perf_counter() - started) * 1000
            if temporary.stat().st_size != result["bytes"] or temporary.stat().st_size > CHUNK_BYTES:
                info["error"] = "TRANSFER_MISMATCH"
            else:
                info["sha256"] = file_digest(temporary)
                info["verified_file"] = info["sha256"] == info["device_sha256"]
                if not info["verified_file"]:
                    info["error"] = "TRANSFER_MISMATCH"
            if info["error"]:
                state["verified_file"] = False
                stop(info["error"])
                return False
            prospective = sum(json_size({**segment, "mapping_index": row["index"],
                                         "file_offset": state["bytes"] + segment["file_offset"]}) + 1
                              for segment in result["segments"]) + json_size(info) + 512
            if state["metadata_bytes"] + prospective > state["metadata_limit"]:
                info["error"] = "METADATA_LIMIT"
                stop("METADATA_LIMIT")
                return False
            if shutil.disk_usage(destination).free < result["bytes"] + DISK_RESERVE:
                info["error"] = "INSUFFICIENT_DISK"
                stop("INSUFFICIENT_DISK")
                return False
            packed_start = state["bytes"]
            with temporary.open("rb") as stream:
                while block := stream.read(COPY_BYTES):
                    output.write(block)
                    memory_hash.update(block)
                    if len(memory_preview) < 32:
                        memory_preview.extend(block[:32 - len(memory_preview)])
            for segment in result["segments"]:
                add_segment(row, int(segment["address"], 16), segment["requested_bytes"], segment["bytes"],
                            packed_start + segment["file_offset"], segment["error"], segment.get("errno", 0))
            state["bytes"] += result["bytes"]
            info["bytes"] = result["bytes"]
            info["error"] = result["error"]
            if result["error"]:
                state["error"] = state["error"] or result["error"]
            if result["error"] in GLOBAL_ERRORS:
                stop(result["error"])
            return True
        except (PilotError, ValueError) as exc:
            info["error"] = info["error"] or "CAPTURE_ERROR"
            state["verified_file"] = False
            stop(info["error"], str(exc))
            return False
        finally:
            if not info["bytes"] and row["_covered"] < address - int(row["start"], 16) + length:
                add_segment(row, address, length, 0, state["bytes"], info["error"] or "CAPTURE_ERROR")
            info["missing_bytes"] = length - info["bytes"]
            info["status"] = "complete" if info["bytes"] == length and not info["error"] else "partial" if info["bytes"] else "failed"
            record_chunk(row, info)
            temporary.unlink(missing_ok=True)

    emit("preparing")
    try:
        with ExitStack() as stack:
            try:
                with process_access(pilot, require_root=selection["use_root"]) as (scoped, uid):
                    if scoped.command("shell", "uname", "-m") != "aarch64":
                        raise PilotError("Bộ đọc process hiện cần Android ARM64.")
                    if process_identity(scoped, expected["pid"], expected["name"]) != expected:
                        raise ValueError("Phiên process đã đổi. Hãy làm mới danh sách vùng nhớ.")
                    maps_before, initial = current_maps(scoped, expected["pid"])
                    if not initial:
                        raise PilotError("Không lấy được bản đồ vùng nhớ cho process đã chọn.")
                    if process_identity(scoped, expected["pid"], expected["name"]) != expected:
                        raise ValueError("Phiên process đã đổi trong lúc lập kế hoạch chụp.")
                    for mapping in initial:
                        readable = mapping["permissions"].startswith("r")
                        regions.append({**mapping, "readable": readable,
                                        "requested_bytes": mapping["bytes"] if readable else 0,
                                        "captured_bytes": 0, "missing_bytes": mapping["bytes"] if readable else 0,
                                        "status": "failed" if readable else "excluded",
                                        "error": None if readable else "NOT_READABLE", "mapping_verified": True,
                                        "_covered": 0, "_attempted": 0})
                    state["requested_bytes"] = sum(row["requested_bytes"] for row in regions)
                    state["readable_regions"] = sum(row["readable"] for row in regions)
                    reserve = sum(512 + len(row["pathname"].encode("utf-8")) // 8 for row in regions) + METADATA_MARGIN
                    state["metadata_limit"] = MAX_MANIFEST_BYTES - reserve
                    state["metadata_bytes"] = json_size(regions)
                    if state["metadata_bytes"] > state["metadata_limit"]:
                        raise PilotError("Metadata vùng nhớ quá lớn để tạo manifest giới hạn 32 MiB.")
                    needed = state["requested_bytes"] + min(CHUNK_BYTES, state["requested_bytes"]) + DISK_RESERVE
                    free = shutil.disk_usage(destination).free
                    if free < needed:
                        raise PilotError(f"Không đủ chỗ cho bản chụp đầy đủ: cần tối đa {needed:,} byte, còn {free:,} byte.")
                    archive = stack.enter_context(zipfile.ZipFile(pending, "x", compression=zipfile.ZIP_STORED, allowZip64=True))
                    try:
                        with archive.open("memory.bin", "w", force_zip64=True) as output:
                            try:
                                with deploy(scoped, binary) as (program, remote):
                                    for row in regions:
                                        if not row["readable"]:
                                            continue
                                        while row["_covered"] < row["requested_bytes"]:
                                            address = int(row["start"], 16) + row["_covered"]
                                            if cancel is not None and cancel.is_set():
                                                state["cancelled"] = True
                                                stop("CANCELLED")
                                            if state["stop"]:
                                                reason = "CANCELLED" if state["cancelled"] else "NOT_ATTEMPTED_AFTER_" + state["stop"]
                                                skip_remaining(row, reason)
                                                break
                                            emit("capturing", row, hex(address))
                                            if process_identity(scoped, expected["pid"], expected["name"]) != expected:
                                                state["identity_verified"] = False
                                                stop("PROCESS_CHANGED")
                                                continue
                                            _, latest = current_maps(scoped, expected["pid"])
                                            if row["mapping_id"] not in {item["mapping_id"] for item in latest}:
                                                row["mapping_verified"] = state["mapping_verified"] = False
                                                state["error"] = state["error"] or "MAPPING_CHANGED"
                                                skip_remaining(row, "MAPPING_CHANGED")
                                                break
                                            length = min(CHUNK_BYTES, row["requested_bytes"] - row["_covered"])
                                            if shutil.disk_usage(destination).free < 2 * length + DISK_RESERVE:
                                                stop("INSUFFICIENT_DISK")
                                                continue
                                            valid_mapping = capture_chunk(scoped, program, remote, output, row, address, length)
                                            if not valid_mapping and not state["stop"]:
                                                skip_remaining(row, "MAPPING_CHANGED")
                                                break
                                            emit("capturing", row, hex(address + length))
                                        if row["_attempted"] == row["requested_bytes"]:
                                            state["completed_regions"] += 1
                            except (PilotError, ValueError) as exc:
                                stop("CAPTURE_ERROR", str(exc))
                    finally:
                        try:
                            actual_identity = process_identity(scoped, expected["pid"], expected["name"])
                            identity_after = actual_identity["start_time_ticks"]
                            if actual_identity != expected:
                                state["identity_verified"] = False
                                state["error"] = "PROCESS_CHANGED"
                                after_error = "PROCESS_CHANGED"
                            else:
                                maps_after, final_maps = current_maps(scoped, expected["pid"])
                                final_ids = {row["mapping_id"] for row in final_maps}
                                if [row["mapping_id"] for row in initial] != [row["mapping_id"] for row in final_maps]:
                                    state["mapping_verified"] = False
                                    state["error"] = state["error"] or "MAPS_CHANGED"
                                for row in regions:
                                    row["mapping_verified"] = row["mapping_verified"] and row["mapping_id"] in final_ids
                        except (PilotError, ValueError) as exc:
                            state["identity_verified"] = False
                            state["mapping_verified"] = False
                            state["error"] = state["error"] or "PROCESS_UNAVAILABLE"
                            after_error = str(exc)
            except (PilotError, ValueError) as exc:
                if archive is None:
                    raise
                stop("ACCESS_CLEANUP_ERROR", str(exc))
                state["access_restored"] = False
            if archive is None:
                raise PilotError("Chưa tạo được bản chụp process.")
            for row in regions:
                if row["readable"]:
                    skip_remaining(row, "CANCELLED" if state["cancelled"] else "NOT_ATTEMPTED_AFTER_" + (state["stop"] or "CAPTURE_ERROR"))
                    row["missing_bytes"] = row["requested_bytes"] - row["captured_bytes"]
                    if not row["mapping_verified"]:
                        row["error"] = row["error"] or "MAPPING_CHANGED"
                    row["status"] = "complete" if not row["missing_bytes"] and not row["error"] else "partial" if row["captured_bytes"] else "failed"
                row.pop("_covered")
                row.pop("_attempted")
            if state["cancelled"]:
                status = "cancelled"
            elif not state["identity_verified"] or state.get("access_restored") is False or not state["bytes"]:
                status = "failed"
            elif (state["bytes"] == state["requested_bytes"] and state["mapping_verified"] and
                  state["verified_file"] and not state["error"]):
                status = "complete"
            else:
                status = "partial"
            if not state["readable_regions"]:
                state["error"] = "NO_READABLE_MAPPINGS"
            report = {
                "format": "tft-ram-snapshot", "format_version": 1, "kind": "process_full",
                "memory_file": "memory.bin", "archive_file": "snapshot.tftsnap", "reader": "process_vm_readv",
                "process": expected, "uid": uid, "scope": "all_readable_mappings_at_start", "non_atomic": True,
                "requested_bytes": state["requested_bytes"], "bytes": state["bytes"],
                "missing_bytes": state["requested_bytes"] - state["bytes"],
                "excluded_bytes": sum(row["bytes"] for row in regions if not row["readable"]),
                "status": status, "error": state["error"], "error_detail": state.get("error_detail"),
                "identity_verified": state["identity_verified"], "mapping_verified": state["mapping_verified"],
                "identity_before": expected["start_time_ticks"], "identity_after": identity_after,
                "maps_after_error": after_error, "verified_file": state["verified_file"],
                "access_restored": state.get("access_restored", True),
                "memory_sha256": memory_hash.hexdigest(), "regions": regions, "segments": segments, "chunks": chunks,
                "run_ms": sum(chunk.get("run_ms", 0) for chunk in chunks),
                "pull_ms": sum(chunk.get("pull_ms", 0) for chunk in chunks), "preview": memory_preview.hex(" "),
                "total_regions": len(regions), "readable_regions": state["readable_regions"],
                "excluded_regions": len(regions) - state["readable_regions"],
                "completed_regions": state["completed_regions"], "failed_regions": sum(row["status"] == "failed" for row in regions),
                "captured_at": captured_at, "finished_at": now(),
                **{key: selection[key] for key in ("id", "time", "device") if key in selection},
            }
            if json_size(report) > MAX_MANIFEST_BYTES:
                raise PilotError("Báo cáo vượt giới hạn metadata; không thể hoàn tất archive.")
            emit("finalizing")
            archive.writestr("maps-before.txt", maps_before)
            archive.writestr("maps-after.txt", maps_after)
            with archive.open("manifest.json", "w", force_zip64=True) as manifest:
                for part in json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).iterencode(report):
                    manifest.write(part.encode("utf-8"))
        archive_digest = file_digest(pending)
        archive_bytes = pending.stat().st_size
        pending.rename(target)
        report.update(archive_bytes=archive_bytes, archive_sha256=archive_digest)
        emit("finished")
        return report
    except BaseException:
        pending.unlink(missing_ok=True)
        raise
    finally:
        temporary.unlink(missing_ok=True)
