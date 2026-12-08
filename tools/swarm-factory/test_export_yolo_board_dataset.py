import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from export_yolo_board_dataset import export_yolo_dataset, main


class ExportYoloBoardDatasetTests(unittest.TestCase):
    def test_bbox_math_classes_and_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result = export_yolo_dataset(
                [{"frames": [{
                    "global_idx": 1,
                    "board_units": [
                        {"owner": "self", "champion": "Astra", "bbox_norm": [0.1, 0.2, 0.5, 0.8]},
                        {"owner": "opponent", "champion": None, "bbox_norm": [0.0, 0.0, 1.0, 1.0]},
                        {"owner": None, "bbox_norm": [0.2, 0.2, 0.4, 0.4]},
                    ],
                    "bench_units": [{"champion": "Briar", "bbox_norm": [0.5, 0.4, 0.7, 0.8]}],
                }]}],
                root / "out",
            )
            lines = (root / "out" / "labels" / "frame_000000.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, [
                "0 0.300000 0.500000 0.400000 0.600000",
                "1 0.500000 0.500000 1.000000 1.000000",
                "1 0.300000 0.300000 0.200000 0.200000",
                "2 0.600000 0.600000 0.200000 0.400000",
            ])
            self.assertEqual(result["class_counts"], {"0": 1, "1": 2, "2": 1})
            self.assertEqual(result["named_unit_boxes"], 2)
            self.assertEqual(result["unnamed_unit_boxes"], 2)
            self.assertEqual(result["total_boxes"], 4)
            self.assertIn("train: images", (root / "out" / "dataset.yaml").read_text(encoding="utf-8"))
            manifest = json.loads((root / "out" / "export_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema"], "tft.yolo.board_dataset.v1")
            self.assertEqual(manifest["unknown_policy"], "unknown != 0")

    def test_missing_invalid_boxes_skip_and_unknown_is_not_class_zero(self):
        with tempfile.TemporaryDirectory() as temp:
            result = export_yolo_dataset([{"frames": [{
                "board_units": [
                    {"owner": "self"},
                    {"owner": "self", "bbox_norm": [0, 0, 0, 1]},
                    {"owner": None, "bbox_norm": [0.1, 0.1, 0.8, 0.8]},
                    {"owner": "self", "bbox_norm": [True, 0.1, 0.8, 0.8]},
                ],
                "bench_units": [{"bbox_norm": [0, 0, float("nan"), 1]}],
            }]}], Path(temp) / "out")
            self.assertEqual(result["skipped_missing_bbox"], 4)
            self.assertEqual(result["class_counts"], {"0": 0, "1": 1, "2": 0})
            self.assertEqual(result["unknown_policy"], "unknown != 0")

    def test_manifest_maps_frame_key_to_image_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "chunks.json"
            manifest.write_text(json.dumps({"chunks": [{"frames": [{"t_sec": 7.0, "path": "images/shot.png"}]}]}), encoding="utf-8")
            result = export_yolo_dataset([{
                "active_learning": {"v2": {"batch": {"segments": [{
                    "manifest_path": str(manifest),
                    "frames": [{"t_sec": 7, "board_units": [{"owner": "self", "bbox_norm": [0, 0, 0.5, 0.5]}]}],
                }]}}},
            }], root / "out")
            self.assertEqual(result["records"][0]["image_path"], "images/shot.png")

    def test_cli_and_evidence_kind_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "in.json"
            source.write_text(json.dumps({"frames": []}), encoding="utf-8")
            self.assertEqual(main(["--inputs", str(source), "--output-dir", str(root / "out"), "--evidence-kind", "unknown"]), 0)
            with self.assertRaises(ValueError):
                export_yolo_dataset([], root / "other", evidence_kind="imaginary")

    def test_holdout_sealed_inputs_outputs_and_frame_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sealed_dir = root / "holdout-sealed"
            sealed_dir.mkdir()
            source = sealed_dir / "input.json"
            source.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                export_yolo_dataset([source], root / "safe")
            with self.assertRaises(ValueError):
                export_yolo_dataset([], root / "holdout_sealed" / "out")
            with self.assertRaises(ValueError):
                export_yolo_dataset([{"frames": [{"path": "C:/holdout-sealed/frame.png"}]}], root / "safe2")
            with self.assertRaises(ValueError):
                export_yolo_dataset([{"manifest": "holdout-sealed"}], root / "safe3")


if __name__ == "__main__":
    unittest.main()
