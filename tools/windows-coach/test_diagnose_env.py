"""Unit tests for the read-only Windows Coach environment diagnostic CLI (CODEX-4)."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import diagnose_env  # noqa: E402


class DiagnoseEnvTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_diagnose_environment_succeeds_and_emits_valid_json(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = diagnose_env.main(["--json", "--allow-missing-media"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["schema"], diagnose_env.DIAGNOSE_SCHEMA)
        self.assertTrue(report["read_only"])
        self.assertTrue(report["offline"])
        self.assertTrue(report["ok"])

        checks = report["checks"]
        lock = checks["single_instance_lock"]
        self.assertEqual(lock["status"], "ok")
        self.assertTrue(lock["acquired"])
        self.assertTrue(lock["duplicate_blocked"])
        self.assertTrue(lock["released_cleanly"])

        roi = checks["roi_profiles"]
        self.assertEqual(roi["status"], "ok")
        self.assertEqual(roi["resolutions"]["1080p"]["size"], [1920, 1080])
        self.assertEqual(roi["resolutions"]["4K"]["size"], [3840, 2160])
        self.assertEqual(roi["resolutions"]["1080p"]["shop_slots"], 5)
        self.assertEqual(roi["resolutions"]["4K"]["shop_slots"], 5)

        contracts = checks["contracts"]
        self.assertEqual(contracts["status"], "ok")
        self.assertTrue(contracts["unknown_nonzero"])
        self.assertTrue(contracts["synthetic_real_separated"])
        self.assertTrue(contracts["gate_g1_checked"])

    def test_human_readable_output_and_ffv1_mocked_probe(self) -> None:
        def fake_which(name: str, path: str | None = None) -> str | None:
            if name in ("ffmpeg", "ffprobe"):
                return f"/fake/bin/{name}"
            return None

        def fake_run(cmd: list[str], capture_output: bool = True, text: bool = True, timeout: int = 20):
            if "ffmpeg" in cmd[0]:
                Path(cmd[-1]).write_bytes(b"fake-mkv")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="ffv1\n", stderr="")

        with mock.patch("shutil.which", side_effect=fake_which):
            media = diagnose_env.check_media_tools(probe_ffv1=True, runner=fake_run)
        self.assertEqual(media["status"], "ok")
        self.assertTrue(media["ffv1_ready"])
        self.assertEqual(media["codec_detected"], "ffv1")

        report = {
            "schema": diagnose_env.DIAGNOSE_SCHEMA,
            "read_only": True,
            "offline": True,
            "ok": True,
            "checks": {
                "media_tools": media,
                "single_instance_lock": {"status": "ok", "detail": None},
                "roi_profiles": {"status": "ok", "detail": None},
                "contracts": {"status": "ok", "detail": None},
            },
        }
        text = diagnose_env.format_human_report(report)
        self.assertIn("OK", text)
        self.assertIn("[OK] media_tools", text)
        self.assertIn("[OK] single_instance_lock", text)
        self.assertIn("[OK] roi_profiles", text)
        self.assertIn("[OK] contracts", text)

    def test_missing_media_tools_and_bad_roi_profile_fail_cleanly(self) -> None:
        with mock.patch("shutil.which", return_value=None):
            strict_report = diagnose_env.diagnose_environment(allow_missing_media=False)
            lenient_report = diagnose_env.diagnose_environment(allow_missing_media=True)
        self.assertFalse(strict_report["ok"])
        self.assertEqual(strict_report["checks"]["media_tools"]["status"], "missing")
        self.assertTrue(lenient_report["ok"])

        bad_roi = self.root / "bad_roi.json"
        bad_roi.write_text(json.dumps({"gold": [0.9, 0.2, 0.1, 0.8]}), encoding="utf-8")
        roi_res = diagnose_env.check_roi_profiles(bad_roi)
        self.assertEqual(roi_res["status"], "error")
        self.assertIn("ROI profile load failed", roi_res["detail"])

    def test_skip_ffv1_wrong_codec_none_stdout_and_cli_exit_one(self) -> None:
        with mock.patch("shutil.which", return_value="/fake/tool"):
            skipped = diagnose_env.check_media_tools(probe_ffv1=False)
            self.assertEqual(skipped["status"], "ok")
            self.assertIsNone(skipped["ffv1_ready"])

            def bad_codec_run(cmd: list[str], capture_output: bool = True, text: bool = True, timeout: int = 20):
                if "ffmpeg" in cmd[0]:
                    Path(cmd[-1]).write_bytes(b"fake-mkv")
                    return subprocess.CompletedProcess(cmd, 0, stdout=None, stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout=None, stderr="")

            err_media = diagnose_env.check_media_tools(probe_ffv1=True, runner=bad_codec_run)
            self.assertEqual(err_media["status"], "error")
            self.assertFalse(err_media["ffv1_ready"])
            self.assertIsNone(err_media["codec_detected"])

        buf = io.StringIO()
        with mock.patch("shutil.which", return_value=None):
            with redirect_stdout(buf):
                rc = diagnose_env.main([])
        self.assertEqual(rc, 1)
        self.assertIn("[MISSING] media_tools", buf.getvalue())

        overlap_roi = self.root / "overlap_roi.json"
        overlap_roi.write_text(
            json.dumps({
                "shop": [[0.1, 0.9, 0.4, 1.0], [0.3, 0.9, 0.5, 1.0], [0.55, 0.9, 0.65, 1.0], [0.7, 0.9, 0.8, 1.0], [0.85, 0.9, 0.95, 1.0]]
            }),
            encoding="utf-8",
        )
        overlap_res = diagnose_env.check_roi_profiles(overlap_roi)
        self.assertEqual(overlap_res["status"], "error")
        self.assertIn("overlaps", overlap_res["detail"])


if __name__ == "__main__":
    unittest.main()
