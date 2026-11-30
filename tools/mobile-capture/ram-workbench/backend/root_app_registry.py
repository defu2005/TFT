"""Discover Android packages and persist reviewed Root App Reader registrations."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import shlex
from tempfile import NamedTemporaryFile
from threading import Lock
from time import monotonic

from app_memory import installed_packages, scoped_device, selinux_state, valid_package
from mobile_pilot import PilotError
from root_app_reader import apk_pins


DIGEST = re.compile(r"[a-f0-9]{64}")
MAX_REGISTRY = 1024 * 1024
APK_NAME = re.compile(r"[A-Za-z0-9_.=+@~-]{1,251}\.apk")
APK_REVIEW_PATH = re.compile(
    r"package:(/(?:data/app|system(?:_ext)?|product|vendor|odm|apex)/[A-Za-z0-9_./=+@~-]+\.apk)"
)


def review_paths(listing):
    paths = []
    for line in listing.splitlines():
        match = APK_REVIEW_PATH.fullmatch(line)
        if not match or ".." in PurePosixPath(match[1]).parts:
            raise PilotError("Đường dẫn APK từ Package Manager chưa được hỗ trợ.")
        paths.append(match[1])
    if not 1 <= len(paths) <= 32 or len(set(paths)) != len(paths):
        raise PilotError("Số lượng hoặc danh sách APK không hợp lệ.")
    names = {PurePosixPath(path).name for path in paths}
    if len(names) != len(paths) or any(not APK_NAME.fullmatch(name) for name in names):
        raise PilotError("Tên APK không hợp lệ hoặc bị trùng.")
    return paths


def registered_hashes(record):
    if "apk_hashes" not in record:
        if not isinstance(record.get("pin"), str):
            raise ValueError("Missing registered APK hashes.")
        return apk_pins(record["pin"])
    hashes = record["apk_hashes"]
    if (not isinstance(hashes, dict) or not 1 <= len(hashes) <= 32
            or any(not APK_NAME.fullmatch(name) or not isinstance(digest, str) or not DIGEST.fullmatch(digest)
                   for name, digest in hashes.items())
            or record.get("operator_confirmed") is not True):
        raise ValueError("Invalid registered APK hashes or operator authorization.")
    return hashes


def device_key(device):
    serial = device.command("get-serialno", timeout=3)
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,255}", serial):
        raise PilotError("Không xác minh được số serial USB.")
    return hashlib.sha256(f"{device.model}\n{serial}".encode()).hexdigest()


class RootAppRegistry:
    def __init__(self, path, approvals):
        self.path = path
        self.approvals = approvals
        self.mutations = Lock()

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
                    or type(record.get("uid")) is not int or not 0 <= record["uid"] < 2**32
                    or record.get("registration") != "REGISTERED"
                    or record.get("verification") not in ("VERIFIED", "CHANGED")):
                raise ValueError("Bản ghi registry không hợp lệ.")
            registered_hashes(record)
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
            parts = row.removeprefix("package:").split()
            if not parts or not valid_package(parts[0]):
                continue
            name, *fields = parts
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
            if record and (uid != record["uid"] or version != record.get("version_code")):
                verification = "CHANGED"
            rows.append(dict(package=name, label=name, system=name in system, uid=uid, version_code=version,
                             discovery="DISCOVERED", registration="REGISTERED" if record else None,
                             verification=verification,
                             access="UNSUPPORTED" if reason or name not in self.approvals else "NOT_PROBED", reason=reason,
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
        paths = review_paths(listing)
        approved = apk_pins(self.approvals[package]) if package in self.approvals else None
        hashes = {}
        apks = []
        deadline = monotonic() + 20
        for path in paths:
            quoted = shlex.quote(path)
            name = PurePosixPath(path).name
            try:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise PilotError("APK review deadline exceeded.")
                size = device.command("shell", "stat", "-c", "%s", quoted, timeout=min(4, remaining))
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise PilotError("APK review deadline exceeded.")
                line = device.command("shell", "sha256sum", quoted, timeout=min(8, remaining))
                digest = line.split(maxsplit=1)[0] if line else ""
                if not DIGEST.fullmatch(digest) or not re.fullmatch(r"[1-9][0-9]{0,18}", size):
                    raise PilotError("Metadata APK không hợp lệ.")
                hashes[name] = digest
                apks.append(dict(name=name, path=path, size=int(size), sha256=digest))
            except PilotError:
                apks.append(dict(name=name, path=path, size=None, sha256=None, error="apk_unreadable"))
        if device.command("shell", "pm", "path", "--user", "0", package, timeout=5) != listing:
            raise PilotError("APK đã thay đổi trong lúc kiểm tra.")
        reviewed = len(hashes) == len(paths)
        return dict(result, user=0, apks=apks, review="REVIEWED" if reviewed else None,
                    apk_hashes=hashes, matches_approval=reviewed and hashes == approved)

    def action(self, device, package, action, confirmed=False, expected_hashes=None):
        if action == "details":
            return self._action(device, package, action, confirmed, expected_hashes)
        with self.mutations:
            return self._action(device, package, action, confirmed, expected_hashes)

    def _action(self, device, package, action, confirmed, expected_hashes):
        identity = device_key(device)
        key = self.key(identity, package)
        records = self._load()
        record = records.get(key)
        if action == "unregister":
            if record:
                del records[key]
                self._save(records)
            return {"registration": None}
        row = next((row for row in self.catalog(device)["apps"] if row["package"] == package), None)
        if row is None:
            if action == "verify" and record:
                record.update(verification="CHANGED", verified_at=datetime.now(timezone.utc).isoformat())
                self._save(records)
            raise ValueError("Package chưa được cài cho Android user 0.")
        if action == "register" and (not confirmed or row["uid"] is None):
            raise ValueError("Đăng ký cần xác nhận quyền kiểm thử và UID từ Package Manager.")
        observed = self.inspect(device, package)
        if action in ("register", "verify"):
            latest = next((item for item in self.catalog(device)["apps"] if item["package"] == package), None)
            if latest is None or any(latest[field] != row[field] for field in ("uid", "version_code", "reason")):
                raise PilotError("Package, UID hoặc phiên bản đã đổi trong lúc kiểm tra.")
        now = datetime.now(timezone.utc).isoformat()
        hashes = observed["apk_hashes"]
        reviewed = observed["review"] == "REVIEWED"
        current = (record and reviewed and hashes == registered_hashes(record)
                   and row["verification"] == "VERIFIED")
        if action == "register":
            if not reviewed or expected_hashes != hashes:
                raise ValueError("APK đang cài khác bộ APK đã review hoặc chưa đọc được đủ SHA-256.")
            record = dict(device=identity, user=0, package=package, uid=row["uid"], apk_hashes=hashes,
                          version_code=row["version_code"], version_name=observed["version_name"],
                          operator_confirmed=True, signing_certificate_sha256=None,
                          registered_at=now, verified_at=now, registration="REGISTERED", verification="VERIFIED")
            records[key] = record
            self._save(records)
        elif action == "verify" and record:
            record.update(verification="VERIFIED" if current else "CHANGED", verified_at=now)
            self._save(records)
            row["verification"] = record["verification"]
        elif action == "details" and record and not current:
            row["verification"] = "CHANGED"
        return {
            **row, **observed, "registration": record["registration"] if record else None,
            "operator_confirmed": bool(record),
            "access": ("UNSUPPORTED" if row["reason"] or not observed["matches_approval"] else "NOT_PROBED"),
            "reason": row["reason"] or (None if observed["matches_approval"] else "reader_approval_missing"),
            "verification": "VERIFIED" if action == "register" else row["verification"]}

    def reader_pins(self, pilot, device_id, package):
        device = scoped_device(pilot, device_id)
        record = self._load().get(self.key(device_key(device), package))
        approved = self.approvals.get(package)
        if (not approved or not record or not 10000 <= record["uid"] <= 19999
                or record["verification"] != "VERIFIED" or registered_hashes(record) != apk_pins(approved)):
            raise ValueError("Cần đăng ký đã xác minh và quyền riêng cho backend Root App Reader.")
        return {package: approved}, record["uid"]
