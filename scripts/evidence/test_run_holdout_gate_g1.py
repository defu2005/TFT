"""Tests for the blind W10-01 holdout inference and Gate G1 runner."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

EVIDENCE_DIR = Path(__file__).resolve().parent
if str(EVIDENCE_DIR) not in sys.path:
    sys.path.insert(0, str(EVIDENCE_DIR))

import eval_gate_g1  # noqa: E402
import run_holdout_gate_g1 as runner  # noqa: E402


def _manifest_entry(
    seed: int,
    video_id: str,
    *,
    split: str,
    evidence_kind: str = "real",
    expected: dict | None = None,
    file_name: str | None = None,
) -> dict:
    row = {
        "file_name": file_name or f"youtube-{video_id}.mp4",
        "sha256": f"{seed:064x}",
        "size_bytes": 10000 + seed,
        "split": split,
        "evidence_kind": evidence_kind,
        "patch": "19.x",
        "source": f"https://www.youtube.com/watch?v={video_id}",
        "drive_file_id": f"1DriveFile_{seed:012d}",
        "recorded_at": "2026-12-06T12:00:00Z",
        "video_id": video_id,
        "canonical_url": f"https://www.youtube.com/watch?v={video_id}",
        "ruleset_id": "set19_live",
        "patch_status": "pinned",
    }
    if expected is not None:
        row["expected"] = expected
    return row


class RunHoldoutGateG1Tests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

        self.calib_path = self.root / "calibration.manifest.json"
        self.crops_path = self.root / "ocr-crops.manifest.json"
        self.vods_path = self.root / "vods.manifest.json"
        self.holdout_path = self.root / "holdout.manifest.json"
        self.pred_path = self.root / "predictions.json"
        self.receipt_path = self.root / "gate_g1_receipt.json"
        self.ckpt_dir = self.root / "checkpoints"
        self.ckpt_dir.mkdir()

        self.calib_path.write_text(
            json.dumps({
                "schema": "tft.evidence.manifest.v1",
                "split": "calibration",
                "evidence_kind": "real",
                "entries": [_manifest_entry(1, "CalibVod001", split="calibration")],
            }),
            encoding="utf-8",
        )
        self.crops_path.write_text(
            json.dumps({
                "schema": "tft.evidence.manifest.v1",
                "split": "ocr-crops",
                "evidence_kind": "real",
                "entries": [_manifest_entry(2, "OcrOnlyVod1", split="ocr-crops")],
            }),
            encoding="utf-8",
        )
        self.vods_path.write_text(
            json.dumps({
                "schema": "tft.evidence.manifest.v1",
                "split": "vods",
                "evidence_kind": "real",
                "vod_assignments": [{"video_id": "VodsOnly001", "evidence_kind": "real"}],
            }),
            encoding="utf-8",
        )
        (self.ckpt_dir / "ckpt-batch-4.json").write_text(
            json.dumps({
                "evidence_kind": "real",
                "metrics": {
                    "total_entries": 119,
                    "processed_entries": 119,
                    "labeled_entries": 119,
                    "confidence_threshold": 80,
                },
            }),
            encoding="utf-8",
        )

    def test_blind_predictor_passes_50_real_samples_and_strips_expected(self) -> None:
        holdout_rows = [
            {
                **_manifest_entry(
                    100 + idx,
                    f"Holdout{idx:04d}",
                    split="holdout-sealed",
                    expected={"gold": 0 if idx == 0 else None, "level": 6},
                ),
                "gold_unknown": idx != 0,
                "hudGoldUnknown": idx != 0,
            }
            for idx in range(50)
        ]
        self.holdout_path.write_text(
            json.dumps({
                "schema": "tft.evidence.manifest.v1",
                "split": "holdout-sealed",
                "evidence_kind": "real",
                "entries": holdout_rows,
            }),
            encoding="utf-8",
        )

        seen_inputs: list[dict] = []

        def fake_blind_predictor(blind_sample: dict, resolution) -> dict:
            seen_inputs.append(blind_sample)
            for forbidden in (
                "expected", "ground_truth", "label", "labels", "truth",
                "gold_unknown", "hudGoldUnknown", "level_unknown", "hudLevelUnknown",
            ):
                self.assertNotIn(forbidden, blind_sample)
            self.assertEqual(resolution.threshold, 80)
            is_first = blind_sample["video_id"] == "Holdout0000"
            return {"gold": 0 if is_first else None, "gold_unknown": not is_first, "level": 6}

        receipt = runner.run_holdout_gate_g1(
            holdout_manifest_path=self.holdout_path,
            predictions_out_path=self.pred_path,
            receipt_out_path=self.receipt_path,
            calibration_manifest_path=self.calib_path,
            ocr_crops_manifest_path=self.crops_path,
            checkpoint_dir=self.ckpt_dir,
            min_samples=50,
            require_ruleset_isolation=True,
            predictor=fake_blind_predictor,
        )
        self.assertEqual(len(seen_inputs), 50)
        self.assertEqual(receipt["decision"], "PASS")
        self.assertFalse(receipt["order1_a06_a10_unwired"])
        self.assertEqual(receipt["unknown_coercion"], 0)
        self.assertEqual(receipt["sample_count"], 50)

    def test_ephemeral_decoder_fails_closed_on_missing_or_low_confidence_and_unknown_flags(self) -> None:
        media_dir = self.root / "media"
        media_dir.mkdir()
        stub_bytes = b"stub-media"
        (media_dir / "youtube-EphemVod1.mp4").write_bytes(stub_bytes)

        blind_row = _manifest_entry(
            500, "EphemVod1", split="holdout-sealed", expected={"gold": 0, "level": None}
        )
        blind_row["sha256"] = hashlib.sha256(stub_bytes).hexdigest()
        blind = runner._strip_blind_sample(blind_row, media_dir=media_dir)
        res = runner.threshold_cfg.load_set19_confidence_threshold(self.ckpt_dir)

        temp_dirs: list[Path] = []

        def fake_extract(media_p: Path, out_png: Path) -> Path:
            temp_dirs.append(out_png.parent)
            out_png.write_bytes(b"fake-png")
            return out_png

        class FakeOcrShapeReader:
            def __init__(self, _profile, min_conf):
                self.min_conf = min_conf

            def read(self, _frame_path: Path) -> dict:
                return {
                    "hudDetected": True,
                    "gold": 0,
                    "level": 7,
                    "ocr": [{"text": "0", "confidence": 92.0}, {"text": "Lvl 7", "confidence": 40.0}],
                    # Unparseable high-confidence levelRetry must NOT raise level confidence!
                    "levelRetry": {"text": "garbage", "confidence": 99.0},
                }

        pred = runner.default_ephemeral_predictor(
            blind, res, frame_extractor=fake_extract, hud_reader_factory=FakeOcrShapeReader
        )
        self.assertEqual(pred["gold"], 0)
        self.assertIsNone(pred["level"])
        self.assertTrue(pred["level_unknown"])
        self.assertTrue(temp_dirs and not temp_dirs[0].exists())

        # Matching levelRetry >= 80 threshold MUST be accepted.
        class MatchingRetryReader:
            def __init__(self, _profile, _min_conf):
                pass

            def read(self, _frame_path: Path) -> dict:
                return {
                    "hudDetected": True,
                    "gold": 0,
                    "level": 7,
                    "ocr": [{"text": "0", "confidence": 92.0}, {"text": "?", "confidence": 30.0}],
                    "levelRetry": {"text": "Lvl 7", "confidence": 85.0},
                }

        retry_pred = runner.default_ephemeral_predictor(
            blind, res, frame_extractor=fake_extract, hud_reader_factory=MatchingRetryReader
        )
        self.assertEqual(retry_pred["level"], 7)

        # Missing confidence and upstream unknown flags must fail closed to None
        class MissingConfReader:
            def __init__(self, _profile, _min_conf):
                pass

            def read(self, _frame_path: Path) -> dict:
                return {"hudDetected": True, "gold": 0, "gold_unknown": True, "level": 8}

        closed_pred = runner.default_ephemeral_predictor(
            blind, res, frame_extractor=fake_extract, hud_reader_factory=MissingConfReader
        )
        self.assertIsNone(closed_pred["gold"])
        self.assertIsNone(closed_pred["level"])
        self.assertTrue(closed_pred["gold_unknown"])
        self.assertTrue(closed_pred["level_unknown"])

        # Swapped/tampered media bytes must fail SHA-256 verification before decode/OCR runs.
        (media_dir / "youtube-EphemVod1.mp4").write_bytes(b"swapped-calibration-media")
        extract_called = False

        def fail_if_called(media_p: Path, out_png: Path) -> Path:
            nonlocal extract_called
            extract_called = True
            return out_png

        with self.assertRaisesRegex(eval_gate_g1.PolicyViolationError, "SHA-256 mismatch"):
            runner.default_ephemeral_predictor(
                blind, res, frame_extractor=fail_if_called, hud_reader_factory=FakeOcrShapeReader
            )
        self.assertFalse(extract_called)

    def test_security_disjointness_traversal_synthetic_candidate_and_ffmpeg_failures(self) -> None:
        # 1. Explicit OR missing default vods.manifest.json must raise FileNotFoundError before inference
        clean_row = _manifest_entry(202, "CleanVod202", split="holdout-sealed", expected={"gold": None})
        self.holdout_path.write_text(json.dumps([clean_row]), encoding="utf-8")
        with self.assertRaises(FileNotFoundError):
            runner.run_holdout_gate_g1(
                holdout_manifest_path=self.holdout_path,
                predictions_out_path=self.pred_path,
                receipt_out_path=self.receipt_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                vods_manifest_path=self.root / "missing-vods.manifest.json",
            )
        vods_backup = self.vods_path.read_text(encoding="utf-8")
        self.vods_path.unlink()
        try:
            with self.assertRaises(FileNotFoundError):
                runner.run_holdout_gate_g1(
                    holdout_manifest_path=self.holdout_path,
                    predictions_out_path=self.pred_path,
                    receipt_out_path=self.receipt_path,
                    calibration_manifest_path=self.calib_path,
                    ocr_crops_manifest_path=self.crops_path,
                )
        finally:
            self.vods_path.write_text(vods_backup, encoding="utf-8")

        # 2. Traversal in file_name must be rejected before resolution
        media_dir = self.root / "media"
        media_dir.mkdir(exist_ok=True)
        for bad_name in ("../../etc/passwd", "/abs/path.mp4", "../escape.mp4"):
            with self.assertRaises(runner.GateG1RunnerError):
                runner._strip_blind_sample(
                    _manifest_entry(203, "TravVod", split="holdout-sealed", file_name=bad_name),
                    media_dir=media_dir,
                )

        # 3. Path collision with calibration manifest must fail
        with self.assertRaises(ValueError):
            runner.run_holdout_gate_g1(
                holdout_manifest_path=self.holdout_path,
                predictions_out_path=self.calib_path,
                receipt_out_path=self.receipt_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
            )

        # 4. Synthetic holdout rejected; candidate -> verified fails Gate G1
        self.holdout_path.write_text(
            json.dumps([_manifest_entry(204, "SynVod", split="holdout-sealed", evidence_kind="synthetic")]),
            encoding="utf-8",
        )
        with self.assertRaises(eval_gate_g1.PolicyViolationError):
            runner.run_holdout_gate_g1(
                holdout_manifest_path=self.holdout_path,
                predictions_out_path=self.pred_path,
                receipt_out_path=self.receipt_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
            )

        cand_row = _manifest_entry(
            205, "CandVod", split="holdout-sealed", expected={"gold": {"status": "candidate", "value": 12}}
        )
        self.holdout_path.write_text(json.dumps([cand_row]), encoding="utf-8")
        cand_receipt = runner.run_holdout_gate_g1(
            holdout_manifest_path=self.holdout_path,
            predictions_out_path=self.pred_path,
            receipt_out_path=self.receipt_path,
            calibration_manifest_path=self.calib_path,
            ocr_crops_manifest_path=self.crops_path,
            min_samples=1,
            predictor=lambda _s, _r: {"gold": {"status": "verified", "value": 12}},
        )
        self.assertEqual(cand_receipt["decision"], "FAIL")

        # 5. CLI handles TimeoutExpired cleanly (exit 1) and preserves image suffix in fast-path
        jpg = media_dir / "sample.jpg"
        jpg.write_bytes(b"fake-jpg-bytes")
        with tempfile.TemporaryDirectory() as work_d:
            extracted = runner._extract_ephemeral_frame(jpg, Path(work_d))
            self.assertEqual(extracted.suffix, ".jpg")

        vid = media_dir / "youtube-CleanVod202.mp4"
        mp4_bytes = b"mp4-bytes"
        vid.write_bytes(mp4_bytes)
        clean_row["sha256"] = hashlib.sha256(mp4_bytes).hexdigest()
        self.holdout_path.write_text(json.dumps([clean_row]), encoding="utf-8")
        with mock.patch("shutil.which", return_value="/fake/ffmpeg"), mock.patch(
            "subprocess.run", side_effect=subprocess.TimeoutExpired("ffmpeg", 30)
        ):
            rc = runner.main([
                "--holdout-manifest", str(self.holdout_path),
                "--predictions", str(self.pred_path),
                "--output", str(self.receipt_path),
                "--calibration-manifest", str(self.calib_path),
                "--ocr-crops-manifest", str(self.crops_path),
                "--media-dir", str(media_dir),
            ])
        self.assertEqual(rc, 1)

    def test_auto_resolves_default_threshold_config_and_respects_explicit_threshold_config(self) -> None:
        clean_row = _manifest_entry(301, "AutoThreshVod", split="holdout-sealed", expected={"gold": 15, "level": 6})
        self.holdout_path.write_text(json.dumps([clean_row]), encoding="utf-8")
        auto_receipt = runner.run_holdout_gate_g1(
            holdout_manifest_path=self.holdout_path,
            predictions_out_path=self.pred_path,
            receipt_out_path=self.receipt_path,
            calibration_manifest_path=self.calib_path,
            ocr_crops_manifest_path=self.crops_path,
            min_samples=1,
            predictor=lambda _s, r: {"gold": 15 if r.threshold == 92 else None, "level": 6},
        )
        self.assertEqual(auto_receipt["decision"], "PASS")
        pred_doc = json.loads(self.pred_path.read_text(encoding="utf-8"))
        self.assertEqual(pred_doc["threshold_used"], 92)
        self.assertEqual(pred_doc["threshold_source"], "threshold_config")

        custom_cfg = self.root / "custom-threshold.json"
        custom_cfg.write_text(
            json.dumps({
                "schema": "tft.hud_ocr.threshold.v1",
                "evidence_kind": "real",
                "unknown_policy": "unknown != 0",
                "threshold": 81,
                "source": "checkpoint",
                "fallback_reason": None,
                "checkpoint_file": "ckpt-batch-2.json",
                "processed_entries": 20,
                "total_entries": 20,
                "labeled_entries": 20,
                "balanced_accuracy": None,
            }),
            encoding="utf-8",
        )
        custom_pred = self.root / "custom-predictions.json"
        custom_receipt = self.root / "custom-receipt.json"
        seen_thresholds: list[int] = []

        def fake_default_pred(_blind, resolution, **_kwargs):
            seen_thresholds.append(resolution.threshold)
            return {"gold": 15, "level": 6}

        with mock.patch.object(runner, "default_ephemeral_predictor", side_effect=fake_default_pred):
            rc = runner.main([
                "--holdout-manifest", str(self.holdout_path),
                "--predictions", str(custom_pred),
                "--output", str(custom_receipt),
                "--calibration-manifest", str(self.calib_path),
                "--ocr-crops-manifest", str(self.crops_path),
                "--threshold-config", str(custom_cfg),
                "--min-samples", "1",
            ])
        self.assertEqual(rc, 0)
        self.assertEqual(seen_thresholds, [81])
        custom_doc = json.loads(custom_pred.read_text(encoding="utf-8"))
        self.assertEqual(custom_doc["threshold_used"], 81)
        self.assertEqual(custom_doc["threshold_source"], "threshold_config")

        bad_pred = self.root / "bad-predictions.json"
        bad_receipt = self.root / "bad-receipt.json"
        bad_cfg = self.root / "bad-threshold.json"
        bad_cfg.write_text(json.dumps({"threshold": 0}), encoding="utf-8")
        for cfg_arg in (self.root / "missing-threshold.json", bad_cfg):
            rc_bad = runner.main([
                "--holdout-manifest", str(self.holdout_path),
                "--predictions", str(bad_pred),
                "--output", str(bad_receipt),
                "--calibration-manifest", str(self.calib_path),
                "--ocr-crops-manifest", str(self.crops_path),
                "--threshold-config", str(cfg_arg),
                "--min-samples", "1",
            ])
            self.assertEqual(rc_bad, 1)
            self.assertFalse(bad_pred.exists())
            self.assertFalse(bad_receipt.exists())


if __name__ == "__main__":
    unittest.main()
