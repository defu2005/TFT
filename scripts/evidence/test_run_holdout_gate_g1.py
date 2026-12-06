"""Tests for the blind W10-01 holdout inference and Gate G1 runner."""

from __future__ import annotations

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
            _manifest_entry(
                100 + idx,
                f"Holdout{idx:04d}",
                split="holdout-sealed",
                expected={"gold": 0 if idx == 0 else None, "level": 6},
            )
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
            for forbidden in ("expected", "ground_truth", "label", "labels", "truth"):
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
        (media_dir / "youtube-EphemVod1.mp4").write_bytes(b"stub-media")

        blind_row = _manifest_entry(
            500, "EphemVod1", split="holdout-sealed", expected={"gold": 0, "level": None}
        )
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
                }

        pred = runner.default_ephemeral_predictor(
            blind, res, frame_extractor=fake_extract, hud_reader_factory=FakeOcrShapeReader
        )
        self.assertEqual(pred["gold"], 0)
        self.assertIsNone(pred["level"])
        self.assertTrue(pred["level_unknown"])
        self.assertTrue(temp_dirs and not temp_dirs[0].exists())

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

    def test_security_disjointness_traversal_synthetic_candidate_and_ffmpeg_failures(self) -> None:
        # 1. Explicit missing --vods-manifest must raise FileNotFoundError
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
        vid.write_bytes(b"mp4-bytes")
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


if __name__ == "__main__":
    unittest.main()
