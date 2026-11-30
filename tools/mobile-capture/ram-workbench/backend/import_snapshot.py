"""Import local, authorized evidence into the Lab's V2 archive and session formats."""

import argparse
from datetime import datetime, timezone
from hashlib import file_digest
import os
from pathlib import Path
import re
import stat
import struct
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from owned_archive import MAX_IMPORTED_PAYLOAD, encode, write_snapshot

MAGIC = b"PMDUMP_FILE_WITH_HEADER"
PM_ENTRY = struct.Struct("<III5sI13sI1024s")
ELF_HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
ELF_PROGRAM = struct.Struct("<IIQQQQQQ")
MAX_REGIONS = 8192
MAX_INPUT = 2 * 1024**3
MAX_SESSION_BYTES = 64 * 1024**2
REPO = Path(__file__).resolve().parents[4]


def pmdump_regions(handle):
    handle.seek(len(MAGIC))
    count, body = struct.unpack("<II", handle.read(8))
    if not 1 <= count <= MAX_REGIONS or body != 2 * len(MAGIC) + 8 + count * PM_ENTRY.size:
        raise ValueError("Invalid pmdump region table.")
    entries = handle.read(count * PM_ENTRY.size)
    if len(entries) != count * PM_ENTRY.size or handle.read(len(MAGIC)) != MAGIC:
        raise ValueError("Truncated pmdump region table.")
    cursor = body
    for start, end, size, permissions, offset, _, _, name in PM_ENTRY.iter_unpack(entries):
        if not start < end or size != end - start or start % 4096 or size % 4096:
            raise ValueError("Invalid or truncated pmdump address range.")
        permissions = permissions.rstrip(b"\x00").decode("ascii")
        if not re.fullmatch(r"[r-][w-][x-][ps]", permissions):
            raise ValueError("Invalid pmdump permissions.")
        pathname = name.split(b"\x00", 1)[0].decode("utf-8", errors="replace")
        if any(ord(char) < 32 or ord(char) == 127 for char in pathname):
            raise ValueError("Invalid pmdump pathname.")
        yield start, size, cursor, size, permissions, offset, pathname
        cursor += size


def elf_regions(handle, source_size):
    handle.seek(0)
    ident, kind, machine, version, _, phoff, _, _, ehsize, phsize, count, *_ = ELF_HEADER.unpack(
        handle.read(ELF_HEADER.size))
    if (ident[4:7] != b"\x02\x01\x01" or kind != 4 or machine not in {62, 183} or version != 1
            or ehsize != ELF_HEADER.size or phsize != ELF_PROGRAM.size or not 1 <= count <= MAX_REGIONS
            or phoff < ehsize or phoff + count * phsize > source_size):
        raise ValueError("Expected a little-endian AArch64 or x86-64 ELF core with a standard program table.")
    handle.seek(phoff)
    table = handle.read(count * phsize)
    for segment, flags, offset, start, _, stored, size, _ in ELF_PROGRAM.iter_unpack(table):
        if segment != 1:
            continue
        if (not 0 < size <= 2**64 - start or stored > size
                or stored and offset < phoff + count * phsize or offset + stored > 2**64):
            raise ValueError("Invalid ELF core load segment.")
        permissions = "".join(letter if flags & bit else "-" for letter, bit in zip("rwx", (4, 2, 1))) + "-"
        yield start, size, offset, stored, permissions, 0, ""


