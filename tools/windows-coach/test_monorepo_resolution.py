"""Tests verifying monorepo-native component resolution without remote SHA pin fetches."""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from operator_session import Operation  # noqa: E402
import diagnose_env  # noqa: E402


class MonorepoResolutionTests(unittest.TestCase):
    def test_local_vision_diagnostic_smoke_test_passes(self) -> None:
        result = diagnose_env.check_local_vision_ready()
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["unknown_nonzero"])

    def test_local_vision_diagnostic_rejects_non_object_model_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_model = pathlib.Path(tmp) / "null-model.json"
            bad_model.write_text("null", encoding="utf-8")
            original_model = diagnose_env.LOCAL_VISION_MODEL
            diagnose_env.LOCAL_VISION_MODEL = bad_model
            try:
                result = diagnose_env.check_local_vision_ready()
            finally:
                diagnose_env.LOCAL_VISION_MODEL = original_model
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["unknown_nonzero"])
        self.assertIn("object", result["detail"])

    def test_components_resolves_local_monorepo_without_git_fetch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            op = Operation(pathlib.Path(tmp), lambda *_: None)
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("TFT_COACH_FORCE_REMOTE_PINS", None)
                with mock.patch.object(op, "run") as mocked_run:
                    parts = op.components(pathlib.Path(tmp) / "op.log", fetch=True)
                    mocked_run.assert_not_called()
            expected_root = TOOLS_DIR.parents[1]
            self.assertEqual(parts, {
                "runner": expected_root,
                "producer": expected_root,
                "scorer": expected_root,
            })


if __name__ == "__main__":
    unittest.main()
