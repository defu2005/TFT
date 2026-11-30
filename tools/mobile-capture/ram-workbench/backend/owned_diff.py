"""Compare verified archives without treating holes as changed bytes."""
import argparse
from collections import defaultdict
import json
from itertools import groupby, pairwise
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from owned_archive import inspect_snapshot


def load(path):
    inspected = inspect_snapshot(path)
    manifest = inspected["manifest"]
    if not inspected["verified"] or manifest["format_version"] != 2:
        raise ValueError("Diff requires a verified V2 archive.")
    with ZipFile(path) as archive:
        memory = archive.read("memory.bin")
        offsets = {}
        for line in archive.read("maps.txt").decode().splitlines():
            address, _, offset, *_ = line.split(maxsplit=5)
            offsets[address.split("-")[0]] = offset
    return manifest, inspected["regions"], memory, offsets


def mapping_keys(rows, offsets, same_invocation, use_addresses=False):
    matches = defaultdict(list)
    for row in rows:
        name = row["pathname"]
        if use_addresses:
            key = ("addressed", row["start"], row["permissions"], name, offsets.get(row["start"]))
        elif row["eligible"]:
            key = ("buffer", row["permissions"][:2])
        elif row["reason"] == "no_read_permission":
            key = ("guard", "PROT_NONE")
        elif same_invocation:
            key = ("address", row["start"])
        elif name:
            if re.fullmatch(r"/data/local/tmp/tft-owned-v2-[a-f0-9]{32}", name):
                name = "permission-probe-arm64"
            key = ("named", name, offsets.get(row["start"]))
        else:
            key = ("anonymous",)
        matches[key].append(row)
    return matches


def diff_snapshots(left_path, right_path):
    left, left_rows, old_bytes, old_offsets = load(left_path)
    right, right_rows, new_bytes, new_offsets = load(right_path)
    before = left.get("process") or {}
    after = right.get("process") or {}
    imported = left["kind"] == right["kind"] == "imported_memory"
    debug = left["kind"] == right["kind"] and left["kind"] in {"debug_process", "root_app_process"}
    root_child = left["kind"] == right["kind"] == "root_owned_child"
    if root_child and (not left.get("session_id") or left["session_id"] != right.get("session_id")
                       or not before.get("invocation") or any(before.get(key) != after.get(key)
                       for key in ("name", "pid", "invocation", "child_index"))):
        raise ValueError("Compare captures from the same Lab-owned child in one session.")
    if debug and (not left.get("session_id") or left["session_id"] != right.get("session_id")
                  or not before.get("start_ticks") or any(before.get(key) != after.get(key)
                                                         for key in ("name", "pid", "start_ticks", "target_uid", "apk_sha256"))):
        label = "debug" if left["kind"] == "debug_process" else "root application"
        raise ValueError(f"Compare captures from the same {label} process in one capture session.")
    if left["kind"] != right["kind"] or (imported and (
            not left.get("session_id") or left["session_id"] != right.get("session_id")
            or left.get("source", {}).get("format") != right.get("source", {}).get("format"))):
        raise ValueError("Compare imported snapshots of the same format from one import batch.")
    same = bool(before.get("invocation") and before.get("invocation") == after.get("invocation"))
    use_addresses = imported or debug or root_child
    inventory_complete = bool(before.get("inventory_complete") and after.get("inventory_complete"))
    old_maps = mapping_keys(left_rows, old_offsets, same, use_addresses)
    new_maps = mapping_keys(right_rows, new_offsets, same, use_addresses)
    mapping_changes = []
    buffers = []
    ambiguous = [0, 0]
    range_budget = 4096
    for key in sorted(old_maps.keys() | new_maps.keys(), key=str):
        old = old_maps.get(key, [])
        new = new_maps.get(key, [])
        if key[0] == "anonymous" or len(old) > 1 or len(new) > 1:
            ambiguous[0] += len(old)
            ambiguous[1] += len(new)
            continue
        if not old or not new:
            if key[0] in {"buffer", "addressed"}:
                row = (old or new)[0]
                buffers.append(dict(buffer=row["permissions"] if use_addresses else key[1], left_start=row["start"] if old else None,
                                    right_start=row["start"] if new else None, compared_bytes=0,
                                    changed_bytes=0, unknown_bytes=row["size"], changed_ranges=[]))
            if inventory_complete:
                mapping_changes.append(dict(status="added" if new else "removed",
                                            left=old[0] if old else None, right=new[0] if new else None))
            continue
        first, second = old[0], new[0]
        if any(first[field] != second[field] for field in ("size", "permissions", "sharing")):
            mapping_changes.append(dict(status="changed", left=first, right=second))
        if key[0] not in {"buffer", "addressed"}:
            continue
        compared = min(first["captured_bytes"], second["captured_bytes"])
        start_a, start_b = first["payload_offset"], second["payload_offset"]
        if compared:
            common = zip(old_bytes[start_a:start_a + compared], new_bytes[start_b:start_b + compared], strict=True)
        else:
            common = ()
        ranges = []
        changed_bytes = 0
        ranges_omitted = 0
        for changed, group in groupby(enumerate(common), key=lambda row: row[1][0] != row[1][1]):
            if changed:
                start = next(group)[0]
                length = 1 + sum(1 for _ in group)
                changed_bytes += length
                if not use_addresses or range_budget > 0:
                    ranges.append(dict(offset=start, bytes=length))
                    range_budget -= 1
                else:
                    ranges_omitted += 1
        buffer = dict(buffer=first["permissions"] if use_addresses else key[1],
                      left_start=first["start"], right_start=second["start"], compared_bytes=compared,
                      changed_bytes=changed_bytes, unknown_bytes=max(first["size"], second["size"]) - compared,
                      changed_ranges=ranges)
        if ranges_omitted:
            buffer["changed_ranges_omitted"] = ranges_omitted
        buffers.append(buffer)
    return dict(left_id=left.get("id"), right_id=right.get("id"), inventory_complete=inventory_complete,
                unpaired_mappings=dict(left=ambiguous[0], right=ambiguous[1]),
                buffers=buffers, mapping_changes=mapping_changes,
                totals={field: sum(row[field] for row in buffers) for field in
                        ("compared_bytes", "changed_bytes", "unknown_bytes")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", metavar="archive.tftsnap", nargs="+", type=Path)
    args = parser.parse_args()
    if len(args.archives) < 2:
        parser.error("Provide two or more archives.")
    try:
        print(json.dumps([diff_snapshots(left, right) for left, right in pairwise(args.archives)], indent=2))
    except (BadZipFile, KeyError, TypeError, OSError, ValueError) as exc:
        parser.exit(2, f"Cannot compare snapshots: {exc}\n")


if __name__ == "__main__":
    main()
