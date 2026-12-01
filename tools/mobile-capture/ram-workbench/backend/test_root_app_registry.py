from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from root_app_registry import RootAppRegistry


PKG = "org.example.owned"
BASE = "a" * 64
SPLIT = "b" * 64


class Device:
    model = "ares"
    adb_uid = 0

    def __init__(self, serial="phone"):
        self.serial = serial
        self.base = BASE

    def command(self, *args, timeout):
        if args == ("get-serialno",):
            return self.serial
        if args[-1] == "getenforce":
            return "Enforcing"
        if args[-1] == "-s":
            return "package:android"
        if args[-1] == "--show-versioncode":
            return f"package:{PKG} versionCode:1 uid:10100\npackage:android versionCode:34 uid:1000\n" + (
                "package:org.example.one versionCode:1 uid:10101\npackage:org.example.two versionCode:1 uid:10101")
        if args[-1] == "0":
            return f"package:{PKG}\npackage:android\npackage:org.example.one\npackage:org.example.two"
        if args[1:3] == ("pm", "path"):
            return "package:/data/app/owned/base.apk\npackage:/data/app/owned/split_en.apk"
        if args[1] == "dumpsys":
            return "    versionName=1.2"
        if args[1] == "sha256sum":
            return self.base if args[-1].endswith("/base.apk") else SPLIT
        if args[1] == "stat":
            return "4096"
        raise AssertionError(args)


