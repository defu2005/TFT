"""Hardening & read-only boundary regression tests for Windows Live Coach (Wave 12)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from operator_session import (
    Operation,
    SessionError,
    Window,
    approved_profile,
    json_file,
    sha256,
    write_json,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
COACH_DIR = Path(__file__).resolve().parent
WINDOW = Window(17, 25, "TFT fixture", (10, 20), (320, 180), 100)

FORBIDDEN_INPUT_APIS = {
    "SendInput",
    "mouse_event",
    "keybd_event",
    "SetCursorPos",
    "SetPhysicalCursorPos",
    "BlockInput",
    "PostMessage",
    "PostMessageA",
    "PostMessageW",
    "SendMessage",
    "SendMessageA",
    "SendMessageW",
    "pyautogui",
    "pydirectinput",
    "pynput",
    "WM_KEYDOWN",
    "WM_KEYUP",
    "WM_LBUTTONDOWN",
    "WM_LBUTTONUP",
    "WM_RBUTTONDOWN",
    "WM_RBUTTONUP",
}


class ReadOnlyBoundaryAstTests(unittest.TestCase):
    def test_no_input_injection_apis_in_windows_coach(self) -> None:
        files = [REPO_ROOT / "TFT Coach.pyw", *sorted(COACH_DIR.rglob("*.py"))]
        for path in files:
            if path.name == Path(__file__).name:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".", 1)[0]
                        self.assertNotIn(root, FORBIDDEN_INPUT_APIS, f"{path}: forbidden import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        root = node.module.split(".", 1)[0]
                        self.assertNotIn(root, FORBIDDEN_INPUT_APIS, f"{path}: forbidden import {node.module}")
                    for alias in node.names:
                        self.assertNotIn(alias.name, FORBIDDEN_INPUT_APIS, f"{path}: forbidden imported symbol {alias.name}")
                elif isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, FORBIDDEN_INPUT_APIS, f"{path}: forbidden attribute {node.attr}")
                elif isinstance(node, ast.Name):
                    self.assertNotIn(node.id, FORBIDDEN_INPUT_APIS, f"{path}: forbidden symbol {node.id}")
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertNotIn(node.value, FORBIDDEN_INPUT_APIS, f"{path}: forbidden string {node.value}")


class SessionHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _write_profile(self, hud_rel: str, context_rel: str | None = None, *, hash_file: Path | None = None) -> Path:
        hud = self.root / "hud.json"
        ctx = self.root / "context.json"
        hud.write_text("{}", encoding="utf-8")
        ctx.write_text("{}", encoding="utf-8")
        profile = self.root / "profile.json"
        write_json(
            profile,
            {
                "profileApproval": {
                    "reference": "fixture only",
                    "layout": {
                        "backend": "screen",
                        "patch": "19.1",
                        "clientOriginPx": [10, 20],
                        "clientSizePx": [320, 180],
                        "dpiScalePercent": 100,
                        "uiScalePercent": 100,
                    },
                    "hud": {"path": hud_rel, "sha256": sha256(hash_file or hud)},
                    "context": {
                        "path": context_rel or "context.json",
                        "sha256": sha256((hash_file or ctx) if context_rel else ctx),
                    },
                },
                "decision": {"patch": "19.1", "purchaseMode": "visible_bench", "priorities": {"ekko": 5}},
                "slotCentersPx": [[10, 10]] * 5,
            },
        )
        return profile

    def test_write_json_is_atomic_on_replace_and_serialization_failure(self) -> None:
        target = self.root / "operator-manifest.json"
        write_json(target, {"status": "initial", "ok": True})
        before_files = set(self.root.iterdir())
        with mock.patch("operator_session.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                write_json(target, {"status": "corrupted"})
        self.assertEqual(json_file(target), {"status": "initial", "ok": True})
        self.assertEqual(set(self.root.iterdir()), before_files)

        with self.assertRaises(TypeError):
            write_json(target, {"bad": object()})
        self.assertEqual(json_file(target), {"status": "initial", "ok": True})
        self.assertEqual(set(self.root.iterdir()), before_files)

    def test_approved_profile_rejects_path_traversal_and_absolute_paths(self) -> None:
        outside = self.root.parent / f"outside-{self.root.name}.json"
        outside.write_text("{}", encoding="utf-8")
        self.addCleanup(outside.unlink, missing_ok=True)
        sibling_dir = self.root.parent / f"{self.root.name}-evil"
        sibling_dir.mkdir(exist_ok=True)
        sibling_file = sibling_dir / "file.json"
        sibling_file.write_text("{}", encoding="utf-8")
        self.addCleanup(lambda: (sibling_file.unlink(missing_ok=True), sibling_dir.rmdir() if sibling_dir.exists() else None))

        traversal_cases = (
            ("hud", f"../{outside.name}", outside, "ngoài thư mục hồ sơ"),
            ("hud", f"..\\{outside.name}", outside, "Đường dẫn"),
            ("hud", f"../{sibling_dir.name}/file.json", sibling_file, "ngoài thư mục hồ sơ"),
            ("hud", str(outside.resolve()), outside, "Đường dẫn không hợp lệ"),
            ("hud", ".", None, "Đường dẫn nằm ngoài thư mục hồ sơ"),
            ("hud", "", None, "Đường dẫn không hợp lệ"),
            ("context", f"../{outside.name}", outside, "ngoài thư mục hồ sơ"),
            ("context", str(outside.resolve()), outside, "Đường dẫn không hợp lệ"),
        )
        for kind, bad_rel, hashed, detail in traversal_cases:
            with self.subTest(kind=kind, bad_rel=bad_rel):
                if kind == "hud":
                    profile = self._write_profile(bad_rel, hash_file=hashed)
                    expected_prefix = "Profile HUD lỗi"
                else:
                    profile = self._write_profile("hud.json", bad_rel, hash_file=hashed)
                    expected_prefix = "Profile Context lỗi"
                with self.assertRaisesRegex(SessionError, f"{expected_prefix}.*{detail}"):
                    approved_profile(profile, WINDOW, 1, True, lambda: [WINDOW])

    def test_perform_rejects_unrecognized_mode_and_task(self) -> None:
        store = self.root / "store"
        inventory_calls = 0

        def inv():
            nonlocal inventory_calls
            inventory_calls += 1
            return []

        events: list[tuple[str, object]] = []
        op = Operation(store, lambda kind, payload: events.append((kind, payload)), inventory=inv)
        for bad_mode in ("live", "", None, "READ_ONLY"):
            events.clear()
            op.perform("start", mode=bad_mode)
            self.assertEqual(events[-1][0], "finished")
            self.assertEqual(events[-1][1][0], "failed")
            self.assertIn("Chế độ không hợp lệ", str(events[-1][1][1]))

        for bad_task in ("dispatch", "", None, "START"):
            events.clear()
            op.perform(bad_task, mode="simulation")
            self.assertEqual(events[-1][0], "finished")
            self.assertEqual(events[-1][1][0], "failed")
            self.assertIn("Tác vụ không hợp lệ", str(events[-1][1][1]))

        self.assertEqual(inventory_calls, 0)
        self.assertFalse(store.exists())

    def test_read_only_handles_malformed_timeline_row_safely(self) -> None:
        class BrokenTimelineOp(Operation):
            def run(self, args, log, timeout=90):
                pass

        op = BrokenTimelineOp(self.root / "store", lambda *_: None, inventory=lambda: [WINDOW])
        directory = self.root / "session"
        bundle = directory / "bundle"
        bundle.mkdir(parents=True)
        (directory / "runner.log").write_text("ARMED\n", encoding="utf-8")

        fake_proc = mock.Mock()
        fake_proc.poll.return_value = 0

        # Row without 'type' key does not crash with KeyError and proceeds cleanly when verdict matches.
        (bundle / "timeline.jsonl").write_text(json.dumps({"outcome": "dry_run"}) + "\n", encoding="utf-8")
        (directory / "verdicts.jsonl").write_text(json.dumps({"verdict": "not_dispatched"}) + "\n", encoding="utf-8")
        with (
            mock.patch.object(op, "launch", return_value=fake_proc),
            mock.patch.object(op, "wait", return_value=None),
        ):
            self.assertEqual(
                op.read_only(
                    {"runner": self.root, "producer": self.root, "scorer": self.root},
                    directory,
                    directory / "op.log",
                    ({"window": WINDOW.identity()}, {"hwnd": WINDOW.hwnd}),
                ),
                "not_dispatched",
            )

        # Non-dict JSON row and forbidden input_attempt both fail closed with SessionError.
        for bad_row in ([1, 2], {"type": "input_attempt", "outcome": "dry_run"}, {"outcome": "dispatched"}):
            with self.subTest(bad_row=bad_row):
                (bundle / "timeline.jsonl").write_text(json.dumps(bad_row) + "\n", encoding="utf-8")
                with (
                    mock.patch.object(op, "launch", return_value=fake_proc),
                    mock.patch.object(op, "wait", return_value=None),
                ):
                    with self.assertRaisesRegex(SessionError, "dry-run"):
                        op.read_only(
                            {"runner": self.root, "producer": self.root, "scorer": self.root},
                            directory,
                            directory / "op.log",
                            ({"window": WINDOW.identity()}, {"hwnd": WINDOW.hwnd}),
                        )

    def test_prerequisites_probes_ffv1_and_reports_missing_tools(self) -> None:
        op = Operation(self.root / "store", lambda *_: None, inventory=lambda: [])
        seen_cmds: list[list[object]] = []
        fake_paths = {
            "node": "/opt/tools/node",
            "ffmpeg": "/opt/tools/ffmpeg",
            "ffprobe": "/opt/tools/ffprobe",
        }

        def record_run(args, log, timeout=90):
            seen_cmds.append(list(args))

        with (
            mock.patch("operator_session.shutil.which", side_effect=lambda name, path=None: fake_paths.get(name)),
            mock.patch.object(op, "run", side_effect=record_run),
        ):
            op.prerequisites(self.root / "pre.log", live=False)

        self.assertEqual(seen_cmds[1][0], "/opt/tools/ffmpeg")
        self.assertIn("ffv1", seen_cmds[1])
        probe_path = Path(str(seen_cmds[1][-1]))
        self.assertEqual(probe_path.suffix, ".mkv")
        self.assertFalse(probe_path.parent.exists())
        self.assertEqual(seen_cmds[2][0], "/opt/tools/ffprobe")
        self.assertEqual(Path(str(seen_cmds[2][-1])), probe_path)

        with mock.patch("operator_session.shutil.which", side_effect=lambda name, path=None: None if name == "ffprobe" else f"/bin/{name}"):
            with self.assertRaisesRegex(SessionError, "Thiếu công cụ: ffprobe"):
                op.prerequisites(self.root / "pre.log", live=False)

    def test_single_instance_lock_blocks_second_launch_before_tk(self) -> None:
        import operator_ui

        store_a = self.root / "store-a"
        store_b = self.root / "store-b"
        duplicates: list[Path] = []
        with operator_ui.SingleInstanceLock(store_a) as first:
            self.assertTrue(first.acquired)
            with operator_ui.SingleInstanceLock(store_b) as separate:
                self.assertTrue(separate.acquired)
            with (
                mock.patch("operator_ui.tk.Tk") as tk_cls,
                mock.patch("operator_ui.Operator") as op_cls,
            ):
                rc = operator_ui.main(store=store_a, on_duplicate=duplicates.append)
        self.assertEqual(rc, 1)
        self.assertEqual(duplicates, [store_a])
        tk_cls.assert_not_called()
        op_cls.assert_not_called()

        with operator_ui.SingleInstanceLock(store_a) as relaunched:
            self.assertTrue(relaunched.acquired)


if __name__ == "__main__":
    unittest.main()
