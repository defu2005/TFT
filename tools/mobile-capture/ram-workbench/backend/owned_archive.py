"""Write snapshot archives and inspect snapshot formats offline."""
import argparse
from collections import Counter
from contextlib import contextmanager, nullcontext
import errno
from hashlib import sha256
from io import BytesIO
import json
import os
import shutil
import time
from pathlib import Path
from tempfile import mkstemp
from types import SimpleNamespace
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from fixture_session import snapshot_path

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


def payload_ranges(row):
    if "captured_ranges" in row:
        ranges = row["captured_ranges"]
        if not isinstance(ranges, list):
            raise ValueError("Invalid sparse snapshot ranges.")
        return [(item["offset"], item["payload_offset"], item["bytes"]) for item in ranges]
    return [(0, row["payload_offset"], row["captured_bytes"])] if row["captured_bytes"] else []


def missing_ranges(regions):
    missing = []
    for row in regions:
        if row["captured_bytes"] == row["requested_bytes"]:
            continue
        start = int(row["start"], 16)
        cursor = 0
        for offset, _, size in payload_ranges(row):
            if offset > cursor:
                missing.append(dict(start=format(start + cursor, "x"), end=format(start + offset, "x"),
                                    bytes=offset - cursor, reason=row["reason"]))
            cursor = offset + size
        if row["requested_bytes"] > cursor:
            missing.append(dict(start=format(start + cursor, "x"), end=row["end"],
                                bytes=row["requested_bytes"] - cursor, reason=row["reason"]))
    return missing


def validate_region_layout(regions, memory_size):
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
            raise ValueError("Invalid snapshot mapping coverage.")
        end = last
        virtual_end = accounted = 0
        for offset, payload_offset, length in payload_ranges(row):
            if (type(offset) is not int or type(payload_offset) is not int or type(length) is not int
                    or not virtual_end <= offset < offset + length <= requested
                    or payload_offset != cursor):
                raise ValueError("Invalid snapshot payload range.")
            cursor += length
            accounted += length
            virtual_end = offset + length
        if accounted != got:
            raise ValueError("Invalid snapshot mapping byte accounting.")
    if cursor != memory_size:
        raise ValueError("Invalid snapshot byte accounting.")


def write_snapshot(path, manifest, payload, regions, maps, *, kind="owned_fixture", max_archive_bytes=None,
                   store=None, cancel=None, disk_reserve=0):
    streamed = isinstance(payload, Path)
    sparse = any("captured_ranges" in row for row in regions)
    if sparse and not streamed:
        raise ValueError("Sparse snapshots require a packed payload file.")
    length = payload.stat().st_size if streamed else len(payload)
    if streamed and (kind != "root_app_process" or (store is None and length > MAX_FULL_PAYLOAD)):
        raise ValueError("Unsupported V3 snapshot payload.")
    missing = missing_ranges(regions)
    stats = snapshot_stats(regions, length, inventory_complete=manifest.get("process", {}).get("inventory_complete", False))
    if sum(row["captured_bytes"] for row in regions) != length:
        raise ValueError("Snapshot byte accounting does not match the payload.")
    if manifest.get("status") == "complete" and (missing or not length):
        raise ValueError("Complete snapshots require all requested bytes.")
    manifest = dict(manifest, format="tft-ram-snapshot", format_version=4 if sparse else 3 if streamed else 2, kind=kind,
                    memory_file="memory.bin", stats=stats)
    members = {
        "manifest.json": encode(manifest), "maps.txt": maps.encode("utf-8"),
        "regions.json": encode(regions), "missing_ranges.json": encode(missing),
        "capture_stats.json": encode(stats),
    }
    if store is not None:
        if streamed:
            validate_region_layout(regions, length)
            if not stats["inventory_complete"] and (manifest.get("status") == "complete"
                                                    or manifest.get("capture_result") == "FULL_READABLE"):
                raise ValueError("Complete snapshots require the full mapping inventory.")
        if any(len(data) > MAX_METADATA for data in members.values()):
            raise ValueError("Snapshot metadata exceeds the inspection limit.")
        metadata = encode({name: value.decode("utf-8") for name, value in members.items()})
        with (payload.open("rb") if streamed else BytesIO(payload)) as source:
            report = store.save(f"{path.parent.name}/{path.stem}", source, metadata, length,
                                max_written=max_archive_bytes, cancel=cancel)
        manifest["storage"] = report
        return manifest
    hashes = {name: sha256(data).hexdigest() for name, data in members.items()}
    if not streamed:
        hashes["memory.bin"] = sha256(payload).hexdigest()
    else:
        hashes["memory.bin"] = "0" * 64
    if max_archive_bytes is not None and length + sum(map(len, members.values())) + len(encode(hashes)) > max_archive_bytes:
        raise OSError(errno.EFBIG, "Snapshot exceeds remaining session storage.")
    if disk_reserve and shutil.disk_usage(path.parent).free < disk_reserve + length + sum(map(len, members.values())) + 8192:
        raise OSError(errno.ENOSPC, "Snapshot would exhaust the free-space reserve.")
    descriptor, temporary = mkstemp(prefix=".snapshot-", suffix=".tmp", dir=path.parent)
    os.close(descriptor)
    pending = Path(temporary)
    try:
        with ZipFile(pending, "w", compression=ZIP_STORED) as archive:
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
        if disk_reserve and shutil.disk_usage(path.parent).free < disk_reserve:
            raise OSError(errno.ENOSPC, "Snapshot exhausted the free-space reserve.")
        opened = inspect_snapshot(pending, preview_limit=0)
        if not opened["verified"]:
            raise ValueError("Integrity check failed after writing the snapshot.")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    return manifest


