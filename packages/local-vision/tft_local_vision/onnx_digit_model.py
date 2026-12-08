"""Optional Tiny-CNN ONNX digit classifier with template fallback and strict abstention."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from .digit_reader import DEFAULT_MODEL_PATH, DigitTemplateModel, PATCH_DIM, PATCH_H, PATCH_W
from .mlp_digit_model import MLP_SCHEMA, MlpDigitClassifier


def _load_onnxruntime() -> Any:
    """Lazy import onnxruntime so template-only environments require zero ONNX dependency."""
    import onnxruntime as ort  # type: ignore

    return ort


def _softmax(logits: list[float]) -> list[float]:
    if not logits:
        return []
    m = max(logits)
    exps = [math.exp(v - m) for v in logits]
    total = sum(exps)
    if total <= 0.0:
        return [0.0] * len(logits)
    return [e / total for e in exps]


def _score_logits(
    logits: list[float],
    *,
    min_score: float,
    min_margin: float,
) -> tuple[int | None, float | None]:
    if len(logits) != 10:
        return None, None
    vals = [float(v) for v in logits]
    if not all(math.isfinite(v) for v in vals):
        return None, None
    probs = _softmax(vals)
    ranked = sorted(enumerate(probs), key=lambda kv: kv[1], reverse=True)
    best_digit, best_prob = ranked[0]
    second_prob = ranked[1][1]
    if best_prob < float(min_score) or (best_prob - second_prob) < float(min_margin):
        return None, None
    return int(best_digit), round(float(best_prob) * 100.0, 1)


def _derive_image_size(inputs: list[Any], explicit_size: tuple[int, int] | None) -> tuple[int, int]:
    if explicit_size is not None:
        return (int(explicit_size[0]), int(explicit_size[1]))
    if inputs:
        shape = getattr(inputs[0], "shape", None)
        if isinstance(shape, (list, tuple)) and len(shape) >= 4:
            h, w = shape[-2], shape[-1]
            if isinstance(h, int) and not isinstance(h, bool) and h > 0 and isinstance(w, int) and not isinstance(w, bool) and w > 0:
                return (h, w)
    return (PATCH_H, PATCH_W)


class OnnxDigitClassifier:
    """Tiny-CNN ONNX digit classifier implementing the DigitTemplateModel interface."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        *,
        session: Any = None,
        image_size: tuple[int, int] | None = None,
        input_name: str | None = None,
    ) -> None:
        self.model_path = Path(model_path) if model_path is not None else None
        if session is not None:
            self._session = session
        else:
            if self.model_path is None or not self.model_path.is_file():
                raise FileNotFoundError(f"ONNX model not found: {model_path}")
            ort = _load_onnxruntime()
            self._session = ort.InferenceSession(str(self.model_path), providers=["CPUExecutionProvider"])
        inputs = self._session.get_inputs()
        self.image_size = _derive_image_size(inputs, image_size)
        if input_name is not None:
            self._input_name = input_name
        else:
            self._input_name = str(inputs[0].name) if inputs else "image"

    def _run_tensor_2d(self, rows: list[list[float]]) -> list[float]:
        # Support either numpy arrays or nested Python 4D lists (NCHW: [1, 1, H, W])
        try:
            import numpy as np  # type: ignore

            tensor: Any = np.asarray([[rows]], dtype=np.float32)
        except ImportError:
            tensor = [[rows]]
        outputs = self._session.run(None, {self._input_name: tensor})
        logits = outputs[0][0]
        return [float(x) for x in logits]

    def classify_image(
        self,
        crop: Image.Image,
        *,
        min_score: float = 0.62,
        min_margin: float = 0.05,
    ) -> tuple[int | None, float | None]:
        """Classify a glyph crop image (LANCZOS resized to model HxW) with strict abstention."""
        h, w = self.image_size
        gray = ImageOps.grayscale(crop).resize((w, h), Image.Resampling.LANCZOS)
        raw = [b / 255.0 for b in gray.tobytes()]
        if not any(v > 0.0 for v in raw):
            return None, None
        rows = [raw[r * w : (r + 1) * w] for r in range(h)]
        logits = self._run_tensor_2d(rows)
        return _score_logits(logits, min_score=min_score, min_margin=min_margin)

    def classify_patch(
        self,
        vec: list[float],
        *,
        min_score: float = 0.56,
        min_margin: float = 0.03,
    ) -> tuple[int | None, float | None]:
        """Classify a flattened normalized patch vector (PATCH_DIM=384) via ONNX Tiny-CNN."""
        if len(vec) != PATCH_DIM or not any(vec):
            return None, None
        # Rescale zero-mean/unit-L2 patch back into non-negative 0..1 intensity range cleanly
        vmin = min(vec)
        vmax = max(vec)
        span = vmax - vmin
        if span <= 1e-6:
            return None, None
        normed = [(v - vmin) / span for v in vec]
        h, w = self.image_size
        if (h, w) == (PATCH_H, PATCH_W):
            rows = [normed[r * PATCH_W : (r + 1) * PATCH_W] for r in range(PATCH_H)]
        else:
            src = Image.new("L", (PATCH_W, PATCH_H))
            src.putdata([int(round(v * 255.0)) for v in normed])
            resized = src.resize((w, h), Image.Resampling.LANCZOS)
            rb = [b / 255.0 for b in resized.tobytes()]
            rows = [rb[r * w : (r + 1) * w] for r in range(h)]
        logits = self._run_tensor_2d(rows)
        return _score_logits(logits, min_score=min_score, min_margin=min_margin)


def load_digit_model_from_path(
    model_path: str | Path,
    *,
    image_size: tuple[int, int] | None = None,
) -> OnnxDigitClassifier | MlpDigitClassifier | DigitTemplateModel:
    """Load an ONNX, MLP JSON, or template-bank digit classifier by inspecting extension/schema."""
    path = Path(model_path)
    if path.suffix.lower() == ".onnx":
        return OnnxDigitClassifier(path, image_size=image_size)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Digit model JSON payload must be an object")
    if payload.get("schema") == MLP_SCHEMA:
        return MlpDigitClassifier.from_payload(payload)
    templates = payload.get("templates", {})
    if not isinstance(templates, dict):
        raise ValueError("Digit template model 'templates' field must be an object")
    return DigitTemplateModel(templates)


def load_digit_classifier(
    *,
    onnx_path: str | Path | None = None,
    mlp_path: str | Path | None = None,
    template_path: str | Path | None = DEFAULT_MODEL_PATH,
    image_size: tuple[int, int] | None = None,
) -> OnnxDigitClassifier | MlpDigitClassifier | DigitTemplateModel:
    """Return ONNX if ready, else MLP if provided, else fallback to shipped/given DigitTemplateModel."""
    if onnx_path is not None and Path(onnx_path).is_file():
        try:
            _load_onnxruntime()
            return OnnxDigitClassifier(onnx_path, image_size=image_size)
        except Exception:
            pass
    if mlp_path is not None and Path(mlp_path).is_file():
        return MlpDigitClassifier.from_file(mlp_path)
    if template_path is not None and Path(template_path).is_file():
        return load_digit_model_from_path(template_path, image_size=image_size)
    return DigitTemplateModel({})
