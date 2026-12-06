"""Tests for scoring real OCR crop PNGs with Tesseract against dual-pass truth."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import score_crops_tesseract as scorer  # noqa: E402
from tft_hud_ocr.colab_budget import PolicyViolationError  # noqa: E402


class ScoreCropsTesseractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.crops_dir = self.root / "crops"
        self.crops_dir.mkdir()
        self.manifest_path = self.root / "ocr-crops.manifest.json"
        self.truth_path = self.root / "truth.json"
        self.out_path = self.root / "observations.json"

    def _add_crop(self, name_suffix: str, payload: bytes) -> tuple[str, dict]:
        digest = hashlib.sha256(payload).hexdigest()
        file_name = f"{digest}-{name_suffix}.png"
        (self.crops_dir / file_name).write_bytes(payload)
        return digest, {
            "file_name": file_name,
            "sha256": digest,
            "size_bytes": len(payload),
            "split": "ocr-crops",
            "evidence_kind": "real",
            "patch": "19.1b",
            "video_id": "0CseJ-zAMdw",
        }

    def test_scores_readable_crops_skips_unknown_and_clamps_confidence(self):
        d_gold, e_gold = self._add_crop("gold-000001", b"gold-bytes")
        d_stage, e_stage = self._add_crop("stage-000001", b"stage-bytes")
        d_shop, e_shop = self._add_crop("shop_slot_1-000001", b"shop-bytes")
        d_empty, e_empty = self._add_crop("shop_slot_3-000001", b"empty-bytes")
        d_unk, e_unk = self._add_crop("level-000001", b"unk-bytes")

        self.manifest_path.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [e_gold, e_stage, e_shop, e_empty, e_unk],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            "crop_ground_truth": {
                d_gold: {"field": "gold", "crop_status": "observed", "value": 24},
                d_stage: {"field": "stage", "crop_status": "observed", "value": "2-3"},
                d_shop: {"field": "shop_slot_1", "crop_status": "observed", "value": "Syndra"},
                d_empty: {"field": "shop_slot_3", "crop_status": "empty", "value": "empty"},
                d_unk: {"field": "level", "crop_status": "obscured", "value": None},
            }
        }), encoding="utf-8")

        tsv_by_name = {
            e_gold["file_name"]: "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t10\t2\t20\t12\t94.6\t24\n",
            e_stage["file_name"]: "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t10\t2\t20\t12\t88.2\t2-3\n",
            e_shop["file_name"]: "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t10\t2\t20\t12\t41.0\tAhri\n",
            e_empty["file_name"]: "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t10\t2\t20\t12\t-1\t\n",
        }

        def fake_run(cmd, **_kwargs):
            name = Path(cmd[1]).name
            if name not in tsv_by_name:
                self.fail(f"Unknown crop {name} must not be passed to tesseract")
            return subprocess.CompletedProcess(cmd, 0, stdout=tsv_by_name[name].encode("utf-8"))

        with mock.patch.object(subprocess, "run", side_effect=fake_run):
            rc = scorer.main([
                "--crops-manifest", str(self.manifest_path),
                "--crops-dir", str(self.crops_dir),
                "--ground-truth", str(self.truth_path),
                "--out-observations", str(self.out_path),
            ])
        self.assertEqual(rc, 0)
        obs = json.loads(self.out_path.read_text(encoding="utf-8"))
        self.assertEqual(obs[d_gold], {"confidence": 95, "correct": True})
        self.assertEqual(obs[d_stage], {"confidence": 88, "correct": True})
        self.assertEqual(obs[d_shop], {"confidence": 41, "correct": False})
        self.assertEqual(obs[d_empty], {"confidence": 0, "correct": True})
        self.assertNotIn(d_unk, obs)

    def test_rejects_sha_mismatch_and_synthetic_manifest(self):
        digest, entry = self._add_crop("gold-000001", b"real-gold")
        (self.crops_dir / entry["file_name"]).write_bytes(b"tampered")
        self.manifest_path.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [entry],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            digest: {"field": "gold", "crop_status": "observed", "value": 10},
        }), encoding="utf-8")
        with self.assertRaisesRegex(PolicyViolationError, "SHA-256 mismatch"):
            scorer.score_crops(self.manifest_path, self.crops_dir, self.truth_path)

        # Restore untampered crop bytes so synthetic rejection is proven independent of SHA-256 check.
        (self.crops_dir / entry["file_name"]).write_bytes(b"real-gold")
        synthetic_manifest = self.root / "synthetic.manifest.json"
        synthetic_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "synthetic",
            "entries": [{**entry, "evidence_kind": "synthetic"}],
        }), encoding="utf-8")
        with self.assertRaisesRegex(PolicyViolationError, "real evidence"):
            scorer.score_crops(synthetic_manifest, self.crops_dir, self.truth_path)

    def test_case_normalization_field_mismatch_and_nan_confidence(self):
        d_gold, e_gold = self._add_crop("gold-000001", b"gold-upper")
        self.manifest_path.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [e_gold],
        }), encoding="utf-8")
        # Mixed-case matching field works and NaN confidence row is skipped safely -> 0 conf.
        self.truth_path.write_text(json.dumps({
            d_gold: {"field": "GOLD", "crop_status": "observed", "value": 15},
        }), encoding="utf-8")
        nan_tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t10\t2\t20\t12\tnan\t15\n"
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout=nan_tsv.encode("utf-8"))):
            obs = scorer.score_crops(self.manifest_path, self.crops_dir, self.truth_path)
        self.assertEqual(obs[d_gold], {"confidence": 0, "correct": False})

        # Mismatched truth field vs filename field fails closed.
        self.truth_path.write_text(json.dumps({
            d_gold: {"field": "level", "crop_status": "observed", "value": 15},
        }), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "disagrees"):
            scorer.score_crops(self.manifest_path, self.crops_dir, self.truth_path)


if __name__ == "__main__":
    unittest.main()
