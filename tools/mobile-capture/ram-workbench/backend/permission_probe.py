"""Run a self-snapshot with controlled memory permissions on Android."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import time
import uuid

from mobile_pilot import PilotError

REGIONS = {"rw": ("rw-", 0x41), "ro": ("r--", 0x42), "none": ("---", 0x43)}


@contextmanager
def deploy(pilot, binary):
    remote = f"/data/local/tmp/tft-permission-probe-{uuid.uuid4().hex}"
    program = f"{remote}/probe"
    snapshot = f"{remote}/snapshot.bin"
    pilot.command("shell", "mkdir", "-m", "700", remote)
    try:
        pilot.command("push", binary, program)
        pilot.command("shell", "chmod", "700", program)
        yield program, snapshot
    finally:
        pilot.command("shell", "rm", "-f", program, snapshot)
        pilot.command("shell", "rmdir", remote)


def capture_permissions(pilot, binary: Path, destination):
    if not binary.is_file():
        raise PilotError("Thiếu file ARM64 cho tiến trình mẫu. Hãy build theo README.")
    pilot.check_device()
    if pilot.command("shell", "uname", "-m") != "aarch64":
        raise PilotError("Tiến trình mẫu hiện cần Android ARM64.")
    uid = int(pilot.command("shell", "id", "-u"))
    with deploy(pilot, binary) as (program, remote):
        start = time.perf_counter()
        log = pilot.command("shell", program, remote)
        run_ms = (time.perf_counter() - start) * 1000
        device_digest = pilot.command("shell", "sha256sum", remote).split()[0]
        start = time.perf_counter()
        snapshot = destination / "snapshot.bin"
        pilot.command("pull", remote, snapshot)
        pull_ms = (time.perf_counter() - start) * 1000

    data = snapshot.read_bytes()
    rows = [line.split() for line in log.splitlines()]
    if any(len(row) != 4 for row in rows) or [row[0] for row in rows] != list(REGIONS):
        raise PilotError("Tiến trình mẫu trả kết quả ngoài định dạng.")
    samples = []
    offset = 0
    for name, page, count, error in rows:
        expected, actual = int(page), int(count)
        if not 0 <= actual <= expected or expected < 1 or offset + actual > len(data):
            raise PilotError("Kích thước vùng trong báo cáo mẫu không hợp lệ.")
        permissions, fixture = REGIONS[name]
        sample = data[offset:offset + actual]
        readable = name != "none"
        match = (actual == expected and error == "none" and sample == bytes([fixture]) * expected
                 if readable else actual == 0 and error == "EFAULT")
        status = "complete" if actual == expected else "partial" if actual else "missing"
        samples.append({
            "region": name, "permissions": permissions, "expected_bytes": expected,
            "bytes": actual, "missing_bytes": expected - actual, "status": status, "error": error,
            "match": match, "preview": sample[:32].hex(" "),
            "sha256": hashlib.sha256(sample).hexdigest() if sample else None,
        })
        offset += actual

    digest = hashlib.sha256(data).hexdigest()
    missing = sum(row["missing_bytes"] for row in samples)
    return {
        "kind": "permissions", "uid": uid, "count": len(samples), "verified": sum(row["match"] for row in samples),
        "bytes": len(data), "requested_bytes": len(data) + missing, "missing_bytes": missing,
        "missing": sum(row["status"] == "missing" for row in samples),
        "failed": sum(not row["match"] for row in samples),
        "verified_file": offset == len(data) and digest == device_digest,
        "sha256": digest, "device_sha256": device_digest, "run_ms": run_ms, "pull_ms": pull_ms,
        "samples": samples,
    }
