"""Inspect one .tftsnap archive offline, without extracting files or using ADB.

Usage: snapshot_inspect.py ARCHIVE {summary,find,read} ...
All command results and errors are JSON. Addresses are hexadecimal strings;
memory.bin contains packed successful prefixes, not a flat virtual address map.
"""
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import stat
import struct
import sys
import zipfile
import zlib


MAX_MANIFEST_BYTES = 32 * 1024 * 1024
MAX_MAP_BYTES = 32 * 1024 * 1024
MAX_DIRECTORY_BYTES = 1024 * 1024
MAX_ENTRIES = 16
MAX_RECORDS = 262144
MAX_JSON_CONTAINERS = 2 * MAX_RECORDS
MAX_JSON_TOKENS = 4 * 1024 * 1024
MAX_JSON_DEPTH = 64
STREAM_BYTES = 1024 * 1024
MAX_PATTERN_BYTES = 64 * 1024
MAX_READ_BYTES = 1024 * 1024
MAX_HITS = 1000
MAX_MISSING_RANGES = 1000
MAX_ADDRESS = (1 << 64) - 1
HEX_ADDRESS = re.compile(r"0x[0-9a-fA-F]{1,16}\Z")
DECIMAL = re.compile(r"(?:0|[1-9][0-9]*)\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
MEMBERS = {"manifest.json", "memory.bin", "maps-before.txt", "maps-after.txt"}


class InspectError(ValueError):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code, self.details = code, details

    def as_dict(self):
        return {"code": self.code, "message": str(self), **({"details": self.details} if self.details else {})}


def require(condition, message):
    if not condition:
        raise InspectError("INVALID_ARCHIVE", message)


def integer(value, label, minimum=0, maximum=MAX_ADDRESS):
    require(type(value) is int and minimum <= value <= maximum, f"Invalid {label}.")
    return value


def address(value, label="address"):
    require(isinstance(value, str) and HEX_ADDRESS.fullmatch(value), f"Invalid hexadecimal {label}.")
    return int(value, 16)


def error_text(value, label):
    require(value is None or isinstance(value, str) and 0 < len(value) <= 4096, f"Invalid {label}.")
    return value


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key[:80]}.")
        result[key] = value
    return result


def invalid_constant(value):
    raise InspectError("INVALID_ARCHIVE", f"Invalid JSON constant: {value}.")


def check_json_budget(raw):
    """Reject object/array bombs before the JSON decoder allocates their tree.

    The byte limit alone permits millions of tiny empty objects. This scan
    ignores structure inside strings, including escaped quotes, and imposes
    additional fixed limits independent of the size of captured RAM.
    """
    in_string = escaped = False
    depth = containers = tokens = 0
    for value in raw:
        if in_string:
            if escaped:
                escaped = False
            elif value == 92:
                escaped = True
            elif value == 34:
                in_string = False
        elif value == 34:
            in_string = True
            tokens += 1
        elif value in (91, 123):
            depth += 1
            containers += 1
            require(depth <= MAX_JSON_DEPTH and containers <= MAX_JSON_CONTAINERS, "JSON nesting or container count exceeds the metadata limit.")
        elif value in (93, 125):
            depth -= 1
        elif value == 44:
            tokens += 1
        require(tokens <= MAX_JSON_TOKENS, "JSON token count exceeds the metadata limit.")


