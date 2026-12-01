"""Write snapshot archives and inspect V1, V2, and V3 offline."""
import argparse
from collections import Counter
import errno
from hashlib import sha256
import json
from pathlib import Path
from zipfile import BadZipFile, ZIP_STORED, ZipFile

MAX_METADATA = 32 * 1024 * 1024
MAX_IMPORTED_PAYLOAD = 8 * 1024 * 1024
MAX_DEBUG_PAYLOAD = 4 * 1024 * 1024
MAX_FULL_PAYLOAD = 1024**3
COPY_CHUNK = 1024 * 1024


def encode(value):
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")


def snapshot_stats(regions, captured_bytes, *, inventory_complete=False):
    totals = {field: Counter() for field in ("permissions", "backing", "sharing", "status")}
    for row in regions:
        for field, counts in totals.items():
            counts[row[field]] += row["size"]
    eligible = sum(row["requested_bytes"] for row in regions)
    mapped = sum(totals["permissions"].values())
    eligible_mappings = sum(row["eligible"] for row in regions)
    captured_mappings = sum(row["status"] == "captured" for row in regions)
    attempts_known = bool(regions) and all("attempted" in row for row in regions)
    unread_attempts = sum(row["requested_bytes"] for row in regions if row.get("attempted") is False)
    return dict(total_mappings=len(regions),
                 readable_mappings=sum(row["permissions"].startswith("r") for row in regions),
                 eligible_mappings=eligible_mappings,
                 captured_mappings=captured_mappings,
                 attempted_mappings=(sum(row["attempted"] for row in regions)
                                     if attempts_known else None),
                 not_attempted_mapping_bytes=unread_attempts if attempts_known else None,
                 faulted_mappings=sum(row["reason"] == "mapping_fault" for row in regions),
                 denied_mappings=sum(row["reason"] == "permission_denied" and
                                     row.get("attempted", row["status"] != "not_attempted") for row in regions),
                 eligible_mapping_coverage=captured_mappings / eligible_mappings if eligible_mappings else None,
                 partial_mappings=sum(row["status"] == "partial" for row in regions),
                 missing_mappings=sum(row["eligible"] and not row["captured_bytes"] for row in regions),
                 status_counts=dict(Counter(row["status"] for row in regions)),
                 mapped_bytes=mapped,
                 readable_flag_bytes=sum(row["size"] for row in regions if row["permissions"].startswith("r")),
                 outside_capture_scope_bytes=mapped - eligible,
                 inventory_complete=bool(inventory_complete),
                 total_mapped_mapping_coverage=captured_mappings / len(regions) if inventory_complete and regions else None,
                 total_mapped_byte_coverage=captured_bytes / mapped if inventory_complete and mapped else None,
                 **{f"bytes_by_{field}": dict(counts) for field, counts in totals.items()},
                 eligible_bytes=eligible, captured_bytes=captured_bytes,
                 eligible_missing_bytes=eligible - captured_bytes,
                 coverage=captured_bytes / eligible if eligible else None)


def stream_digest(stream):
    digest = sha256()
    for block in iter(lambda: stream.read(COPY_CHUNK), b""):
        digest.update(block)
    return digest.hexdigest()


def missing_ranges(regions):
    return [
        {"start": format(int(row["start"], 16) + row["captured_bytes"], "x"),
         "end": row["end"], "bytes": row["requested_bytes"] - row["captured_bytes"],
         "reason": row["reason"]}
        for row in regions if row["requested_bytes"] > row["captured_bytes"]
    ]


