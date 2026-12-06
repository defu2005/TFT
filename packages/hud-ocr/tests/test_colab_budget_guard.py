"""Tests for Colab Pro finite GPU budget guard and CPU dedup."""

from __future__ import annotations

import ast
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

PKG_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from colab_calibrate_set19 import load_entries, load_joined_entries, run_calibration  # noqa: E402
from export_calibration_labels import export_calibration_labels  # noqa: E402
from tft_hud_ocr.colab_budget import GpuBudgetGuard, PolicyViolationError, auto_disconnect_colab  # noqa: E402


class ColabBudgetGuardTests(unittest.TestCase):
    def test_rejects_holdout_sealed_and_mixed_synthetic_real(self) -> None:
        with self.assertRaises(PolicyViolationError):
            GpuBudgetGuard.prepare_calibration_entries([
                {"split": "holdout-sealed", "evidence_kind": "real", "sha256": "a" * 64}
            ])
        with self.assertRaises(PolicyViolationError):
            GpuBudgetGuard.prepare_calibration_entries([
                {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64},
                {"split": "calibration", "evidence_kind": "synthetic", "sha256": "b" * 64},
            ])

    def test_cpu_sha256_deduplication_and_budget_stop_checkpoint(self) -> None:
        deduped = GpuBudgetGuard.prepare_calibration_entries([
            {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64, "crop": "1.png"},
            {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64, "crop": "dup.png"},
            {"split": "calibration", "evidence_kind": "real", "sha256": "b" * 64, "crop": "2.png"},
        ])
        self.assertEqual(len(deduped), 2)

        t = [100.0]
        guard = GpuBudgetGuard(max_gpu_minutes=5.0, checkpoint_every_batches=2, clock=lambda: t[0])
        guard.start()
        self.assertFalse(guard.should_stop())
        t[0] += 360.0  # 6 minutes > 5.0
        self.assertTrue(guard.should_stop())

        with tempfile.TemporaryDirectory() as tmp:
            ckpt = guard.checkpoint_if_due(1, pathlib.Path(tmp), {"acc": 0.91})
            self.assertIsNotNone(ckpt)
            doc = json.loads(ckpt.read_text(encoding="utf-8"))
            self.assertTrue(doc["stopped_on_budget"])
        self.assertFalse(auto_disconnect_colab())


    def test_calibration_cli_dry_run(self) -> None:
        entry = {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64}
        cases = (
            ("calibration", {"entries": [entry, entry]}, 0, "1 unique calibration entries"),
            ("holdout", [{**entry, "split": "holdout-sealed"}], 1, "holdout-sealed"),
            ("mixed", [entry, {**entry, "evidence_kind": "synthetic"}], 1, "mixes evidence_kind"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            manifest = pathlib.Path(tmp) / "manifest.json"
            checkpoints = pathlib.Path(tmp) / "checkpoints"
            for name, payload, status, message in cases:
                with self.subTest(name=name):
                    manifest.write_text(json.dumps(payload), encoding="utf-8")
                    result = subprocess.run(
                        [
                            sys.executable, str(PKG_ROOT / "colab_calibrate_set19.py"),
                            "--manifest", str(manifest),
                            "--checkpoint-dir", str(checkpoints),
                            "--dry-run", "--no-disconnect",
                        ],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertIn(message, result.stdout + result.stderr)
                    self.assertFalse(checkpoints.exists())

    def test_calibration_cli_checkpoints_labeled_batches(self) -> None:
        entries = [
            {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64,
             "confidence": 45, "correct": False},
            {"split": "calibration", "evidence_kind": "real", "sha256": "b" * 64,
             "confidence": 85, "correct": True},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            manifest = pathlib.Path(tmp) / "manifest.json"
            manifest.write_text(json.dumps(entries), encoding="utf-8")
            checkpoints = pathlib.Path(tmp) / "checkpoints"
            result = subprocess.run(
                [
                    sys.executable, str(PKG_ROOT / "colab_calibrate_set19.py"),
                    "--manifest", str(manifest), "--checkpoint-dir", str(checkpoints),
                    "--batch-size", "1", "--no-disconnect",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sorted(path.name for path in checkpoints.iterdir()), [
                "ckpt-batch-1.json", "ckpt-batch-2.json",
            ])
            checkpoint = json.loads((checkpoints / "ckpt-batch-2.json").read_text(encoding="utf-8"))
            self.assertEqual(checkpoint["max_gpu_minutes"], 25)
            self.assertEqual(checkpoint["metrics"]["processed_entries"], 2)
            self.assertEqual(checkpoint["metrics"]["confidence_threshold"], 85)

    def test_joined_calibration_cli(self) -> None:
        crop = {"split": "ocr-crops", "evidence_kind": "real", "sha256": "a" * 64}
        unreviewed_label = {
            "split": "labels", "evidence_kind": "real", "sha256": "b" * 64,
            "crop_sha256": crop["sha256"], "confidence": 85, "correct": True,
        }
        label = {**unreviewed_label, "verdict": "PROMOTE_CANONICAL"}
        missing_approval = "Labels manifest entries require explicit PROMOTE_CANONICAL status/verdict"
        cases = (
            ([crop, crop], [label], 0, "Processed 1 of 1"),
            ([crop], [{**label, "split": "holdout-sealed"}], 1, "holdout-sealed"),
            ([{**crop, "split": "holdout-sealed"}], [label], 1, "holdout-sealed"),
            ([crop], [{**label, "evidence_kind": "synthetic"}], 1, "synthetic"),
            ([{**crop, "evidence_kind": "synthetic"}], [label], 1, "synthetic"),
            ([crop], [label, {**label, "verdict": "HOLD_FOR_REVIEW"}], 1, "PROMOTE_CANONICAL"),
            ([crop], [{**label, "status": "HOLD_FOR_REVIEW"}], 1, "PROMOTE_CANONICAL"),
            ([crop], [unreviewed_label], 1, missing_approval),
            ([crop], [{**unreviewed_label, "status": None, "verdict": None}], 1, missing_approval),
            ([crop], [{**label, "crop_sha256": "c" * 64}], 1, "matching crop"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for index, (crops, labels, status, message) in enumerate(cases):
                with self.subTest(message=message, index=index):
                    crops_path = root / "crops.json"
                    labels_path = root / "labels.json"
                    checkpoints = root / f"checkpoints-{index}"
                    crops_path.write_text(json.dumps({"entries": crops}), encoding="utf-8")
                    labels_path.write_text(json.dumps({"entries": labels}), encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, str(PKG_ROOT / "colab_calibrate_set19.py"),
                         "--crops-manifest", str(crops_path), "--labels-manifest", str(labels_path),
                         "--checkpoint-dir", str(checkpoints), "--no-disconnect"],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertIn(message, result.stdout + result.stderr)
                    if status:
                        self.assertFalse(checkpoints.exists())
                    else:
                        checkpoint = json.loads(
                            (checkpoints / "ckpt-batch-1.json").read_text(encoding="utf-8")
                        )
                        self.assertEqual(checkpoint["metrics"]["labeled_entries"], 1)

    def test_standalone_labels_require_explicit_approval(self) -> None:
        crop = {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64}
        label = {**crop, "split": "labels"}
        inherited_split = {key: value for key, value in label.items() if key != "split"}
        approved = "PROMOTE_CANONICAL"
        cases = (
            ("row split", {}, [label], "require explicit"),
            ("manifest split", {"split": "labels"}, [crop], "require explicit"),
            ("inherited split without approval", {"split": "labels"}, [inherited_split], "require explicit"),
            ("explicit nulls", {}, [{**label, "status": None, "verdict": None}], "require explicit"),
            ("row status", {}, [{**label, "status": approved}], None),
            ("row verdict", {"split": "labels"}, [{**crop, "verdict": approved}], None),
            ("inherited status", {"split": "labels", "status": approved}, [crop], None),
            ("inherited verdict", {"verdict": approved}, [label], None),
            ("inherited rejection", {"status": approved, "verdict": "HOLD_FOR_REVIEW"},
             [label], "Label verdict must be"),
            ("conflicting row", {"split": "labels", "status": approved},
             [{**label, "verdict": "HOLD_FOR_REVIEW"}], "Label verdict must be"),
            ("conflicting manifest", {"split": "labels", "verdict": "HOLD_FOR_REVIEW"},
             [{**label, "status": approved}], "Label verdict must be"),
            ("unapproved duplicate", {}, [{**label, "status": approved}, label], "require explicit"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            manifest = pathlib.Path(tmp) / "standalone.json"
            for name, metadata, entries, error in cases:
                with self.subTest(name=name):
                    manifest.write_text(json.dumps({**metadata, "entries": entries}), encoding="utf-8")
                    if error:
                        with self.assertRaisesRegex(PolicyViolationError, error):
                            load_entries(manifest)
                    else:
                        self.assertEqual(load_entries(manifest), entries)
            manifest.write_text(json.dumps({
                "split": "labels", "verdict": approved, "entries": [inherited_split],
            }), encoding="utf-8")
            self.assertEqual(load_entries(manifest), [label])

    def test_duplicate_crops_compare_and_merge_present_observation_fields(self) -> None:
        crop = {"split": "ocr-crops", "evidence_kind": "real", "sha256": "a" * 64}
        label = {"split": "labels", "evidence_kind": "real", "sha256": crop["sha256"],
                 "verdict": "PROMOTE_CANONICAL"}
        with tempfile.TemporaryDirectory() as tmp:
            crops = pathlib.Path(tmp) / "crops.json"
            labels = pathlib.Path(tmp) / "labels.json"
            labels.write_text(json.dumps([label]), encoding="utf-8")
            for field, left, right in (("confidence", 85, 90), ("correct", True, False)):
                with self.subTest(field=field):
                    crops.write_text(json.dumps([
                        crop, {**crop, field: left},
                        {**crop, "sha256": crop["sha256"].upper(), field: right},
                    ]), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, f"Conflicting {field}"):
                        load_joined_entries(crops, labels)

            crops.write_text(json.dumps([
                crop, {**crop, "correct": False}, {**crop, "confidence": 85, "correct": False},
            ]), encoding="utf-8")
            self.assertEqual(load_joined_entries(crops, labels), [
                {**crop, "split": "calibration", "confidence": 85, "correct": False},
            ])

    def test_joined_and_standalone_reject_rejected_status_and_pre_truncation_conflicts(self) -> None:
        crop = {"split": "ocr-crops", "evidence_kind": "real", "sha256": "a" * 64}
        label = {"split": "labels", "evidence_kind": "real", "sha256": "b" * 64,
                 "crop_sha256": crop["sha256"], "verdict": "PROMOTE_CANONICAL",
                 "confidence": 80.1, "correct": True}
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            standalone = root / "standalone.json"
            standalone.write_text(json.dumps([{
                "split": "calibration", "evidence_kind": "real", "sha256": "a" * 64,
                "status": "HOLD_FOR_REVIEW",
            }]), encoding="utf-8")
            with self.assertRaisesRegex(PolicyViolationError, "PROMOTE_CANONICAL"):
                load_entries(standalone)

            crops = root / "crops.json"
            labels = root / "labels.json"
            crops.write_text(json.dumps([{**crop, "status": "HOLD_FOR_REVIEW"}]), encoding="utf-8")
            labels.write_text(json.dumps([label]), encoding="utf-8")
            with self.assertRaisesRegex(PolicyViolationError, "PROMOTE_CANONICAL"):
                load_joined_entries(crops, labels)

            crops.write_text(json.dumps([{**crop, "confidence": 90.0, "correct": True}]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Conflicting confidence between crop and label"):
                load_joined_entries(crops, labels)

            crops.write_text(json.dumps([crop]), encoding="utf-8")
            labels.write_text(json.dumps([label, {**label, "confidence": 80.9}]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Conflicting label observations"):
                load_joined_entries(crops, labels)

    def test_calibration_notebook_format_and_runtime_cleanup(self) -> None:
        notebook = json.loads((PKG_ROOT / "colab_calibrate_set19.ipynb").read_text(encoding="utf-8"))
        self.assertGreaterEqual(notebook["nbformat"], 4)
        all_source = "\n".join("".join(cell["source"]) for cell in notebook["cells"])
        code = "\n".join(
            "".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code"
        )
        self.assertIn("GpuBudgetGuard", all_source)
        tree = ast.parse(code)
        self.assertTrue(any(
            isinstance(node, ast.Try)
            and any(
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Call)
                and ast.unparse(stmt.value.func) in {"auto_disconnect_colab", "runtime.unassign"}
                for stmt in node.finalbody
            )
            for node in ast.walk(tree)
        ))


class ExportCalibrationLabelsTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.canonical = self.root / "canonical.json"
        self.measurements = {
            "A" * 64: {"confidence": 85.5, "correct": True},
            "b" * 64: {"confidence": 45, "correct": False},
        }
        self.telemetry = {
            "timeline": [
                {"pts_ns": index, "gold": 8, "crop_sha256": digest.lower(), **observation}
                for index, (digest, observation) in enumerate(self.measurements.items())
            ],
            "events": [],
        }
        self.canonical.write_bytes(
            json.dumps(self.telemetry, indent=2).replace("\n", "\r\n").encode("utf-8")
        )
        self.receipt = self.root / "promotion_receipt.json"
        self.crops_manifest = self.root / "ocr-crops.manifest.json"
        self.observations = self.root / "observations.json"
        self.output = self.root / "labels.manifest.json"
        self.approval = {
            "verdict": "PROMOTE_CANONICAL",
            "canonical_sha256": hashlib.sha256(self.canonical.read_bytes()).hexdigest(),
            "vod_id": "twitch/123",
        }
        self.crops = {
            "split": "ocr-crops", "evidence_kind": "real",
            "entries": [
                {"split": "ocr-crops", "evidence_kind": "real", "sha256": char * 64,
                 "video_id": "123", "canonical_url": "https://www.twitch.tv/videos/123"}
                for char in ("a", "b", "c")
            ],
        }
        for path, data in (
            (self.receipt, self.approval), (self.crops_manifest, self.crops),
            (self.observations, self.measurements),
        ):
            path.write_text(json.dumps(data), encoding="utf-8")

    def test_export_cli_feeds_joined_calibration_cli(self) -> None:
        exported = subprocess.run(
            [sys.executable, str(PKG_ROOT / "export_calibration_labels.py"),
             "--canonical", str(self.canonical), "--receipt", str(self.receipt),
             "--crops-manifest", str(self.crops_manifest), "--observations", str(self.observations),
             "--out", str(self.output)],
            capture_output=True, text=True,
        )
        self.assertEqual(exported.returncode, 0, exported.stderr)
        manifest = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(manifest["entries"], [
            {
                "crop_sha256": digest.lower(), "sha256": digest.lower(),
                "split": "labels", "evidence_kind": "real",
                "status": "PROMOTE_CANONICAL", "verdict": "PROMOTE_CANONICAL", **observation,
            }
            for digest, observation in self.measurements.items()
        ])
        checkpoints = self.root / "checkpoints"
        calibrated = subprocess.run(
            [sys.executable, str(PKG_ROOT / "colab_calibrate_set19.py"),
             "--crops-manifest", str(self.crops_manifest), "--labels-manifest", str(self.output),
             "--checkpoint-dir", str(checkpoints), "--no-disconnect"],
            capture_output=True, text=True,
        )
        self.assertEqual(calibrated.returncode, 0, calibrated.stderr)
        checkpoint = json.loads((checkpoints / "ckpt-batch-1.json").read_text(encoding="utf-8"))
        self.assertEqual(checkpoint["metrics"], {
            "processed_entries": 2, "total_entries": 2, "labeled_entries": 2,
            "confidence_threshold": 85,
        })

    def test_export_accepts_event_observations_with_receipt_source_url(self) -> None:
        events = [{**row, "kind": "gold_change"} for row in self.telemetry["timeline"]]
        canonical_bytes = json.dumps({"timeline": [], "events": events}).encode("utf-8")
        self.canonical.write_bytes(canonical_bytes)
        receipt = {
            "verdict": "PROMOTE_CANONICAL",
            "canonical_sha256": hashlib.sha256(canonical_bytes).hexdigest(),
            "source": "https://www.twitch.tv/videos/123",
        }
        self.receipt.write_text(json.dumps(receipt), encoding="utf-8")
        export_calibration_labels(
            self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
        )
        labels = json.loads(self.output.read_text(encoding="utf-8"))["entries"]
        self.assertEqual([label["crop_sha256"] for label in labels], ["a" * 64, "b" * 64])

    def test_export_strips_vod_id_whitespace(self) -> None:
        for url_fields in ({}, {"canonical_url": "https://www.twitch.tv/videos/123"}):
            with self.subTest(url_fields=url_fields):
                receipt = {**self.approval, "vod_id": " \ttwitch/123\r\n", **url_fields}
                self.receipt.write_text(json.dumps(receipt), encoding="utf-8")
                export_calibration_labels(
                    self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
                )
                labels = json.loads(self.output.read_text(encoding="utf-8"))["entries"]
                self.assertEqual([label["crop_sha256"] for label in labels], ["a" * 64, "b" * 64])

        receipt = {**self.approval, "vod_id": " \t\r\n"}
        self.receipt.write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaisesRegex(PolicyViolationError, "vod_id"):
            export_calibration_labels(
                self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
            )

    def test_export_rejects_unrecognized_provenance_urls(self) -> None:
        unknown_url = "https://example.invalid/videos/123"
        invalid_youtube_url = "https://www.youtube.com/watch?v=short"
        rows = self.crops["entries"]
        for path, field, data in (
            (self.receipt, "canonical_url", {**self.approval, "canonical_url": unknown_url}),
            (self.receipt, "source", {**self.approval, "source": unknown_url}),
            (self.receipt, "canonical_url", {
                **self.approval, "vod_id": "youtube/short", "canonical_url": invalid_youtube_url,
            }),
            (self.crops_manifest, "canonical_url", {
                **self.crops, "entries": [{**rows[0], "canonical_url": unknown_url}, *rows[1:]],
            }),
            (self.crops_manifest, "source", {
                **self.crops, "entries": [*rows[:-1], {**rows[-1], "source": unknown_url}],
            }),
            (self.crops_manifest, "source", {
                **self.crops, "entries": [*rows[:-1], {**rows[-1], "source": invalid_youtube_url}],
            }),
        ):
            with self.subTest(path=path.name, field=field, data=data):
                original = path.read_bytes()
                path.write_text(json.dumps(data), encoding="utf-8")
                try:
                    with self.assertRaisesRegex(PolicyViolationError, f"{field}.*supported VOD URL"):
                        export_calibration_labels(
                            self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
                        )
                    self.assertFalse(self.output.exists())
                finally:
                    path.write_bytes(original)

    def test_export_rejects_empty_crop_entries(self) -> None:
        crops = {**self.crops, "entries": []}
        self.crops_manifest.write_text(json.dumps(crops), encoding="utf-8")
        with self.assertRaises(ValueError):
            export_calibration_labels(
                self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
            )
        self.assertFalse(self.output.exists())

    def test_export_rejects_invalid_receipts_and_crop_provenance(self) -> None:
        for receipt, error in (
            ({**self.approval, "verdict": "HOLD_FOR_REVIEW"}, "PROMOTE_CANONICAL"),
            ({"canonical_sha256": self.approval["canonical_sha256"]}, "PROMOTE_CANONICAL"),
            ({"verdict": "PROMOTE_CANONICAL"}, "canonical_sha256"),
            ({**self.approval, "canonical_sha256": "0" * 64}, "canonical_sha256.*match"),
        ):
            with self.subTest(receipt=receipt):
                self.receipt.write_text(json.dumps(receipt), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, error):
                    export_calibration_labels(
                        self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
                    )
                self.assertFalse(self.output.exists())

        self.receipt.write_text(json.dumps(self.approval), encoding="utf-8")
        for field, value in (("split", "holdout-sealed"), ("evidence_kind", "synthetic")):
            for location in ("manifest", "row"):
                with self.subTest(field=field, location=location):
                    if location == "manifest":
                        crops = {**self.crops, field: value}
                    else:
                        # Reject forbidden crops even when they have no observation.
                        rows = self.crops["entries"]
                        crops = {**self.crops, "entries": [*rows[:-1], {**rows[-1], field: value}]}
                    self.crops_manifest.write_text(json.dumps(crops), encoding="utf-8")
                    with self.assertRaisesRegex(PolicyViolationError, value):
                        export_calibration_labels(
                            self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
                        )
                    self.assertFalse(self.output.exists())

    def test_export_rejects_invalid_observations(self) -> None:
        observation = {"confidence": 85, "correct": True}
        cases = (
            ([], "mapping"),
            ({"not-a-hash": observation}, "crop_sha256"),
            ({"d" * 64: observation}, "matching crop"),
            ({"a" * 64: "invalid"}, "object"),
            ({"a" * 64: {}}, "confidence"),
            ({"a" * 64: {"confidence": 101, "correct": True}}, "confidence"),
            ({"a" * 64: {"confidence": True, "correct": True}}, "confidence"),
            ({"a" * 64: {"confidence": 85}}, "correct"),
            ({"a" * 64: {"confidence": 85, "correct": 1}}, "correct"),
            ({"a" * 64: observation, "A" * 64: observation}, "Duplicate observation"),
        )
        for measurements, error in cases:
            with self.subTest(measurements=measurements):
                self.observations.write_text(json.dumps(measurements), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, error):
                    export_calibration_labels(
                        self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
                    )
                self.assertFalse(self.output.exists())

    def test_export_rejects_invalid_canonical_telemetry_even_with_matching_receipt(self) -> None:
        for canonical in ([], {}, {"timeline": [], "events": []},
                          {**self.telemetry, "timeline": [{}]},
                          {**self.telemetry, "timeline": [{"pts_ns": 0, "hud": {}}]},
                          {**self.telemetry, "timeline": [{"pts_ns": 0, "gold": None}]},
                          {**self.telemetry, "timeline": [{"pts_ns": 0, "hud": {"gold": None}}]}):
            with self.subTest(canonical=canonical):
                canonical_bytes = json.dumps(canonical).encode("utf-8")
                self.canonical.write_bytes(canonical_bytes)
                receipt = {**self.approval, "canonical_sha256": hashlib.sha256(canonical_bytes).hexdigest()}
                self.receipt.write_text(json.dumps(receipt), encoding="utf-8")
                with self.assertRaisesRegex(PolicyViolationError, "Canonical"):
                    export_calibration_labels(
                        self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
                    )
                self.assertFalse(self.output.exists())

    def test_export_rejects_cross_vod_crops_even_with_approved_observations(self) -> None:
        rows = self.crops["entries"]
        for field, value in (("video_id", "456"),
                             ("canonical_url", "https://www.twitch.tv/videos/456"),
                             ("source", "https://www.youtube.com/watch?v=other123456")):
            with self.subTest(field=field):
                # A duplicate digest must not hide conflicting provenance.
                crops = {**self.crops, "entries": [*rows, {**rows[0], field: value}]}
                self.crops_manifest.write_text(json.dumps(crops), encoding="utf-8")
                with self.assertRaisesRegex(PolicyViolationError, f"{field}.*promoted VOD"):
                    export_calibration_labels(
                        self.canonical, self.receipt, self.crops_manifest, self.observations, self.output,
                    )
                self.assertFalse(self.output.exists())

    def test_export_rejects_unapproved_observations_and_preserves_existing_output(self) -> None:
        inputs = (self.canonical, self.receipt, self.crops_manifest, self.observations, self.output)
        export_calibration_labels(*inputs)
        published = self.output.read_bytes()
        digest, approved = next(iter(self.measurements.items()))
        for measurements, error in (
            ({digest: {**approved, "confidence": 85.9}}, "does not match canonical"),
            ({digest: {**approved, "correct": False}}, "does not match canonical"),
            ({"c" * 64: approved}, "No canonical observation"),
            ({}, "at least one"),
        ):
            with self.subTest(measurements=measurements):
                self.observations.write_text(json.dumps(measurements), encoding="utf-8")
                with self.assertRaisesRegex(PolicyViolationError, error):
                    export_calibration_labels(*inputs)
                self.assertEqual(self.output.read_bytes(), published)

    def test_export_preserves_existing_manifest_if_canonical_bytes_change(self) -> None:
        inputs = (self.canonical, self.receipt, self.crops_manifest, self.observations, self.output)
        export_calibration_labels(*inputs)
        published = self.output.read_bytes()
        self.canonical.write_bytes(self.canonical.read_bytes().replace(b"\r\n", b"\n"))
        with self.assertRaisesRegex(PolicyViolationError, "canonical_sha256.*match"):
            export_calibration_labels(*inputs)
        self.assertEqual(self.output.read_bytes(), published)

    def test_run_calibration_final_checkpoint_flush_and_resume(self) -> None:
        observations = [(40, False), (85, True), None, (70, True), (30, False)]
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            empty_dir = root / "empty"
            empty_guard = GpuBudgetGuard(max_gpu_minutes=5.0, checkpoint_every_batches=4)
            self.assertEqual(run_calibration([], empty_guard, 2, empty_dir), 0)
            empty_ckpt = json.loads((empty_dir / "ckpt-batch-0.json").read_text(encoding="utf-8"))
            self.assertEqual(empty_ckpt["metrics"]["processed_entries"], 0)
            self.assertEqual(empty_ckpt["metrics"]["total_entries"], 0)

            ticks = iter([0.0, 0.0, 0.0, 0.0, 360.0, 360.0])
            guard_stop = GpuBudgetGuard(
                max_gpu_minutes=5.0,
                checkpoint_every_batches=10,
                clock=lambda: next(ticks, 360.0),
            )
            resume_dir = root / "resume"
            processed = run_calibration(observations, guard_stop, 2, resume_dir)
            self.assertEqual(processed, 2)
            ckpt1 = json.loads((resume_dir / "ckpt-batch-1.json").read_text(encoding="utf-8"))
            self.assertTrue(ckpt1["stopped_on_budget"])
            self.assertEqual(ckpt1["metrics"]["processed_entries"], 2)

            guard_finish = GpuBudgetGuard(max_gpu_minutes=5.0, checkpoint_every_batches=10)
            resumed_total = run_calibration(observations, guard_finish, 2, resume_dir, resume=True)
            self.assertEqual(resumed_total, 5)
            ckpt_final = json.loads((resume_dir / "ckpt-batch-3.json").read_text(encoding="utf-8"))
            self.assertEqual(ckpt_final["metrics"]["processed_entries"], 5)
            self.assertEqual(ckpt_final["metrics"]["labeled_entries"], 4)

            baseline_dir = root / "baseline"
            baseline_guard = GpuBudgetGuard(max_gpu_minutes=5.0, checkpoint_every_batches=10)
            self.assertEqual(run_calibration(observations, baseline_guard, 2, baseline_dir), 5)
            baseline_ckpt = json.loads((baseline_dir / "ckpt-batch-3.json").read_text(encoding="utf-8"))
            self.assertEqual(
                ckpt_final["metrics"],
                baseline_ckpt["metrics"],
            )


if __name__ == "__main__":
    unittest.main()
