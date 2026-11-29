#!/usr/bin/env python3
"""Snapshot and verify synthetic memory owned by this process."""

import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time
import zipfile


def fixture(index, size):
    header = index.to_bytes(8, "little")
    payload = hashlib.shake_256(b"tft-memory-lab-v1" + header).digest(size - len(header))
    return header + payload


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot_name(index):
    return f"{index:06d}.bin"


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")


def run(output, count, size, interval_ms):
    output.mkdir(parents=True, exist_ok=False)
    snapshots = output / "snapshots"
    restored = output / "restored"
    snapshots.mkdir()
    restored.mkdir()
    region = bytearray(size)
    samples = []
    interval_ns = interval_ms * 1_000_000
    start = time.perf_counter_ns()
    for index in range(count):
        scheduled = start + index * interval_ns
        remaining = scheduled - time.perf_counter_ns()
        if remaining > 0:
            time.sleep(remaining / 1e9)
        region[:] = fixture(index, size)
        row = {"index": index}
        writing = time.perf_counter_ns()
        try:
            written = (snapshots / snapshot_name(index)).write_bytes(region)
            if written != size:
                row["capture_error"] = f"short write: {written}/{size} bytes"
        except OSError as exc:
            row["capture_error"] = str(exc)
        finished = time.perf_counter_ns()
        row["write_ms"] = (finished - writing) / 1e6
        row["late"] = finished > scheduled + interval_ns
        samples.append(row)

    archive = output / "snapshots.zip"
    successful = [snapshot_name(row["index"]) for row in samples if "capture_error" not in row]
    started = time.perf_counter_ns()
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name in successful:
            bundle.write(snapshots / name, name)
    archive_ms = (time.perf_counter_ns() - started) / 1e6

    started = time.perf_counter_ns()
    with zipfile.ZipFile(archive) as bundle:
        for name in successful:
            # read() validates the member CRC. Use our generated filenames.
            (restored / name).write_bytes(bundle.read(name))
    restore_ms = (time.perf_counter_ns() - started) / 1e6

    write_json(output / "manifest.json", {
        "format_version": 1, "source": "synthetic self-allocated memory",
        "count": count, "bytes_per_sample": size, "interval_ms": interval_ms,
        "archive_ms": archive_ms, "restore_ms": restore_ms,
        "archive_bytes": archive.stat().st_size, "archive_sha256": file_sha256(archive),
        "samples": samples,
    })


def analyze(output):
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    count, size = manifest["count"], manifest["bytes_per_sample"]
    rows = manifest["samples"]
    if manifest["format_version"] != 1 or [row["index"] for row in rows] != list(range(count)):
        raise ValueError("invalid manifest version or sample sequence")
    archive_sha256 = file_sha256(output / "snapshots.zip")
    archive_verified = archive_sha256 == manifest["archive_sha256"]
    for row in rows:
        index = row["index"]
        expected = fixture(index, size)
        name = snapshot_name(index)
        row["expected_sha256"] = sha256(expected)
        errors = [row["capture_error"]] if "capture_error" in row else []
        for directory in ("snapshots", "restored"):
            try:
                data = (output / directory / name).read_bytes()
            except OSError as exc:
                errors.append(f"{directory}: {exc}")
                continue
            row[f"{directory}_bytes"] = len(data)
            row[f"{directory}_sha256"] = sha256(data)
            if data != expected or row[f"{directory}_sha256"] != row["expected_sha256"]:
                errors.append(f"{directory}: content or SHA-256 mismatch")
        row["errors"] = errors

    times = [row["write_ms"] for row in rows if "capture_error" not in row]
    failed = sum(bool(row["errors"]) for row in rows)
    summary = {
        **{key: value for key, value in manifest.items() if key != "samples"},
        "snapshot_bytes": sum(row.get("snapshots_bytes", 0) for row in rows),
        "verified_samples": count - failed,
        "failed_samples": failed,
        "late_samples": sum(row["late"] for row in rows),
        "write_total_ms": sum(times),
        "write_median_ms": statistics.median(times) if times else None,
        "write_max_ms": max(times, default=None),
        "actual_archive_sha256": archive_sha256,
        "archive_verified": archive_verified,
    }
    return {"summary": summary, "samples": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("run", help="capture, archive, restore and analyze")
    capture.add_argument("output", type=Path, help="new directory outside this repository")
    capture.add_argument("--count", type=int, default=60)
    capture.add_argument("--size", type=int, default=65536)
    capture.add_argument("--interval-ms", type=int, default=20)
    verify = commands.add_parser("analyze", help="independently recheck an existing run")
    verify.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    try:
        if args.command == "run":
            if output.is_relative_to(Path(__file__).resolve().parents[4]):
                parser.error("output must be outside the repository")
            if args.count < 1 or args.size < 8 or args.interval_ms < 1:
                parser.error("minimums: count 1, size 8 bytes, interval 1 ms")
            run(output, args.count, args.size, args.interval_ms)
        evidence = analyze(output)
        if args.command == "run":
            write_json(output / "memory-evidence.json", evidence)
            print(json.dumps(evidence["summary"], indent=2))
        else:
            print(json.dumps(evidence, indent=2))
        summary = evidence["summary"]
        return int(summary["failed_samples"] != 0 or not summary["archive_verified"])
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print(f"memory lab: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
