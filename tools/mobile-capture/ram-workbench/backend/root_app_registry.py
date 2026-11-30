"""Discover Android packages and persist reviewed Root App Reader registrations."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import shlex
from tempfile import NamedTemporaryFile

from app_memory import installed_packages, scoped_device, selinux_state, valid_package
from mobile_pilot import PilotError
from root_app_reader import apk_pins, installed_apks


DIGEST = re.compile(r"[a-f0-9]{64}")
MAX_REGISTRY = 1024 * 1024


def device_key(device):
    serial = device.command("get-serialno", timeout=3)
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,255}", serial):
        raise PilotError("Không xác minh được số serial USB.")
    return hashlib.sha256(f"{device.model}\n{serial}".encode()).hexdigest()


class RootAppRegistry:
    def __init__(self, path, approvals):
        self.path = path
        self.approvals = approvals

    def _load(self):
        try:
            with self.path.open("rb") as source:
                data = source.read(MAX_REGISTRY + 1)
        except FileNotFoundError:
            return {}
        if len(data) > MAX_REGISTRY:
            raise ValueError("Registry vượt giới hạn.")
        store = json.loads(data)
        if not isinstance(store, dict):
            raise ValueError("Registry không hợp lệ.")
        for key, record in store.items():
            if (not isinstance(record, dict) or not DIGEST.fullmatch(str(record.get("device", "")))
                    or type(record.get("user")) is not int or record["user"] != 0
                    or not valid_package(record.get("package"))
                    or key != self.key(record["device"], record["package"])
                    or type(record.get("uid")) is not int or not 10000 <= record["uid"] <= 19999
                    or not isinstance(record.get("pin"), str)
                    or record.get("registration") != "REGISTERED"
                    or record.get("verification") not in ("VERIFIED", "CHANGED")):
                raise ValueError("Bản ghi registry không hợp lệ.")
            apk_pins(record["pin"])
            for field in ("registered_at", "verified_at"):
                date = record.get(field)
                if not isinstance(date, str) or datetime.fromisoformat(date).tzinfo is None:
                    raise ValueError("Thời điểm registry không hợp lệ.")
        return store

    def _save(self, store):
        data = json.dumps(store, ensure_ascii=False, indent=2).encode()
        if len(data) > MAX_REGISTRY:
            raise ValueError("Registry vượt giới hạn.")
        with NamedTemporaryFile(dir=self.path.parent, prefix=".root-app-", delete=False) as stream:
            pending = self.path.parent / os.path.basename(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
                stream.close()
                pending.replace(self.path)
            finally:
                pending.unlink(missing_ok=True)

    @staticmethod
    def key(identity, package):
        return f"{identity}:0:{package}"

    def catalog(self, device):
        identity = device_key(device)
        records = self._load()
        packages = installed_packages(device, "--user", "0")
        system = set(installed_packages(device, "--user", "0", "-s"))
        listing = device.command("shell", "pm", "list", "packages", "--user", "0", "-U",
                                 "--show-versioncode", timeout=10)
        meta = {}
        for row in listing.splitlines():
            if not row.startswith("package:"):
                continue
            name, *fields = row.removeprefix("package:").split()
            values = dict(field.split(":", 1) for field in fields if ":" in field)
            uid = values.get("uid", "")
            version = values.get("versionCode", "")
            meta[name] = (int(uid) if uid.isascii() and uid.isdecimal() else None,
                          version if version.isascii() and version.isdecimal() else None)
        counts = Counter(uid for uid, _ in meta.values())
        rows = []
        for name in packages:
            uid, version = meta.get(name, (None, None))
            reason = ("uid_unavailable" if uid is None else "shared_uid" if counts[uid] > 1 else
                      "system_app" if name in system else "uid_outside_app_range" if not 10000 <= uid <= 19999 else None)
            record = records.get(self.key(identity, name))
            verification = record["verification"] if record else None
            if record and (reason or uid != record["uid"] or version != record.get("version_code")
                           or self.approvals.get(name) != record["pin"]):
                verification = "CHANGED"
            rows.append(dict(package=name, label=name, system=name in system, uid=uid, version_code=version,
                             discovery="DISCOVERED", registration="REGISTERED" if record else None,
                             verification=verification,
                             access="UNSUPPORTED" if reason else "NOT_PROBED", reason=reason,
                             approved=name in self.approvals))
        return dict(apps=rows, execution_uid=device.adb_uid, selinux=selinux_state(device))

    def inspect(self, device, package):
        listing = device.command("shell", "pm", "path", "--user", "0", package, timeout=5)
        details = device.command("shell", "dumpsys", "package", package, timeout=5)
        version = re.search(r"(?m)^\s*versionName=(.{1,160})$", details)
        count = sum(line.startswith("package:") for line in listing.splitlines())
        name = version[1].strip() if version else ""
        result = dict(package=package, apk_count=count, version_name=name if name not in ("", "null") else None,
                      signing_certificate_sha256=None)
        if package not in self.approvals:
            return result
        approved = apk_pins(self.approvals[package])
        try:
            paths = installed_apks(listing, approved)
        except PilotError:
            return dict(result, matches_approval=False)
        hashes = {}
        for path in paths:
            line = device.command("shell", "sha256sum", shlex.quote(str(path)), timeout=8)
            digest = line.split(maxsplit=1)[0] if line else ""
            if not DIGEST.fullmatch(digest):
                raise PilotError("Không đọc được SHA-256 APK.")
            hashes[path.name] = digest
        if device.command("shell", "pm", "path", "--user", "0", package, timeout=5) != listing:
            raise PilotError("APK đã thay đổi trong lúc kiểm tra.")
        return dict(result, apk_hashes=hashes, matches_approval=hashes == approved)

    def action(self, device, package, action, confirmed=False, expected_hashes=None):
        row = next((row for row in self.catalog(device)["apps"] if row["package"] == package), None)
        if row is None:
            raise ValueError("Package chưa được cài cho Android user 0.")
        identity = device_key(device)
        key = self.key(identity, package)
        records = self._load()
        record = records.get(key)
        if action == "unregister":
            if record:
                del records[key]
                self._save(records)
            return {"registration": None}
        if action == "register" and (not confirmed or not row["approved"] or row["reason"]):
            raise ValueError("Đăng ký cần APK đã được phê duyệt, UID riêng và xác nhận quyền kiểm thử.")
        observed = self.inspect(device, package)
        now = datetime.now(timezone.utc).isoformat()
        current = observed.get("matches_approval", False)
        if action == "register":
            if not current or expected_hashes != observed.get("apk_hashes"):
                raise ValueError("APK đang cài khác bộ APK đã duyệt.")
            record = dict(device=identity, user=0, package=package, uid=row["uid"], pin=self.approvals[package],
                          version_code=row["version_code"], version_name=observed["version_name"],
                          registered_at=now, verified_at=now, registration="REGISTERED", verification="VERIFIED")
            records[key] = record
            self._save(records)
        elif action == "verify" and record:
            record.update(verification="VERIFIED" if current and self.approvals.get(package) == record["pin"]
                          and row["uid"] == record["uid"] and not row["reason"]
                          and record["verification"] == "VERIFIED" else "CHANGED", verified_at=now)
            self._save(records)
            row["verification"] = record["verification"]
        elif action == "details" and record and not current:
            row["verification"] = "CHANGED"
        return {
            **row, **observed, "registration": record["registration"] if record else None,
            "verification": "VERIFIED" if action == "register" else row["verification"]}

    def reader_pins(self, pilot, device_id, package):
        device = scoped_device(pilot, device_id)
        record = self._load().get(self.key(device_key(device), package))
        if (not record or record["verification"] != "VERIFIED"
                or self.approvals.get(package) != record["pin"]):
            raise ValueError("Cần đăng ký và xác minh APK đã duyệt trên thiết bị này.")
        return {package: record["pin"]}, record["uid"]