def directory_bounds(stream):
    """Bound the central directory before ZipFile allocates or parses it."""
    stream.seek(0, 2)
    size = stream.tell()
    require(size >= 22, "Truncated ZIP archive.")
    tail_size = min(size, 65535 + 22)
    stream.seek(size - tail_size)
    tail = stream.read(tail_size)
    position = tail.rfind(b"PK\x05\x06")
    require(position >= 0 and position + 22 <= len(tail), "Missing ZIP end record.")
    fields = struct.unpack_from("<4s4H2LH", tail, position)
    _, disk, directory_disk, disk_count, count, length, offset, comment_length = fields
    require(position + 22 + comment_length == len(tail), "Invalid ZIP end record or trailing bytes.")
    end_offset = size - tail_size + position
    boundary = end_offset
    require(disk == directory_disk == 0 and disk_count == count, "Multi-volume ZIP files are not supported.")
    locator = b""
    if end_offset >= 20:
        stream.seek(end_offset - 20)
        locator = stream.read(20)
    # ZIP64 records can be present before the ordinary fields reach their
    # sentinel values (Python's ZIP64 threshold is below the 32-bit ceiling).
    if locator.startswith(b"PK\x06\x07") or count == 0xffff or length == 0xffffffff or offset == 0xffffffff:
        require(end_offset >= 20, "Missing ZIP64 locator.")
        signature, disk, record_offset, disks = struct.unpack("<4sLQL", locator)
        require(signature == b"PK\x06\x07" and disk == 0 and disks == 1, "Invalid ZIP64 locator.")
        require(record_offset + 56 <= end_offset - 20, "Invalid ZIP64 end record offset.")
        stream.seek(record_offset)
        record = stream.read(56)
        fields = struct.unpack("<4sQ2H2L4Q", record)
        signature, record_size, _, _, disk, directory_disk, disk_count, count, length, offset = fields
        require(signature == b"PK\x06\x06" and 44 <= record_size <= MAX_DIRECTORY_BYTES,
                "Invalid ZIP64 end record.")
        require(record_offset + 12 + record_size == end_offset - 20, "Invalid ZIP64 record length.")
        require(disk == directory_disk == 0 and disk_count == count, "Multi-volume ZIP64 files are not supported.")
        boundary = record_offset
    require(0 < count <= MAX_ENTRIES, "Archive contains too many members or is empty.")
    require(0 < length <= MAX_DIRECTORY_BYTES, "ZIP directory exceeds the metadata limit.")
    require(0 <= offset < boundary and offset + length == boundary, "Invalid ZIP directory bounds.")
    return offset, count


@dataclass(frozen=True, slots=True)
class Segment:
    mapping_index: int
    address: int
    requested: int
    size: int
    offset: int
    error: str | None


@dataclass(frozen=True, slots=True)
class MemoryRun:
    address: int
    size: int
    offset: int