class RootAppRegistryTests(unittest.TestCase):
    def test_review_persistence_device_isolation_changed_apk_and_revocation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            pins = {PKG: f"{BASE},split_en.apk:{SPLIT}"}
            registry = RootAppRegistry(path, pins)
            device = Device()
            catalog = {row["package"]: row for row in registry.catalog(device)["apps"]}
            self.assertEqual(len(catalog), 4)
            self.assertTrue(catalog["android"]["system"])
            self.assertEqual(catalog["org.example.one"]["reason"], "shared_uid")
            review = registry.action(device, PKG, "details")
            unapproved = RootAppRegistry(Path(folder) / "unapproved.json", {})
            metadata = unapproved.action(device, PKG, "details")
            self.assertEqual(metadata["review"], "REVIEWED")
            self.assertFalse(metadata["matches_approval"])
            self.assertEqual([apk["size"] for apk in metadata["apks"]], [4096, 4096])
            registration = unapproved.action(device, PKG, "register", True, metadata["apk_hashes"])
            self.assertEqual(registration["registration"], "REGISTERED")
            self.assertEqual(registration["verification"], "VERIFIED")
            self.assertTrue(registration["operator_confirmed"])
            self.assertEqual(registration["access"], "NOT_AUTHORIZED")
            with self.assertRaisesRegex(ValueError, "phê duyệt APK độc lập"):
                unapproved.action(device, PKG, "raw-authorize", True, metadata["apk_hashes"])
            with patch("root_app_registry.scoped_device", return_value=device):
                with self.assertRaises(ValueError):
                    RootAppRegistry(unapproved.path, {}).reader_pins(None, 71, PKG)
            self.assertEqual(RootAppRegistry(unapproved.path, {}).action(device, PKG, "verify")["verification"],
                             "VERIFIED")
            hashes = review["apk_hashes"]
            self.assertEqual(hashes, {"base.apk": BASE, "split_en.apk": SPLIT})
            with self.assertRaises(ValueError):
                registry.action(device, PKG, "register", False, hashes)
            with self.assertRaises(ValueError):
                registry.action(device, PKG, "register", True, {"base.apk": BASE})
            with self.assertRaises(ValueError):
                registry.action(device, "org.example.unknown", "register", True, hashes)
            self.assertFalse(path.exists())
            registry.action(device, PKG, "register", True, hashes)
            registry.action(device, PKG, "raw-authorize", True, hashes)
            restarted = RootAppRegistry(path, pins)
            for selected in (device, Device("another")):
                with patch("root_app_registry.scoped_device", return_value=selected):
                    if selected is device:
                        self.assertEqual(restarted.reader_pins(None, 71, PKG), (pins, 10100))
                    else:
                        with self.assertRaises(ValueError):
                            restarted.reader_pins(None, 71, PKG)
            restarted.action(device, PKG, "raw-revoke")
            with patch("root_app_registry.scoped_device", return_value=device):
                with self.assertRaises(ValueError):
                    restarted.reader_pins(None, 71, PKG)

            device.base = "c" * 64
            self.assertEqual(restarted.action(device, PKG, "verify")["verification"], "CHANGED")
            with patch("root_app_registry.scoped_device", return_value=device):
                with self.assertRaises(ValueError):
                    restarted.reader_pins(None, 71, PKG)
            restarted.action(device, PKG, "unregister")
            self.assertIsNone(restarted.action(device, PKG, "details")["registration"])

    def test_raw_reader_authorization_is_separate_from_registration_and_kernel_probe(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            registry = RootAppRegistry(path, {PKG: f'{BASE},split_en.apk:{SPLIT}'})
            device = Device()

            review = registry.action(device, PKG, "details")
            registration = registry.action(device, PKG, "register", True, review["apk_hashes"])
            self.assertEqual(registration["registration"], "REGISTERED")
            self.assertEqual(registration["access"], "NOT_AUTHORIZED")
            self.assertFalse(registration["raw_reader_authorized"])

            with patch("root_app_registry.scoped_device", return_value=device):
                with self.assertRaisesRegex(ValueError, "Chưa cho phép Lab thử raw access"):
                    registry.reader_pins(None, 71, PKG)

            with self.assertRaises(ValueError):
                registry.action(device, PKG, "raw-authorize", False, review["apk_hashes"])
            authorized = registry.action(device, PKG, "raw-authorize", True, review["apk_hashes"])
            self.assertTrue(authorized["raw_reader_authorized"])
            self.assertEqual(authorized["access"], "NOT_PROBED")
            self.assertEqual(authorized["verification"], "VERIFIED")
            restarted_without_approval = RootAppRegistry(path, {})
            self.assertFalse(restarted_without_approval.action(device, PKG, "details")["raw_reader_authorized"])
            with patch("root_app_registry.scoped_device", return_value=device):
                with self.assertRaisesRegex(ValueError, "phê duyệt APK độc lập"):
                    restarted_without_approval.reader_pins(None, 71, PKG)


            with patch("root_app_registry.scoped_device", return_value=device):
                pins, uid = registry.reader_pins(None, 71, PKG)
            self.assertEqual(uid, 10100)
            self.assertEqual(pins[PKG], f"{BASE},split_en.apk:{SPLIT}")

            revoked = registry.action(device, PKG, "raw-revoke")
            self.assertFalse(revoked["raw_reader_authorized"])
            self.assertEqual(revoked["access"], "NOT_AUTHORIZED")
            with patch("root_app_registry.scoped_device", return_value=device):
                with self.assertRaisesRegex(ValueError, "Chưa cho phép Lab thử raw access"):
                    registry.reader_pins(None, 71, PKG)

    def test_shared_uid_package_cannot_receive_raw_reader_authorization(self):
        with TemporaryDirectory() as folder:
            registry = RootAppRegistry(Path(folder) / "registry.json", {})
            device = Device()
            package = "org.example.one"
            review = registry.action(device, package, "details")
            registry.action(device, package, "register", True, review["apk_hashes"])
            with self.assertRaisesRegex(ValueError, "không thuộc phạm vi"):
                registry.action(device, package, "raw-authorize", True, review["apk_hashes"])

    def test_apk_change_revokes_raw_reader_authorization(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            registry = RootAppRegistry(path, {PKG: f'{BASE},split_en.apk:{SPLIT}'})
            device = Device()
            review = registry.action(device, PKG, "details")
            registry.action(device, PKG, "register", True, review["apk_hashes"])
            registry.action(device, PKG, "raw-authorize", True, review["apk_hashes"])
            device.base = "c" * 64

            with patch("root_app_registry.scoped_device", return_value=device):
                with self.assertRaisesRegex(ValueError, "APK đã thay đổi"):
                    registry.reader_pins(None, 71, PKG)

            record = next(iter(registry._load().values()))
            self.assertEqual(record["verification"], "CHANGED")
            self.assertFalse(record["raw_reader_authorized"])

    def test_invalid_registry_is_preserved(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            path.write_bytes(b"{invalid")
            with self.assertRaises(ValueError):
                RootAppRegistry(path, {}).action(Device(), PKG, "unregister")
            self.assertEqual(path.read_bytes(), b"{invalid")