def write_snapshot(path, manifest, payload, regions, maps, *, kind="owned_fixture", max_archive_bytes=None):
    streamed = isinstance(payload, Path)
    length = payload.stat().st_size if streamed else len(payload)
    if streamed and (kind != "root_app_process" or length > MAX_FULL_PAYLOAD):
        raise ValueError("Unsupported V3 snapshot payload.")
    missing = missing_ranges(regions)
    stats = snapshot_stats(regions, length, inventory_complete=manifest.get("process", {}).get("inventory_complete", False))
    if sum(row["captured_bytes"] for row in regions) != length:
        raise ValueError("Snapshot byte accounting does not match the payload.")
    if manifest.get("status") == "complete" and (missing or not length):
        raise ValueError("Complete snapshots require all requested bytes.")
    manifest = dict(manifest, format="tft-ram-snapshot", format_version=3 if streamed else 2, kind=kind,
                    memory_file="memory.bin", stats=stats)
    members = {
        "manifest.json": encode(manifest), "maps.txt": maps.encode("utf-8"),
        "regions.json": encode(regions), "missing_ranges.json": encode(missing),
        "capture_stats.json": encode(stats),
    }
    hashes = {name: sha256(data).hexdigest() for name, data in members.items()}
    if not streamed:
        hashes["memory.bin"] = sha256(payload).hexdigest()
    else:
        hashes["memory.bin"] = "0" * 64
    if max_archive_bytes is not None and length + sum(map(len, members.values())) + len(encode(hashes)) > max_archive_bytes:
        raise OSError(errno.EFBIG, "Snapshot exceeds remaining session storage.")
    pending = path.with_suffix(".tmp")
    try:
        with ZipFile(pending, "x", compression=ZIP_STORED) as archive:
            for name, data in members.items():
                archive.writestr(name, data)
            if not streamed:
                archive.writestr("memory.bin", payload)
            else:
                digest = sha256()
                written = 0
                with payload.open("rb") as source, archive.open("memory.bin", "w") as destination:
                    for block in iter(lambda: source.read(COPY_CHUNK), b""):
                        written += len(block)
                        if written > length or (max_archive_bytes is not None and
                                                archive.fp.tell() + len(block) > max_archive_bytes):
                            raise OSError(errno.EFBIG, "Snapshot exceeds remaining session storage.")
                        destination.write(block)
                        digest.update(block)
                if written != length:
                    raise ValueError("Snapshot payload changed while writing the archive.")
                hashes["memory.bin"] = digest.hexdigest()
            archive.writestr("integrity.json", encode(hashes))
        if max_archive_bytes is not None and pending.stat().st_size > max_archive_bytes:
            raise OSError(errno.EFBIG, "Snapshot exceeds remaining session storage.")
        opened = inspect_snapshot(pending, preview_limit=0)
        if not opened["verified"]:
            raise ValueError("Integrity check failed after writing the snapshot.")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    return manifest


