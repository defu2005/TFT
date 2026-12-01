"""Compare verified archives without treating holes as changed bytes."""
import argparse
from collections import defaultdict
import json
from itertools import groupby, pairwise
from pathlib import Path
import re
from zipfile import BadZipFile

from owned_archive import COPY_CHUNK, inspect_snapshot, open_snapshot, payload_ranges


def load(path, store):
    inspected = inspect_snapshot(path, preview_limit=0, store=store)
    manifest = inspected["manifest"]
    if not inspected["verified"] or manifest["format_version"] not in (2, 3, 4):
        raise ValueError("Diff requires a verified V2 or later archive.")
    with open_snapshot(path, store=store) as archive:
        offsets = {}
        for line in archive.read("maps.txt").decode().splitlines():
            address, _, offset, *_ = line.split(maxsplit=5)
            offsets[address.split("-")[0]] = offset
    return manifest, inspected["regions"], offsets


def differing_ranges(first, second, start_a, start_b, count):
    first.seek(start_a)
    second.seek(start_b)
    pending_start = None
    for base in range(0, count, COPY_CHUNK):
        size = min(COPY_CHUNK, count - base)
        left, right = first.read(size), second.read(size)
        if len(left) != size or len(right) != size:
            raise ValueError("Incomplete snapshot payload.")
        if left == right:
            if pending_start is not None:
                yield pending_start, base - pending_start
                pending_start = None
            continue
        for changed, group in groupby(enumerate(zip(left, right)), key=lambda row: row[1][0] != row[1][1]):
            offset = base + next(group)[0]
            if changed and pending_start is None:
                pending_start = offset
            elif not changed and pending_start is not None:
                yield pending_start, offset - pending_start
                pending_start = None
    if pending_start is not None:
        yield pending_start, count - pending_start


def overlapping_payload(first, second):
    left, right = iter(payload_ranges(first)), iter(payload_ranges(second))
    a, b = next(left, None), next(right, None)
    while a and b:
        end_a, end_b = a[0] + a[2], b[0] + b[2]
        start, end = max(a[0], b[0]), min(end_a, end_b)
        if start < end:
            yield start, a[1] + start - a[0], b[1] + start - b[0], end - start
        if end_a <= end_b:
            a = next(left, None)
        if end_b <= end_a:
            b = next(right, None)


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


def addressed_changes(left, right, old_offsets, new_offsets, inventory_complete):
    before = {int(row["start"], 16): row for row in left}
    after = {int(row["start"], 16): row for row in right}
    events = []
    for start in sorted(before.keys() | after.keys()):
        old, new = before.get(start), after.get(start)
        if old is None or new is None:
            if inventory_complete:
                events.append(dict(status="added" if old is None else "removed", left=old, right=new))
            continue
        if ((old["pathname"], old["backing"], old_offsets.get(old["start"])) !=
                (new["pathname"], new["backing"], new_offsets.get(new["start"]))):
            events.append(dict(status="replaced", left=old, right=new))
            continue
        changes = []
        if new["size"] != old["size"]:
            changes.append("grown" if new["size"] > old["size"] else "shrunk")
        if any(old[key] != new[key] for key in ("permissions", "sharing")):
            changes.append("permissions")
        if changes:
            events.append(dict(status="changed", changes=changes, left=old, right=new))
    return events


def diff_snapshots(left_path, right_path, *, store=None):
    left, left_rows, old_offsets = load(left_path, store)
    right, right_rows, new_offsets = load(right_path, store)
    with open_snapshot(left_path, store=store) as left_zip, open_snapshot(right_path, store=store) as right_zip:
        with left_zip.open("memory.bin") as old_bytes, right_zip.open("memory.bin") as new_bytes:
            return compare(left, left_rows, old_offsets, old_bytes, right, right_rows, new_offsets, new_bytes)


def compare(left, left_rows, old_offsets, old_bytes, right, right_rows, new_offsets, new_bytes):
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
    keys = old_maps.keys() | new_maps.keys()
    ordered = sorted(keys, key=lambda key: (int(key[1], 16), str(key))) if use_addresses else sorted(keys, key=str)
    for key in ordered:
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
        compared = changed_bytes = ranges_omitted = 0
        ranges = []
        for relative, start_a, start_b, length in overlapping_payload(first, second):
            compared += length
            for start, count in differing_ranges(old_bytes, new_bytes, start_a, start_b, length):
                changed_bytes += count
                if not use_addresses or range_budget > 0:
                    ranges.append(dict(offset=relative + start, bytes=count))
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
    if use_addresses:
        mapping_changes = addressed_changes(left_rows, right_rows, old_offsets, new_offsets, inventory_complete)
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