class StoredArchive:
    """Present committed snapshot members to the existing Inspector and Diff."""
    def __init__(self, metadata, payload):
        self.payload = payload
        self.members = {name: value.encode("utf-8") for name, value in json.loads(metadata).items()}
        hashes = {name: sha256(data).hexdigest() for name, data in self.members.items()}
        self.members["integrity.json"] = encode(dict(hashes, **{"memory.bin": payload.digest.hex()}))

    def namelist(self):
        return [*self.members, "memory.bin"]

    def getinfo(self, name):
        size = self.payload.size if name == "memory.bin" else len(self.members[name])
        return SimpleNamespace(file_size=size, compress_type=ZIP_STORED)

    def read(self, name):
        return self.members[name]

    def open(self, name):
        if name == "memory.bin":
            self.payload.seek(0)
            return nullcontext(self.payload)
        return BytesIO(self.members[name])


def snapshot_exists(path, store=None):
    if path.is_file():
        return True
    if store is not None and store.contains(f"{path.parent.name}/{path.stem}"):
        return True
    return path.parent.is_dir() and any(path.parent.glob(f"{path.stem}.*.delta"))


@contextmanager
def open_snapshot(path, *, store=None):
    if not isinstance(path, Path) or path.is_file():
        with ZipFile(path) as archive:
            yield archive
    elif store is not None and store.contains(f"{path.parent.name}/{path.stem}"):
        with store.open(f"{path.parent.name}/{path.stem}") as (metadata, payload):
            yield StoredArchive(metadata, payload)
    elif snapshot_exists(path):
        with snapshot_path(path.parent, path.stem) as restored:
            if restored is None:
                raise FileNotFoundError("Snapshot is absent.")
            with ZipFile(restored) as archive:
                yield archive
    else:
        raise FileNotFoundError("Snapshot is absent.")


def export_snapshot(path, store, destination):
    """Reconstruct a portable ZIP without materializing its payload in host RAM."""
    deadline = time.monotonic() + 600
    with open_snapshot(path, store=store) as source, ZipFile(destination, "w", compression=ZIP_STORED) as archive:
        required = sum(source.getinfo(name).file_size for name in source.namelist()) + 65536
        if store and shutil.disk_usage(store.root).free - required < store.reserve_bytes:
            raise OSError(errno.ENOSPC, "Not enough disk space for portable snapshot export.")
        for name in source.namelist():
            if name != "memory.bin":
                archive.writestr(name, source.read(name))
        expected = json.loads(source.read("integrity.json"))["memory.bin"]
        with source.open("memory.bin") as payload, archive.open("memory.bin", "w", force_zip64=True) as member:
            digest = sha256()
            for block in iter(lambda: payload.read(COPY_CHUNK), b""):
                if time.monotonic() >= deadline:
                    raise TimeoutError("Portable snapshot export timed out.")
                member.write(block)
                digest.update(block)
            if digest.hexdigest() != expected:
                raise ValueError("Reconstructed snapshot did not match SHA-256.")


