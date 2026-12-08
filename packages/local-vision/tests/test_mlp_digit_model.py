import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))
SCRIPTS_DIR = PKG_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from tft_local_vision.digit_reader import DEFAULT_MODEL_PATH, DigitTemplateModel, PATCH_DIM  # noqa: E402
from tft_local_vision.mlp_digit_model import MLP_SCHEMA, MlpDigitClassifier  # noqa: E402
from tft_local_vision.onnx_digit_model import load_digit_classifier, load_digit_model_from_path  # noqa: E402
import train_digit_mlp  # noqa: E402


def _make_stub_mlp(*, temperature: float = 1.0, with_ood_class: bool = False) -> MlpDigitClassifier:
    # 384 -> 4 (ReLU) -> 10 or 11 (linear) where unit feature 0 drives digit 5, 1 drives digit 2, 2 drives non-digit
    h_w = [[0.0] * PATCH_DIM for _ in range(4)]
    h_w[0][0] = 5.0
    h_w[1][1] = 5.0
    h_w[2][2] = 6.0
    h_b = [0.0, 0.0, 0.0, 0.0]

    out_classes = 11 if with_ood_class else 10
    o_w = [[0.0] * 4 for _ in range(out_classes)]
    o_w[5][0] = 2.5
    o_w[2][1] = 2.5
    if with_ood_class:
        o_w[10][2] = 3.0
    o_b = [0.0] * out_classes
    return MlpDigitClassifier(
        [
            {"activation": "relu", "weights": h_w, "bias": h_b},
            {"activation": "linear", "weights": o_w, "bias": o_b},
        ],
        temperature=temperature,
    )


class TestMlpDigitModel(unittest.TestCase):
    def test_numpy_and_stdlib_parity_roundtrip_and_abstention(self) -> None:
        clf = _make_stub_mlp()
        vec = [0.0] * PATCH_DIM
        vec[0] = 1.0

        d_np, c_np = clf.classify_patch(vec, min_score=0.60, min_margin=0.20)
        self.assertEqual(d_np, 5)
        self.assertIsNotNone(c_np)
        self.assertGreater(c_np, 90.0)

        with mock.patch("tft_local_vision.mlp_digit_model.np", None):
            d_py, c_py = clf.classify_patch(vec, min_score=0.60, min_margin=0.20)
        self.assertEqual(d_py, d_np)
        self.assertEqual(c_py, c_np)

        # Round-trip JSON load & loader dispatch
        with tempfile.TemporaryDirectory() as tmp:
            mlp_path = Path(tmp) / "digits_mlp.json"
            mlp_path.write_text(json.dumps(clf.to_dict()), encoding="utf-8")
            loaded = load_digit_model_from_path(mlp_path)
            self.assertIsInstance(loaded, MlpDigitClassifier)
            self.assertEqual(loaded.classify_patch(vec, min_score=0.60, min_margin=0.20), (d_np, c_np))

            via_loader = load_digit_classifier(onnx_path=Path("missing.onnx"), mlp_path=mlp_path)
            self.assertIsInstance(via_loader, MlpDigitClassifier)

        # Fallback still resolves template JSON cleanly
        self.assertIsInstance(load_digit_model_from_path(DEFAULT_MODEL_PATH), DigitTemplateModel)

        # Strict abstention: blank vector, non-finite inputs, and tied logits
        self.assertEqual(clf.classify_patch([0.0] * PATCH_DIM), (None, None))
        bad = list(vec)
        bad[10] = float("nan")
        self.assertEqual(clf.classify_patch(bad, min_score=0.0, min_margin=0.0), (None, None))

        tie_vec = [0.0] * PATCH_DIM
        tie_vec[0] = 1.0
        tie_vec[1] = 0.99
        self.assertEqual(clf.classify_patch(tie_vec, min_score=0.30, min_margin=0.10), (None, None))

        # 11th non-digit OOD class (index 10) rejects cleanly when activated
        ood_clf = _make_stub_mlp(with_ood_class=True)
        ood_vec = [0.0] * PATCH_DIM
        ood_vec[2] = 1.0
        self.assertEqual(ood_clf.classify_patch(ood_vec, min_score=0.50, min_margin=0.05), (None, None))
        self.assertEqual(ood_clf.classify_patch(vec, min_score=0.60, min_margin=0.20)[0], 5)

    def test_train_digit_mlp_rejects_holdout_paths_and_splits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            sealed_path = tmp_dir / "holdout-sealed.json"
            sealed_path.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                train_digit_mlp.main(["--truth", str(sealed_path), "--out", str(tmp_dir / "out.json")])

            meta_holdout = tmp_dir / "calib_bad.json"
            meta_holdout.write_text(
                json.dumps({"f1": {"hud_visible": True, "split": "holdout", "image_path": "x.png", "gold": 10}}),
                encoding="utf-8",
            )
            with mock.patch.dict(sys.modules, {"sklearn": None, "sklearn.neural_network": None}):
                with self.assertRaises(ValueError):
                    train_digit_mlp.main(["--truth", str(meta_holdout), "--out", str(tmp_dir / "out.json")])

            top_split = tmp_dir / "top_split_bad.json"
            top_split.write_text(
                json.dumps({"split": "holdout-sealed", "f1": {"hud_visible": True, "image_path": "x.png", "gold": 10}}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                train_digit_mlp.main(["--truth", str(top_split), "--out", str(tmp_dir / "out.json")])

            img_holdout = tmp_dir / "img_holdout_bad.json"
            img_holdout.write_text(
                json.dumps({"f1": {"hud_visible": True, "image_path": "data/holdout-sealed/frame.png", "gold": 10}}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                train_digit_mlp.main(["--truth", str(img_holdout), "--out", str(tmp_dir / "out.json")])

    def test_schema_validation_rejects_bad_dims(self) -> None:
        with self.assertRaises(ValueError):
            MlpDigitClassifier.from_payload({"schema": MLP_SCHEMA, "layers": []})
        with self.assertRaises(ValueError):
            MlpDigitClassifier.from_payload({"schema": MLP_SCHEMA, "layers": ["not-a-dict"]})
        with self.assertRaises(ValueError):
            MlpDigitClassifier.from_payload({"schema": MLP_SCHEMA, "temperature": None, "layers": []})
        with self.assertRaises(ValueError):
            MlpDigitClassifier([{"weights": [[0.0] * PATCH_DIM] * 9, "bias": [0.0] * 9, "activation": "linear"}])
        with self.assertRaises(ValueError):
            MlpDigitClassifier(
                [{"weights": [[float("nan")] + [0.0] * (PATCH_DIM - 1)] * 10, "bias": [0.0] * 10, "activation": "linear"}]
            )
        with tempfile.TemporaryDirectory() as tmp:
            bad_json = Path(tmp) / "bad_list.json"
            bad_json.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_digit_model_from_path(bad_json)


if __name__ == "__main__":
    unittest.main()