def inspect_snapshot(path, *, preview_limit=32, view=None):
    with ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Archive contains duplicate members.")

        def read_json(name):
            if archive.getinfo(name).file_size > MAX_METADATA:
                raise ValueError("Snapshot metadata exceeds the inspection limit.")
            return json.loads(archive.read(name))

        manifest = read_json("manifest.json")
        version = manifest.get("format_version")
        if manifest.get("format") != "tft-ram-snapshot" or type(version) is not int or version not in (1, 2, 3):
            raise ValueError("Unsupported snapshot format.")

        memory_size = archive.getinfo("memory.bin").file_size
        if version in (2, 3):
            members = {"manifest.json", "memory.bin", "maps.txt", "regions.json",
                       "missing_ranges.json", "capture_stats.json"}
            hashes = read_json("integrity.json")
            limit = {"owned_fixture": 2 * 65536, "imported_memory": MAX_IMPORTED_PAYLOAD,
                     "debug_process": MAX_DEBUG_PAYLOAD, "root_app_process": MAX_DEBUG_PAYLOAD,
                     "root_owned_child": 4096}.get(manifest.get("kind"))
            if version == 3:
                limit = MAX_FULL_PAYLOAD if (manifest.get("kind") == "root_app_process" and
                                              archive.getinfo("memory.bin").compress_type == ZIP_STORED) else None
            if (set(hashes) != members or set(names) != members | {"integrity.json"}
                    or limit is None or memory_size > limit
                    or any(archive.getinfo(name).file_size > MAX_METADATA for name in members - {"memory.bin"})):
                raise ValueError("Unsupported snapshot archive layout.")
            verified = True
            for name in members:
                with archive.open(name) as member:
                    verified &= stream_digest(member) == hashes[name]
            regions = read_json("regions.json")
            missing = read_json("missing_ranges.json")
            preview_ranges = [(row, row["payload_offset"], row["captured_bytes"]) for row in regions
                              if row["captured_bytes"]]
            if version == 3:
                cursor = 0
                end = 0
                for row in regions:
                    requested, got, size = row["requested_bytes"], row["captured_bytes"], row["size"]
                    first, last = int(row["start"], 16), int(row["end"], 16)
                    if (type(size) is not int or type(requested) is not int or type(got) is not int
                            or first < end or not 0 <= first < last or last - first != size
                            or not 0 <= got <= requested <= size or requested != (size if row["eligible"] else 0)
                            or ("attempted" in row and type(row["attempted"]) is not bool)
                            or (got and row.get("attempted") is False)
                            or (row["status"] == "captured" and (not got or got != requested))):
                        raise ValueError("Invalid V3 mapping coverage.")
                    end = last
                for _, offset, size in preview_ranges:
                    if type(size) is not int or size <= 0 or type(offset) is not int or offset != cursor:
                        raise ValueError("Invalid V3 snapshot payload range.")
                    cursor += size
                stats = manifest["stats"]
                expected_stats = snapshot_stats(regions, memory_size,
                                                inventory_complete=manifest.get("process", {}).get("inventory_complete", False))
                if (cursor != memory_size or missing != missing_ranges(regions)
                        or stats != read_json("capture_stats.json")
                        or any(key not in expected_stats or expected_stats[key] != value for key, value in stats.items())
                        or any(key not in stats for key in ("captured_bytes", "eligible_bytes", "total_mappings"))
                        or ((manifest.get("status") == "complete" or manifest.get("capture_result") == "FULL_READABLE")
                            and (missing or not cursor or not expected_stats["inventory_complete"]))):
                    raise ValueError("Invalid V3 snapshot byte accounting.")
        else:
            if manifest.get("kind") != "process_full" or memory_size != manifest.get("bytes"):
                raise ValueError("Unsupported V1 archive layout.")
            with archive.open("memory.bin") as memory:
                digest = sha256()
                for block in iter(lambda: memory.read(1024 * 1024), b""):
                    digest.update(block)
            verified = digest.hexdigest() == manifest.get("memory_sha256")
            regions = manifest["regions"]
            by_index = {row["index"]: row for row in regions}
            preview_ranges = []
            missing = []
            for segment in manifest["segments"]:
                actual = segment["bytes"]
                row = by_index[segment["mapping_index"]]
                if actual and "preview" not in row:
                    preview_ranges.append((row, segment["file_offset"], actual))
                    row["preview"] = ""
                if actual < segment["requested_bytes"]:
                    start = int(segment["address"], 16)
                    missing.append(dict(start=format(start + actual, "x"),
                                        end=format(start + segment["requested_bytes"], "x"),
                                        reason=segment["error"], bytes=segment["requested_bytes"] - actual))
        hex_view = None
        if verified and (preview_limit or view):
            with archive.open("memory.bin") as memory:
                if view:
                    if version not in (2, 3):
                        raise ValueError("Region paging requires a V2 or V3 archive.")
                    address, skip = view
                    selection = next(((row, offset, size) for row, offset, size in preview_ranges
                                      if int(row["start"], 16) == address), None)
                    if not selection or not 0 <= skip < selection[2]:
                        raise ValueError("Offset is outside captured data.")
                    _, offset, size = selection
                    if type(offset) is not int or not 0 <= offset < offset + size <= memory_size:
                        raise ValueError("Invalid snapshot payload range.")
                    memory.seek(offset + skip)
                    block = memory.read(min(256, size - skip))
                    hex_view = dict(start=format(address + skip, "x"), offset=skip, total=size, hex=block.hex(" "))
                for row, offset, size in sorted(preview_ranges, key=lambda sample: sample[1]):
                    if type(offset) is not int or type(size) is not int or not 0 <= offset < offset + size <= memory_size:
                        raise ValueError("Invalid snapshot payload range.")
                    if preview_limit:
                        memory.seek(offset)
                        row["preview"] = memory.read(min(size, preview_limit)).hex(" ")
        return dict(manifest=manifest, regions=regions, missing_ranges=missing, verified=verified, view=hex_view)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    try:
        result = inspect_snapshot(args.snapshot)
    except (BadZipFile, KeyError, TypeError, OSError, ValueError) as exc:
        parser.exit(2, f"Invalid snapshot: {exc}\n")
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