class SnapshotArchive:
    """A validated manifest and seekable, stored memory member.

    Structural validation is always performed. Full memory integrity is checked
    only by summary(verify=True); read/find explicitly report that distinction.
    """
    def __init__(self, path):
        self.path = Path(path)
        self._stream = self.path.open("rb")
        self._zip = None
        try:
            directory, count = directory_bounds(self._stream)
            self._zip = zipfile.ZipFile(self._stream, "r", allowZip64=True)
            infos = self._zip.infolist()
            require(len(infos) == count, "ZIP member count disagrees with the directory.")
            require(len(infos) == len(MEMBERS) and {info.filename for info in infos} == MEMBERS,
                    "Expected exactly manifest.json, memory.bin, maps-before.txt and maps-after.txt.")
            occupied = []
            for info in infos:
                require(info.orig_filename == info.filename and info.filename in MEMBERS, "Unsafe ZIP member name.")
                require(not info.flag_bits & ~0x808, "Encrypted or unsupported ZIP member flags.")
                require(info.compress_type == zipfile.ZIP_STORED and info.file_size == info.compress_size,
                        "Snapshot members must use ZIP_STORED.")
                mode = stat.S_IFMT(info.external_attr >> 16)
                require(mode in (0, stat.S_IFREG), "ZIP members must be regular files.")
                require(info.header_offset >= 0 and info.header_offset + 30 <= directory, "Invalid ZIP member offset.")
                self._stream.seek(info.header_offset)
                header = self._stream.read(30)
                fields = struct.unpack("<4s5H3L2H", header)
                require(fields[0] == b"PK\x03\x04" and fields[2] == info.flag_bits and fields[3] == zipfile.ZIP_STORED,
                        "ZIP local header disagrees with the directory.")
                data_offset = info.header_offset + 30 + fields[-2] + fields[-1]
                require(data_offset + info.file_size <= directory, "ZIP member exceeds its archive bounds.")
                # ZipFile checks the local filename and member overlap without reading RAM.
                with self._zip.open(info):
                    pass
                occupied.append((info.header_offset, data_offset + info.file_size))
                if info.filename == "memory.bin":
                    self._memory_info, self._memory_offset = info, data_offset
                elif info.filename == "manifest.json":
                    require(info.file_size <= MAX_MANIFEST_BYTES, "Manifest exceeds the 32 MiB limit.")
                else:
                    require(info.file_size <= MAX_MAP_BYTES, "Raw maps metadata exceeds the 32 MiB limit.")
            occupied.sort()
            require(all(left[1] <= right[0] for left, right in zip(occupied, occupied[1:])),
                    "ZIP members overlap.")
            with self._zip.open("manifest.json") as manifest:
                raw = manifest.read(MAX_MANIFEST_BYTES + 1)
            require(len(raw) <= MAX_MANIFEST_BYTES, "Manifest exceeds the 32 MiB limit.")
            check_json_budget(raw)
            self.manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                                       parse_constant=invalid_constant)
            self._validate_manifest()
        except InspectError:
            self.close()
            raise
        except (zipfile.BadZipFile, struct.error, RecursionError, ValueError, NotImplementedError) as exc:
            self.close()
            raise InspectError("INVALID_ARCHIVE", f"Invalid snapshot archive: {exc}.") from exc
        except BaseException:
            self.close()
            raise

    def close(self):
        if self._zip is not None:
            self._zip.close()
        self._stream.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _validate_manifest(self):
        report = self.manifest
        require(isinstance(report, dict), "Manifest must be an object.")
        require(report.get("format") == "tft-ram-snapshot" and type(report.get("format_version")) is int and
                report["format_version"] == 1 and report.get("kind") == "process_full", "Unsupported snapshot format.")
        require(report.get("memory_file") == "memory.bin" and report.get("non_atomic") is True,
                "Invalid memory member or non-atomic declaration.")
        require(report.get("scope") == "all_readable_mappings_at_start", "Unsupported snapshot scope.")
        for field in ("requested_bytes", "bytes", "missing_bytes", "excluded_bytes"):
            integer(report.get(field), field)
        require(report["bytes"] <= report["requested_bytes"] and
                report["missing_bytes"] == report["requested_bytes"] - report["bytes"], "Inconsistent snapshot byte totals.")
        require(report["bytes"] == self._memory_info.file_size, "memory.bin length disagrees with the manifest.")
        require(isinstance(report.get("memory_sha256"), str) and SHA256.fullmatch(report["memory_sha256"]),
                "Invalid memory_sha256.")
        for field in ("identity_verified", "mapping_verified", "verified_file"):
            require(type(report.get(field)) is bool, f"Invalid {field} flag.")
        require(report.get("status") in ("complete", "partial", "failed", "cancelled"), "Invalid capture status.")
        if report["status"] == "complete":
            require(report["missing_bytes"] == 0 and report.get("error") is None and all(report[field] for field in
                    ("identity_verified", "mapping_verified", "verified_file")), "A complete capture must be verified and contain every requested byte.")
        error_text(report.get("error"), "capture error")
        process = report.get("process")
        require(isinstance(process, dict), "Invalid process identity.")
        integer(process.get("pid"), "PID", 1, 4194304)
        name, ticks = process.get("name"), process.get("start_time_ticks")
        require(isinstance(name, str) and 0 < len(name) <= 512 and not any(c in name for c in "\0\r\n"), "Invalid process name.")
        require(isinstance(ticks, str) and len(ticks) <= 20 and DECIMAL.fullmatch(ticks) and int(ticks) <= MAX_ADDRESS,
                "Invalid process start time.")
        regions, raw_segments, chunks = (report.get(field) for field in ("regions", "segments", "chunks"))
        for label, records in (("regions", regions), ("segments", raw_segments), ("chunks", chunks)):
            require(isinstance(records, list) and len(records) <= MAX_RECORDS, f"Invalid or oversized {label} list.")
        require(bool(regions), "Manifest has no initial process mappings.")
        self.regions, self.segments, self.runs = [], [], []
        by_index, cursors, captured = {}, {}, {}
        previous_end = requested = excluded = 0
        for region in regions:
            require(isinstance(region, dict), "Invalid region record.")
            index = integer(region.get("index"), "mapping index")
            require(index not in by_index, "Duplicate mapping index.")
            start, end = address(region.get("start"), "region start"), address(region.get("end"), "region end")
            require(previous_end <= start < end, "Regions overlap, are unsorted or are empty.")
            previous_end = end
            size = integer(region.get("bytes"), "region bytes")
            require(size == end - start, "Region bytes disagree with its virtual range.")
            readable = region.get("readable")
            permissions = region.get("permissions")
            require(type(readable) is bool and isinstance(permissions, str) and re.fullmatch(r"[r-][w-][x-][ps]", permissions) and
                    readable == permissions.startswith("r"), "Invalid region permissions or readable flag.")
            for field in ("requested_bytes", "captured_bytes", "missing_bytes"):
                integer(region.get(field), f"region {field}")
            require(region["requested_bytes"] == (size if readable else 0) and
                    region["captured_bytes"] <= region["requested_bytes"] and
                    region["missing_bytes"] == region["requested_bytes"] - region["captured_bytes"], "Inconsistent region byte totals.")
            require(region.get("status") in ("complete", "partial", "failed") if readable else region.get("status") == "excluded",
                    "Invalid region status.")
            if region["status"] == "complete":
                require(region["missing_bytes"] == 0 and region.get("error") is None and region.get("mapping_verified") is not False,
                        "Complete region contains missing bytes or failed verification.")
            error_text(region.get("error"), "region error")
            require(isinstance(region.get("mapping_id"), str) and SHA256.fullmatch(region["mapping_id"]), "Invalid mapping identity.")
            if "mapping_verified" in region:
                require(type(region["mapping_verified"]) is bool, "Invalid mapping verification flag.")
            pathname = region.get("pathname")
            require(isinstance(pathname, str) and len(pathname) <= MAX_MAP_BYTES and "\0" not in pathname, "Invalid mapping pathname.")
            address(region.get("file_offset"), "mapping file offset")
            require(isinstance(region.get("device"), str) and re.fullmatch(r"[0-9a-fA-F]+:[0-9a-fA-F]+", region["device"]), "Invalid mapping device.")
            inode = region.get("inode")
            require(isinstance(inode, str) and len(inode) <= 20 and DECIMAL.fullmatch(inode) and int(inode) <= MAX_ADDRESS,
                    "Invalid mapping inode.")
            by_index[index] = region
            cursors[index], captured[index] = start, 0
            requested += region["requested_bytes"]
            excluded += 0 if readable else size
            self.regions.append((start, end, region))
        require(requested == report["requested_bytes"] and excluded == report["excluded_bytes"], "Region totals disagree with the manifest.")
        packed = 0
        previous_address = 0
        for record in raw_segments:
            require(isinstance(record, dict), "Invalid segment record.")
            index = integer(record.get("mapping_index"), "segment mapping index")
            region = by_index.get(index)
            require(region is not None and region["readable"], "Segment does not belong to a readable mapping.")
            start = address(record.get("address"), "segment address")
            length = integer(record.get("requested_bytes"), "segment requested bytes", 1)
            size = integer(record.get("bytes"), "segment bytes", 0, length)
            offset = integer(record.get("file_offset"), "segment file offset")
            require(previous_address <= start and start == cursors[index] and length <= int(region["end"], 16) - start,
                    "Segments overlap, are unsorted or leave undeclared holes.")
            require(offset == packed, "Segment file offsets must exactly cover packed memory.bin.")
            reason = error_text(record.get("error"), "segment error")
            require(size == length or reason is not None, "Missing segment bytes require an explicit reason.")
            if "errno" in record:
                integer(record["errno"], "segment errno", 0, 65535)
            segment = Segment(index, start, length, size, offset, reason)
            self.segments.append(segment)
            cursors[index] += length
            captured[index] += size
            packed += size
            previous_address = start + length
            if size:
                last = self.runs[-1] if self.runs else None
                if last and last.address + last.size == start and last.offset + last.size == offset:
                    self.runs[-1] = MemoryRun(last.address, last.size + size, last.offset)
                else:
                    self.runs.append(MemoryRun(start, size, offset))
        require(packed == report["bytes"], "Segment byte total disagrees with memory.bin.")
        for start, end, region in self.regions:
            index = region["index"]
            require(cursors[index] == (end if region["readable"] else start) and captured[index] == region["captured_bytes"],
                    "Segments do not fully describe each readable mapping.")
        # Chunks are capture provenance, not the source of virtual/file offsets.
        # Do not trust or dereference paths carried in this detail data.
        require(all(isinstance(chunk, dict) for chunk in chunks), "Invalid chunk provenance.")

    def _base(self, command):
        report = self.manifest
        return {"ok": True, "command": command, "format": report["format"], "format_version": 1,
                "process": report["process"], "capture_status": report["status"], "capture_error": report.get("error"),
                "non_atomic": True, "identity_verified": report["identity_verified"],
                "mapping_verified": report["mapping_verified"], "capture_transfer_verified": report["verified_file"],
                "memory_sha256_verified": None}

    def _blocks(self, offset, length):
        require(0 <= offset <= self.manifest["bytes"] and 0 <= length <= self.manifest["bytes"] - offset,
                "Read exceeds packed memory bounds.")
        self._stream.seek(self._memory_offset + offset)
        while length:
            block = self._stream.read(min(STREAM_BYTES, length))
            if not block:
                raise InspectError("TRUNCATED_MEMORY", "The archive changed or memory.bin is truncated.")
            length -= len(block)
            yield block

    def summary(self, verify=False):
        report = self.manifest
        result = {**self._base("summary"), "scope": report["scope"],
                  **{field: report[field] for field in ("requested_bytes", "bytes", "missing_bytes", "excluded_bytes", "memory_sha256")},
                  "regions": len(self.regions), "readable_regions": sum(region["readable"] for _, _, region in self.regions),
                  "segments": len(self.segments), "contiguous_memory_runs": len(self.runs), "chunks": len(report["chunks"])}
        if verify:
            digest, crc = hashlib.sha256(), 0
            for block in self._blocks(0, report["bytes"]):
                digest.update(block)
                crc = zlib.crc32(block, crc)
            result["actual_memory_sha256"] = digest.hexdigest()
            result["memory_sha256_verified"] = digest.hexdigest() == report["memory_sha256"]
            result["memory_crc32_verified"] = crc == self._memory_info.CRC
            if not result["memory_sha256_verified"] or not result["memory_crc32_verified"]:
                result.update(ok=False, error={"code": "MEMORY_INTEGRITY_MISMATCH", "message": "memory.bin does not match its declared SHA-256 or ZIP CRC32."})
        return result

    def find(self, pattern, limit=100):
        if not isinstance(pattern, bytes) or not 1 <= len(pattern) <= MAX_PATTERN_BYTES:
            raise InspectError("INVALID_ARGUMENT", f"Pattern must contain 1 to {MAX_PATTERN_BYTES} bytes.")
        if type(limit) is not int or not 1 <= limit <= MAX_HITS:
            raise InspectError("INVALID_ARGUMENT", f"Limit must be between 1 and {MAX_HITS}.")
        hits, scanned = [], 0
        result = {**self._base("find"), "pattern_hex": pattern.hex(), "pattern_bytes": len(pattern),
                  "limit": limit, "hits": hits, "search_complete": True, "stopped_at_limit": False}
        for run in self.runs:
            carry, consumed = b"", 0
            for block in self._blocks(run.offset, run.size):
                buffer = carry + block
                origin = consumed - len(carry)
                position = buffer.find(pattern)
                while position >= 0:
                    relative = origin + position
                    hits.append({"address": hex(run.address + relative), "file_offset": run.offset + relative})
                    if len(hits) == limit:
                        result.update(search_complete=False, stopped_at_limit=True, scanned_bytes=scanned + len(block), hit_count=len(hits))
                        return result
                    position = buffer.find(pattern, position + 1)
                consumed += len(block)
                scanned += len(block)
                carry = buffer[-(len(pattern) - 1):] if len(pattern) > 1 else b""
        result.update(scanned_bytes=scanned, hit_count=len(hits))
        return result

    def _parts(self, start, end):
        """Yield each available span or declared/unmapped hole in address order."""
        cursor = start
        segment_index = 0
        for region_start, region_end, region in self.regions:
            if region_end <= cursor:
                continue
            if region_start >= end:
                break
            if cursor < region_start:
                stop = min(region_start, end)
                yield cursor, stop, None, "UNMAPPED_ADDRESS"
                cursor = stop
            if cursor >= end:
                break
            stop = min(region_end, end)
            if not region["readable"]:
                yield cursor, stop, None, "EXCLUDED_MAPPING"
                cursor = stop
                continue
            while segment_index < len(self.segments) and self.segments[segment_index].address + self.segments[segment_index].requested <= cursor:
                segment_index += 1
            while cursor < stop:
                segment = self.segments[segment_index]
                success_end = segment.address + segment.size
                segment_end = segment.address + segment.requested
                if cursor < success_end:
                    part_end = min(success_end, stop)
                    yield cursor, part_end, segment.offset + cursor - segment.address, None
                    cursor = part_end
                if cursor < min(segment_end, stop):
                    part_end = min(segment_end, stop)
                    yield cursor, part_end, None, segment.error
                    cursor = part_end
                if cursor >= segment_end:
                    segment_index += 1
        if cursor < end:
            yield cursor, end, None, "UNMAPPED_ADDRESS"

    def read(self, start, length):
        if type(start) is not int or not 0 <= start <= MAX_ADDRESS or type(length) is not int or not 1 <= length <= MAX_READ_BYTES or length > MAX_ADDRESS + 1 - start:
            raise InspectError("INVALID_ARGUMENT", f"Read requires a 64-bit address and 1 to {MAX_READ_BYTES} bytes without address overflow.")
        result = {**self._base("read"), "address": hex(start), "length": length}
        missing, missing_count, missing_bytes = [], 0, 0
        for begin, end, offset, reason in self._parts(start, start + length):
            if offset is None:
                missing_count += 1
                missing_bytes += end - begin
                if len(missing) < MAX_MISSING_RANGES:
                    missing.append({"address": hex(begin), "end": hex(end), "bytes": end - begin, "reason": reason})
        if missing_count:
            result.update(ok=False, available_bytes=length - missing_bytes, missing_bytes=missing_bytes,
                          missing=missing, missing_range_count=missing_count, missing_truncated=missing_count > len(missing),
                          error={"code": "MISSING_MEMORY", "message": "The requested virtual range contains bytes absent from this snapshot."})
            return result
        data = bytearray()
        for begin, end, offset, _ in self._parts(start, start + length):
            for block in self._blocks(offset, end - begin):
                data.extend(block)
        result.update(bytes=len(data), data_hex=data.hex())
        return result


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise InspectError("INVALID_ARGUMENT", message)