def inspect_snapshot(path, *, preview_limit=32, view=None, store=None):
    with open_snapshot(path, store=store) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Archive contains duplicate members.")

        def read_json(name):
            if archive.getinfo(name).file_size > MAX_METADATA:
                raise ValueError("Snapshot metadata exceeds the inspection limit.")
            return json.loads(archive.read(name))

        manifest = read_json("manifest.json")
        version = manifest.get("format_version")
        if manifest.get("format") != "tft-ram-snapshot" or type(version) is not int or version not in (1, 2, 3, 4):
            raise ValueError("Unsupported snapshot format.")

        memory_size = archive.getinfo("memory.bin").file_size
        if version in (2, 3, 4):
            members = {"manifest.json", "memory.bin", "maps.txt", "regions.json",
                       "missing_ranges.json", "capture_stats.json"}
            hashes = read_json("integrity.json")
            limit = {"owned_fixture": 2 * 65536, "imported_memory": MAX_IMPORTED_PAYLOAD,
                     "debug_process": MAX_DEBUG_PAYLOAD, "root_app_process": MAX_DEBUG_PAYLOAD,
                     "root_owned_child": 4096}.get(manifest.get("kind"))
            if version in (3, 4):
                limit = MAX_FULL_PAYLOAD if (manifest.get("kind") == "root_app_process" and
                                              archive.getinfo("memory.bin").compress_type == ZIP_STORED) else None
            if isinstance(archive, StoredArchive) and limit is not None:
                limit = max(limit, memory_size)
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
            if version != 4 and any("captured_ranges" in row for row in regions):
                raise ValueError("Sparse ranges require Archive V4.")
            if version in (3, 4):
                validate_region_layout(regions, memory_size)
                stats = manifest["stats"]
                expected_stats = snapshot_stats(regions, memory_size,
                                                inventory_complete=manifest.get("process", {}).get("inventory_complete", False))
                if (missing != missing_ranges(regions)
                        or stats != read_json("capture_stats.json")
                        or any(key not in expected_stats or expected_stats[key] != value for key, value in stats.items())
                        or any(key not in stats for key in ("captured_bytes", "eligible_bytes", "total_mappings"))
                        or ((manifest.get("status") == "complete" or manifest.get("capture_result") == "FULL_READABLE")
                            and (missing or not memory_size or not expected_stats["inventory_complete"]))):
                    raise ValueError("Invalid snapshot byte accounting.")
            preview_ranges = [(row, relative, offset, size) for row in regions
                              for relative, offset, size in payload_ranges(row)]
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
                    preview_ranges.append((row, 0, segment["file_offset"], actual))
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
                    if version not in (2, 3, 4):
                        raise ValueError("Region paging requires Archive V2 or later.")
                    address, skip = view
                    selection = next(((row, offset, size) for row, relative, offset, size in preview_ranges
                                      if int(row["start"], 16) + relative == address), None)
                    if not selection or not 0 <= skip < selection[2]:
                        raise ValueError("Offset is outside captured data.")
                    _, offset, size = selection
                    if type(offset) is not int or not 0 <= offset < offset + size <= memory_size:
                        raise ValueError("Invalid snapshot payload range.")
                    memory.seek(offset + skip)
                    block = memory.read(min(256, size - skip))
                    hex_view = dict(start=format(address + skip, "x"), offset=skip, total=size, hex=block.hex(" "))
                previewed = set()
                for row, _, offset, size in sorted(preview_ranges, key=lambda sample: sample[2]):
                    if type(offset) is not int or type(size) is not int or not 0 <= offset < offset + size <= memory_size:
                        raise ValueError("Invalid snapshot payload range.")
                    if preview_limit and id(row) not in previewed:
                        previewed.add(id(row))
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
