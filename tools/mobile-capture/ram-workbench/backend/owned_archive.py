"""Write V2 fixture archives and inspect V1/V2 archives offline."""
import argparse
import errno
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
from zipfile import BadZipFile, ZIP_STORED, ZipFile

MAX_METADATA = 32 * 1024 * 1024


def encode(value):
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")


def snapshot_stats(regions, captured_bytes):
    totals = {field: Counter() for field in ("permissions", "backing", "sharing", "status")}
    for row in regions:
        for field, counts in totals.items():
            counts[row[field]] += row["size"]
    eligible = sum(row["requested_bytes"] for row in regions)
    return dict(total_mappings=len(regions),
                 readable_mappings=sum(row["permissions"].startswith("r") for row in regions),
                 eligible_mappings=sum(row["eligible"] for row in regions),
                 captured_mappings=sum(row["status"] == "captured" for row in regions),
                 partial_mappings=sum(row["status"] == "partial" for row in regions),
                 missing_mappings=sum(row["eligible"] and not row["captured_bytes"] for row in regions),
                 status_counts=dict(Counter(row["status"] for row in regions)),
                 mapped_bytes=sum(totals["permissions"].values()),
                 **{f"bytes_by_{field}": dict(counts) for field, counts in totals.items()},
                 eligible_bytes=eligible, captured_bytes=captured_bytes,
                 eligible_missing_bytes=eligible - captured_bytes,
                 coverage=captured_bytes / eligible if eligible else None)


def write_snapshot(path, manifest, payload, regions, maps, *, max_archive_bytes=None, disk_reserve=0):
    missing = [
        {"start": format(int(row["start"], 16) + row["captured_bytes"], "x"),
         "end": row["end"], "bytes": row["requested_bytes"] - row["captured_bytes"],
         "reason": row["reason"]}
        for row in regions if row["requested_bytes"] > row["captured_bytes"]
    ]
    stats = snapshot_stats(regions, len(payload))
    manifest = dict(manifest, format="tft-ram-snapshot", format_version=2, kind="owned_fixture",
                    memory_file="memory.bin", stats=stats)
    members = {
        "manifest.json": encode(manifest), "memory.bin": payload, "maps.txt": maps.encode("utf-8"),
        "regions.json": encode(regions), "missing_ranges.json": encode(missing),
        "capture_stats.json": encode(stats),
    }
    hashes = {name: sha256(data).hexdigest() for name, data in members.items()}
    members["integrity.json"] = encode(hashes)
    # ZIP_STORED does not compress members. Reserve extra room for ZIP/ZIP64
    # headers and the central directory before touching the disk.
    data_bytes = sum(len(data) for data in members.values())
    estimated_bytes = data_bytes + sum(512 + 2 * len(name) for name in members) + 4096
    if max_archive_bytes is not None and data_bytes > max_archive_bytes:
        raise OSError(errno.ENOSPC, "Snapshot exceeds remaining session budget")
    if disk_reserve and shutil.disk_usage(path.parent).free < disk_reserve + estimated_bytes:
        raise OSError(errno.ENOSPC, "Insufficient free space for snapshot and reserve")

    pending = path.with_suffix(".tmp")
    created = False
    try:
        # Own only a newly created temporary file; never delete an existing one.
        with pending.open("xb") as stream:
            created = True
            with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
                for name, data in members.items():
                    archive.writestr(name, data)
        actual_bytes = pending.stat().st_size
        if max_archive_bytes is not None and actual_bytes > max_archive_bytes:
            raise OSError(errno.ENOSPC, "Snapshot exceeds remaining session budget")
        if disk_reserve and shutil.disk_usage(path.parent).free < disk_reserve:
            raise OSError(errno.ENOSPC, "Snapshot would exhaust free-space reserve")
        opened = inspect_snapshot(pending)
        if not opened["verified"]:
            raise ValueError("Integrity check failed after writing the snapshot.")
        pending.replace(path)
    finally:
        if created:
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
        if manifest.get("format") != "tft-ram-snapshot" or type(version) is not int or version not in (1, 2):
            raise ValueError("Unsupported snapshot format.")

        memory_size = archive.getinfo("memory.bin").file_size
        if version == 2:
            members = {"manifest.json", "memory.bin", "maps.txt", "regions.json",
                       "missing_ranges.json", "capture_stats.json"}
            hashes = read_json("integrity.json")
            if (set(hashes) != members or set(names) != members | {"integrity.json"}
                    or manifest.get("kind") != "owned_fixture"
                    or memory_size > 2 * 65536
                    or any(archive.getinfo(name).file_size > MAX_METADATA for name in members - {"memory.bin"})):
                raise ValueError("Unsupported V2 archive layout.")
            verified = all(sha256(archive.read(name)).hexdigest() == hashes[name] for name in members)
            regions = read_json("regions.json")
            missing = read_json("missing_ranges.json")
            preview_ranges = [(row, row["payload_offset"], row["captured_bytes"]) for row in regions
                              if row["captured_bytes"]]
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
                    if version != 2:
                        raise ValueError("Region paging requires a V2 archive.")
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
