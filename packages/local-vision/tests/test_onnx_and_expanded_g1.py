"""Unit tests for OnnxDigitClassifier and expanded Gate G1 optional field evaluation."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from PIL import Image, ImageDraw

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))
SCRIPTS_DIR = PKG_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import eval_local_vision_holdout as evaluator  # noqa: E402
from tft_local_vision import (  # noqa: E402
    DigitTemplateModel,
    OnnxDigitClassifier,
    load_digit_classifier,
)
from tft_local_vision.digit_reader import DEFAULT_MODEL_PATH, PATCH_DIM  # noqa: E402


class _FakeInput:
    def __init__(self, name: str = "image", shape: list | None = None) -> None:
        self.name = name
        self.shape = shape if shape is not None else [None, 1, 28, 28]


class _StubOnnxSession:
    def __init__(self, logits: list[float], shape: list | None = None) -> None:
        self._logits = list(logits)
        self._shape = shape if shape is not None else [None, 1, 28, 28]
        self.seen_shapes: list[tuple[int, int, int, int]] = []

    def get_inputs(self) -> list[_FakeInput]:
        return [_FakeInput("image", self._shape)]

    def run(self, _output_names, feed: dict) -> list[list[list[float]]]:
        tensor = feed["image"]
        if hasattr(tensor, "shape"):
            self.seen_shapes.append(tuple(int(x) for x in tensor.shape))
        else:
            self.seen_shapes.append((len(tensor), len(tensor[0]), len(tensor[0][0]), len(tensor[0][0][0])))
        return [[self._logits]]


class OnnxAndExpandedG1Tests(unittest.TestCase):
    def test_onnx_classifier_abstains_on_low_conf_margin_and_falls_back(self) -> None:
        # Confident logit on digit 7
        confident_logits = [0.0] * 10
        confident_logits[7] = 6.0
        session = _StubOnnxSession(confident_logits)
        clf = OnnxDigitClassifier(session=session, image_size=(24, 24))

        patch = [0.0 if i % 2 else 1.0 for i in range(PATCH_DIM)]
        digit, conf = clf.classify_patch(patch, min_score=0.70, min_margin=0.20)
        self.assertEqual(digit, 7)
        self.assertIsNotNone(conf)
        self.assertGreater(conf, 90.0)
        self.assertEqual(session.seen_shapes[-1], (1, 1, 24, 24))

        # Default image_size=None derives (28, 28) from Tiny-CNN exported shape
        derived_session = _StubOnnxSession(confident_logits, shape=[None, 1, 28, 28])
        derived_clf = OnnxDigitClassifier(session=derived_session)
        d_res, _ = derived_clf.classify_patch(patch, min_score=0.70, min_margin=0.20)
        self.assertEqual(d_res, 7)
        self.assertEqual(derived_session.seen_shapes[-1], (1, 1, 28, 28))

        # Blank patch abstains (unknown != 0)
        self.assertEqual(clf.classify_patch([0.0] * PATCH_DIM), (None, None))

        # Non-finite logits abstain cleanly instead of returning (0, nan)
        for bad_val in (float("inf"), float("-inf"), float("nan")):
            bad_logits = [bad_val] + [0.0] * 9
            bad_clf = OnnxDigitClassifier(session=_StubOnnxSession(bad_logits))
            self.assertEqual(bad_clf.classify_patch(patch, min_score=0.0, min_margin=0.0), (None, None))

        # Near-tie logits fail min_margin -> abstain
        tie_logits = [0.0] * 10
        tie_logits[3] = 4.0
        tie_logits[8] = 3.95
        tie_clf = OnnxDigitClassifier(session=_StubOnnxSession(tie_logits))
        img = Image.new("L", (16, 24), 0)
        ImageDraw.Draw(img).rectangle((4, 4, 12, 20), fill=240)
        self.assertEqual(tie_clf.classify_image(img, min_score=0.40, min_margin=0.05), (None, None))

        # Missing ONNX model gracefully falls back to shipped DigitTemplateModel
        fallback = load_digit_classifier(onnx_path=Path("does-not-exist.onnx"), template_path=DEFAULT_MODEL_PATH)
        self.assertIsInstance(fallback, DigitTemplateModel)

    def test_expanded_evaluate_holdout_scores_hp_stage_shop_and_detects_coercion(self) -> None:
        class _StubPipeline:
            def __init__(self, *, coerce_negative: bool = False, null_gold_level: bool = False) -> None:
                self._coerce_negative = coerce_negative
                self._null_gold_level = null_gold_level

            def reset(self) -> None:
                pass

            def process_frame(self, im: Image.Image) -> dict:
                px = im.getpixel((0, 0))[0]
                if px == 0:
                    if self._coerce_negative:
                        return {"hudDetected": False, "gold": None, "level": None, "hp": 0, "stage": None, "shopPrices": [], "latency_ms": 1.0}
                    return {"hudDetected": False, "gold": None, "level": None, "hp": None, "stage": None, "shopPrices": [None, None], "latency_ms": 1.0}
                if self._null_gold_level:
                    return {"hudDetected": True, "gold": None, "level": None, "hp": None, "stage": None, "shopPrices": [3, None], "latency_ms": 1.5}
                return {"hudDetected": True, "gold": 36, "level": 5, "hp": 84, "stage": "3-2", "shopPrices": [3, None], "latency_ms": 1.5}

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pos_path = tmp_dir / "pos.png"
            neg_path = tmp_dir / "neg.png"
            Image.new("RGB", (32, 32), (200, 200, 200)).save(pos_path)
            Image.new("RGB", (32, 32), (0, 0, 0)).save(neg_path)
            truth_path = tmp_dir / "truth.json"
            truth_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "f_pos",
                            "image_path": str(pos_path),
                            "hud_visible": True,
                            "gold": 36,
                            "level": 5,
                            "hp": 84,
                            "stage": "3-2",
                            "shop_prices": [3, None],
                        },
                        {
                            "id": "f_neg",
                            "image_path": str(neg_path),
                            "hud_visible": False,
                            "gold": None,
                            "level": None,
                            "hp": None,
                            "stage": None,
                            "shop_prices": [None, None],
                        },
                    ]
                ),
                encoding="utf-8",
            )

            pass_receipt = evaluator.evaluate_holdout(
                truth_path,
                split="synthetic-expanded",
                evidence_kind="synthetic",
                min_samples=2,
                min_accuracy=1.0,
                max_p95_ms=50.0,
                pipeline=_StubPipeline(coerce_negative=False),
            )
            self.assertEqual(pass_receipt["decision"], "PASS")
            self.assertEqual(pass_receipt["unknown_coercion"], 0)
            self.assertEqual(pass_receipt["hp_accuracy"], 1.0)
            self.assertEqual(pass_receipt["stage_accuracy"], 1.0)
            self.assertEqual(pass_receipt["shop_price_accuracy"], 1.0)
            self.assertEqual(pass_receipt["shop_price_slot_count"], 2)

            fail_receipt = evaluator.evaluate_holdout(
                truth_path,
                split="synthetic-expanded",
                evidence_kind="synthetic",
                min_samples=2,
                min_accuracy=0.5,
                max_p95_ms=50.0,
                pipeline=_StubPipeline(coerce_negative=True),
            )
            self.assertEqual(fail_receipt["decision"], "FAIL")
            self.assertGreaterEqual(fail_receipt["unknown_coercion"], 1)

            # Null hp/stage annotations must NOT exempt detected HUD from coercion when gold/level are null
            null_extra_truth = tmp_dir / "null_extra_truth.json"
            null_extra_truth.write_text(
                json.dumps(
                    [
                        {
                            "id": "f_null_extra",
                            "image_path": str(pos_path),
                            "hud_visible": True,
                            "gold": None,
                            "level": None,
                            "hp": None,
                            "stage": None,
                        }
                    ]
                ),
                encoding="utf-8",
            )
            null_extra_fail = evaluator.evaluate_holdout(
                null_extra_truth,
                split="synthetic-expanded",
                evidence_kind="synthetic",
                min_samples=1,
                min_accuracy=1.0,
                max_p95_ms=50.0,
                pipeline=_StubPipeline(coerce_negative=False),
            )
            self.assertEqual(null_extra_fail["decision"], "FAIL")
            self.assertGreaterEqual(null_extra_fail["unknown_coercion"], 1)

            # Annotated shop_prices on a detected frame exempts it when gold/level/hp/stage are all null
            shop_only_truth = tmp_dir / "shop_only_truth.json"
            shop_only_truth.write_text(
                json.dumps(
                    [
                        {
                            "id": "f_shop_only",
                            "image_path": str(pos_path),
                            "hud_visible": True,
                            "gold": None,
                            "level": None,
                            "hp": None,
                            "stage": None,
                            "shop_prices": [3, None],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            shop_only_pass = evaluator.evaluate_holdout(
                shop_only_truth,
                split="synthetic-expanded",
                evidence_kind="synthetic",
                min_samples=1,
                min_accuracy=1.0,
                max_p95_ms=50.0,
                pipeline=_StubPipeline(null_gold_level=True),
            )
            self.assertEqual(shop_only_pass["decision"], "PASS")
            self.assertEqual(shop_only_pass["unknown_coercion"], 0)


if __name__ == "__main__":
    unittest.main()
