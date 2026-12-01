"""Offline incremental archives for synthetic RAM Lab V2 fixtures only."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZIP_STORED, ZipFile

BLOCK = 4096
MAX_PAYLOAD = 2 * 65536
MAX_METADATA = 32 * 1024 * 1024
META = ("manifest.json", "maps.txt", "regions.json", "missing_ranges.json",
        "capture_stats.json", "integrity.json")
MEMORY = "memory.bin"
DELTA = "delta.json"


def digest(data):
    return sha256(data).hexdigest()


def bounded_read(archive, name, limit):
    if archive.getinfo(name).file_size > limit:
        raise ValueError(f"Oversized member: {name}")
    return archive.read(name)


def exact_members(archive, expected):
    names = archive.namelist()
    if len(names) != len(set(names)) or set(names) != set(expected):
        raise ValueError("Unexpected or duplicate archive members")


def verify(members):
    manifest = json.loads(members["manifest.json"])
    if (manifest.get("format") != "tft-ram-snapshot" or
            type(manifest.get("format_version")) is not int or
            manifest["format_version"] != 2 or manifest.get("kind") != "owned_fixture"):
        raise ValueError("Only V2 owned_fixture archives are supported")
    hashes = json.loads(members["integrity.json"])
    if set(hashes) != set(members) - {"integrity.json"}:
        raise ValueError("Invalid integrity manifest")
    if any(digest(members[name]) != expected for name, expected in hashes.items()):
        raise ValueError("Fixture integrity check failed")


def load(path):
    with ZipFile(path) as archive:
        exact_members(archive, (*META, MEMORY))
        members = {name: bounded_read(archive, name, MAX_METADATA) for name in META}
        members[MEMORY] = bounded_read(archive, MEMORY, MAX_PAYLOAD)
    verify(members)
    return members


def publish(path, members):
    """Publish a new ZIP atomically, without replacing an existing file."""
    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, prefix=".fixture-delta-", delete=False) as stream:
        pending = Path(stream.name)
    try:
        with ZipFile(pending, "w", compression=ZIP_STORED) as archive:
            for name, content in members.items():
                archive.writestr(name, content)
        # A hard link in the same directory fails if the output already exists.
        os.link(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def block_name(index):
    return f"blocks/{index:08d}.bin"


def pack(base_path, current_path, output):
    base, current = load(base_path), load(current_path)
    old, new = base[MEMORY], current[MEMORY]
    members = {name: current[name] for name in META}
    changed = []
    for index, offset in enumerate(range(0, len(new), BLOCK)):
        block = new[offset:offset + BLOCK]
        if block != old[offset:offset + len(block)]:
            changed.append(index)
            members[block_name(index)] = block
    members[DELTA] = json.dumps(dict(version=1, block_size=BLOCK,
                                    baseline=digest(base["integrity.json"]),
                                    target_size=len(new), changed=changed),
                               sort_keys=True).encode("utf-8")
    publish(output, members)
    changed_bytes = sum(len(members[block_name(i)]) for i in changed)
    return dict(baseline_bytes=len(old), target_bytes=len(new),
                stored_payload_bytes=changed_bytes, reused_payload_bytes=len(new) - changed_bytes,
                delta_archive_bytes=Path(output).stat().st_size,
                full_archive_bytes=Path(current_path).stat().st_size)


def restore(base_path, delta_path, output):
    base = load(base_path)
    with ZipFile(delta_path) as archive:
        descriptor = json.loads(bounded_read(archive, DELTA, MAX_METADATA))
        if (set(descriptor) != {"version", "block_size", "baseline", "target_size", "changed"} or
                type(descriptor["version"]) is not int or descriptor["version"] != 1 or
                type(descriptor["block_size"]) is not int or descriptor["block_size"] != BLOCK or
                descriptor["baseline"] != digest(base["integrity.json"])):
            raise ValueError("Unsupported delta or wrong baseline")
        size, changed = descriptor["target_size"], descriptor["changed"]
        if type(size) is not int or not 0 <= size <= MAX_PAYLOAD:
            raise ValueError("Invalid target size")
        count = (size + BLOCK - 1) // BLOCK
        if (not isinstance(changed, list) or len(changed) > count or
                any(type(i) is not int or not 0 <= i < count for i in changed) or
                changed != sorted(set(changed))):
            raise ValueError("Invalid changed-block inventory")
        exact_members(archive, (*META, DELTA, *(block_name(i) for i in changed)))
        members = {name: bounded_read(archive, name, MAX_METADATA) for name in META}
        changed_set = set(changed)
        blocks = []
        for i in range(count):
            offset = i * BLOCK
            length = min(BLOCK, size - offset)
            block = (bounded_read(archive, block_name(i), length) if i in changed_set
                     else base[MEMORY][offset:offset + length])
            if len(block) != length:
                raise ValueError("Missing or truncated delta block")
            blocks.append(block)
        members[MEMORY] = b"".join(blocks)
    verify(members)
    publish(output, members)
    return dict(restored_bytes=size, verified=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("pack", "restore"):
        sub = commands.add_parser(command)
        sub.add_argument("baseline", type=Path)
        sub.add_argument("input", type=Path)
        sub.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        action = pack if args.command == "pack" else restore
        print(json.dumps(action(args.baseline, args.input, args.output), indent=2))
    except (BadZipFile, ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f"Fixture delta failed: {exc}\n")


if __name__ == "__main__":
    main()