def argument_parser():
    parser = JsonArgumentParser(description=__doc__)
    parser.add_argument("archive", help="Path to one .tftsnap ZIP64 archive")
    commands = parser.add_subparsers(dest="command", required=True)
    summary = commands.add_parser("summary", help="Describe the capture and optionally verify memory integrity")
    summary.add_argument("--verify", action="store_true", help="Stream all memory bytes to verify SHA-256 and CRC32")
    find = commands.add_parser("find", help="Find UTF-8 text or hexadecimal bytes at their original virtual addresses")
    pattern = find.add_mutually_exclusive_group(required=True)
    pattern.add_argument("--text", help="UTF-8 text to search for")
    pattern.add_argument("--hex", dest="hex_pattern", help='Hexadecimal bytes, e.g. "54 46 54"')
    find.add_argument("--limit", type=int, default=100, help=f"Maximum reported hits (1-{MAX_HITS}, default 100)")
    read = commands.add_parser("read", help="Read a bounded virtual range, failing explicitly if any bytes are missing")
    read.add_argument("--address", required=True, help="Original hexadecimal virtual address, including 0x")
    read.add_argument("--length", type=int, required=True, help=f"Bytes to read (1-{MAX_READ_BYTES})")
    return parser


def main(argv=None):
    command = None
    try:
        args = argument_parser().parse_args(argv)
        command = args.command
        pattern = None
        if command == "find":
            if args.text is not None:
                pattern = args.text.encode("utf-8")
            else:
                try:
                    pattern = bytes.fromhex(args.hex_pattern)
                except ValueError as exc:
                    raise InspectError("INVALID_ARGUMENT", "--hex must contain complete hexadecimal bytes.") from exc
            if not 1 <= len(pattern) <= MAX_PATTERN_BYTES or not 1 <= args.limit <= MAX_HITS:
                raise InspectError("INVALID_ARGUMENT", f"Use a 1-{MAX_PATTERN_BYTES} byte pattern and a 1-{MAX_HITS} hit limit.")
        start = None
        if command == "read":
            if not HEX_ADDRESS.fullmatch(args.address) or not 1 <= args.length <= MAX_READ_BYTES:
                raise InspectError("INVALID_ARGUMENT", f"Use a hexadecimal 64-bit address and length 1-{MAX_READ_BYTES}.")
            start = int(args.address, 16)
            if args.length > MAX_ADDRESS + 1 - start:
                raise InspectError("INVALID_ARGUMENT", "Read range overflows a 64-bit address.")
        with SnapshotArchive(args.archive) as archive:
            if command == "summary":
                result = archive.summary(args.verify)
            elif command == "find":
                result = archive.find(pattern, args.limit)
            else:
                result = archive.read(start, args.length)
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        return 0 if result["ok"] else 1
    except InspectError as exc:
        print(json.dumps({"ok": False, "command": command, "error": exc.as_dict()}, ensure_ascii=False))
        return 2 if exc.code == "INVALID_ARGUMENT" else 1
    except (OSError, ValueError, OverflowError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "command": command, "error": {"code": "READ_ERROR", "message": str(exc)}}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