def read_evidence(path):
    with path.open("rb") as handle:
        initial = os.fstat(handle.fileno())
        source_size = initial.st_size
        if not stat.S_ISREG(initial.st_mode) or not 1 <= source_size <= MAX_INPUT:
            raise ValueError("Provide a regular input file of at most 2 GiB.")
        prefix = handle.read(len(MAGIC))
        if prefix == MAGIC:
            source_format = "pmdump"
            segments = sorted(pmdump_regions(handle))
            expected_end = max(position + stored for _, _, position, stored, *_ in segments)
            if source_size > expected_end:
                raise ValueError("Unexpected trailing pmdump payload.")
        elif prefix.startswith(b"\x7fELF"):
            source_format = "elf64-core"
            segments = sorted(elf_regions(handle, source_size))
        else:
            raise ValueError("Unknown snapshot format. pmdump needs its region header.")

        if not segments:
            raise ValueError("No loadable regions in the input.")
        declared_bytes = sum(min(stored, max(0, source_size - offset)) for _, _, offset, stored, *_ in segments)
        if declared_bytes > MAX_IMPORTED_PAYLOAD:
            raise ValueError("Import exceeds the 8 MiB V2 payload limit.")

        rows, maps = [], []
        payload = bytearray()
        previous_end = 0
        for start, size, position, stored, permissions, offset, pathname in segments:
            if start < previous_end:
                raise ValueError("Overlapping virtual mappings in the input.")
            end = start + size
            available = min(stored, max(0, source_size - position))
            if available:
                handle.seek(position)
                block = handle.read(available)
                if len(block) != available:
                    raise ValueError("Input changed during import.")
            else:
                block = b""
            reason = "truncated_input" if available < stored else "omitted_by_source" if available < size else "captured"
            status = "captured" if available == size else "partial" if available else "not_attempted"
            row = dict(start=f"{start:x}", end=f"{end:x}", size=size, permissions=permissions, pathname=pathname,
                       backing="file" if pathname.startswith(("/", "memfd:")) else "unknown",
                       sharing={"p": "private", "s": "shared"}.get(permissions[-1], "unknown"),
                       eligible=True, requested_bytes=size, captured_bytes=available, status=status, reason=reason,
                       payload_offset=len(payload) if available else None)
            rows.append(row)
            maps.append(f"{start:x}-{end:x} {permissions} {offset:x} 00:00 0 {pathname}".rstrip())
            payload.extend(block)
            previous_end = end
        handle.seek(0)
        digest = file_digest(handle, "sha256").hexdigest()
        final = os.fstat(handle.fileno())
        if (initial.st_size, initial.st_mtime_ns) != (final.st_size, final.st_mtime_ns):
            raise ValueError("Input changed during import.")
    source = dict(format=source_format, sha256=digest, size=source_size, read_integrity="unknown")
    return source, payload, rows, "\n".join(maps) + "\n"


def import_session(output, paths):
    paths = [path.resolve(strict=True) for path in paths]
    if not 1 <= len(paths) <= 8 or any(not path.is_file() for path in paths):
        raise ValueError("Provide one to eight regular local evidence files.")
    output = output.resolve()
    if output.is_relative_to(REPO):
        raise ValueError("The evidence directory must be outside the repository.")
    directory = output / "v2"
    directory.mkdir(parents=True, exist_ok=True)
    job_id = uuid4().hex
    started = datetime.now(timezone.utc).isoformat()
    clock = time.monotonic()
    snapshots = []
    with TemporaryDirectory(prefix=".import-", dir=directory) as temporary:
        session = Path(temporary) / job_id
        session.mkdir()
        total = 0
        for sequence, path in enumerate(paths, 1):
            begin = time.monotonic()
            source, payload, rows, maps = read_evidence(path)
            complete = all(row["status"] == "captured" for row in rows)
            identity = uuid4().hex
            archive = session / f"{identity}.tftsnap"
            report = write_snapshot(archive, dict(
                id=identity, session_id=job_id, sequence=sequence, started_at=started,
                finished_at=datetime.now(timezone.utc).isoformat(), duration_seconds=time.monotonic() - begin,
                status="complete" if complete else "incomplete",
                termination_reason="completed" if complete else "incomplete_input",
                source=source, process=dict(inventory_complete=False), fixture_verified=False,
            ), payload, rows, maps, kind="imported_memory")
            report["archive_bytes"] = archive.stat().st_size
            total += report["archive_bytes"]
            if total > MAX_SESSION_BYTES:
                raise ValueError("Imported archives exceed the 64 MiB session limit.")
            snapshots.append(report)
        complete = all(row["status"] == "complete" for row in snapshots)
        result = dict(id=job_id, state="COMPLETED" if complete else "PARTIAL", device="offline",
                      configuration=dict(mode="import"), created_at=started,
                      finished_at=datetime.now(timezone.utc).isoformat(), snapshots=snapshots, skipped=[],
                      reason="completed" if complete else "incomplete_input",
                      elapsed_seconds=time.monotonic() - clock, remaining_seconds=0, progress=None)
        (session / "session.json").write_bytes(encode(result))
        session.rename(directory / job_id)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Same evidence directory as server.py --output.")
    parser.add_argument("inputs", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        session = import_session(args.output, args.inputs)
    except (OSError, ValueError, struct.error) as exc:
        parser.exit(2, f"Cannot import memory evidence: {exc}\n")
    print(session["id"])


if __name__ == "__main__":
    main()
