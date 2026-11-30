"""Run the Android pilot against its own synthetic buffer."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import subprocess
import time
import uuid

PILOT = Path(__file__).with_name("pilot.sh")
ALPHABET = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
REGION_LABELS = {"header": "Mã mẫu", "payload": "Dữ liệu tổng hợp", "full": "Toàn bộ bộ đệm"}


class PilotError(Exception):
    pass


class Pilot:
    def __init__(self, adb, model, selector=("-d",)):
        self.adb = adb
        self.model = model
        self.selector = selector

    def command(self, *args, input_data=None, timeout=25):
        try:
            return subprocess.run(
                [self.adb, *self.selector, *map(str, args)], input=input_data,
                check=True, capture_output=True, timeout=timeout,
            ).stdout.decode("utf-8").strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise PilotError("ADB không thực hiện được lệnh. Kiểm tra USB và quyền gỡ lỗi.") from exc

    def check_device(self, *, timeout=25):
        observed = self.command("shell", "getprop", "ro.product.device", timeout=timeout)
        if not observed or (self.model is not None and observed != self.model):
            raise PilotError("Cần một thiết bị Android USB khớp model đã chọn.")
        return observed

    def regions(self):
        self.check_device()
        rows = self.command("shell", "sh", "-s", "catalog", input_data=self.source())
        return [
            {"id": name, "label": REGION_LABELS[name], "offset": int(offset), "length": int(length)}
            for name, offset, length in (row.split() for row in rows.splitlines())
        ]

    @staticmethod
    def source():
        return PILOT.read_bytes().replace(b"\r\n", b"\n")

    @contextmanager
    def remote_folder(self):
        remote = f"/data/local/tmp/tft-owned-ram-{uuid.uuid4().hex}"
        self.command("shell", "mkdir", "-m", "700", remote)
        try:
            yield f"{remote}/snapshots.bin"
        finally:
            self.command("shell", "rm", "-f", f"{remote}/snapshots.bin")
            self.command("shell", "rmdir", remote)

    def capture(self, destination, region, offset, length, count):
        catalog = {row["id"]: row for row in self.regions()}
        capacity = catalog["full"]["length"]
        if region == "custom":
            if type(offset) is not int or type(length) is not int or not 0 <= offset < capacity or not 1 <= length <= capacity - offset:
                raise ValueError(f"Vùng byte phải nằm trong bộ đệm {capacity:,} byte.")
        elif isinstance(region, str) and region in catalog:
            offset, length = catalog[region]["offset"], catalog[region]["length"]
        else:
            raise ValueError("Hãy chọn vùng từ danh sách của pilot.")
        if type(count) is not int or not 1 <= count <= 120:
            raise ValueError("Số mẫu hợp lệ từ 1 đến 120.")

        snapshot = destination / "snapshot.bin"
        with self.remote_folder() as remote:
            timing, checksum = self.command(
                "shell", "sh", "-s", count, offset, length, remote, input_data=self.source(),
            ).splitlines()
            started, finished = map(int, timing.split())
            start = time.perf_counter()
            self.command("pull", remote, snapshot)
            pull_ms = (time.perf_counter() - start) * 1000

        data = snapshot.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        device_digest = checksum.split()[0]
        samples = []
        for index in range(count):
            pivot = index % len(ALPHABET)
            pattern = ALPHABET[pivot:] + ALPHABET[:pivot]
            fixture = f"{index:08d}".encode("ascii") + (pattern * (capacity // len(pattern) + 1))[:capacity - 8]
            expected = fixture[offset:offset + length]
            sample = data[index * length:(index + 1) * length]
            samples.append({
                "index": index, "bytes": len(sample), "match": sample == expected,
                "sha256": hashlib.sha256(sample).hexdigest(),
                "expected_sha256": hashlib.sha256(expected).hexdigest(),
                "preview": sample[:32].hex(" "),
            })
        verified = sum(row["match"] for row in samples)
        return {
            "region": region, "offset": offset, "length": length, "count": count,
            "bytes": len(data), "verified": verified, "missing": sum(not row["bytes"] for row in samples),
            "failed": count - verified, "verified_file": digest == device_digest and len(data) == count * length,
            "sha256": digest, "device_sha256": device_digest, "write_ms": (finished - started) / 1e6,
            "pull_ms": pull_ms, "samples": samples,
        }
