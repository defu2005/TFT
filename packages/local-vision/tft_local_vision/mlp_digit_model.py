"""Zero-Tesseract pure-NumPy/stdlib MLP digit classifier for LocalVisionReader."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Sequence

try:
    import numpy as np  # type: ignore
except ImportError:  # pragma: no cover - pure stdlib fallback used on minimal environments
    np = None  # type: ignore[assignment]

from .digit_reader import PATCH_DIM

MLP_SCHEMA = "tft.local_vision.digit_mlp.v1"


def _validate_matrix(rows: Any, in_dim: int, name: str) -> list[list[float]]:
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{name} must be a non-empty 2D list")
    out: list[list[float]] = []
    for r_idx, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != in_dim:
            raise ValueError(f"{name}[{r_idx}] must have length {in_dim}")
        parsed = [float(v) for v in row]
        if not all(math.isfinite(v) for v in parsed):
            raise ValueError(f"{name}[{r_idx}] contains non-finite value")
        out.append(parsed)
    return out


def _validate_vector(vec: Any, length: int, name: str) -> list[float]:
    if not isinstance(vec, list) or len(vec) != length:
        raise ValueError(f"{name} must have length {length}")
    parsed = [float(v) for v in vec]
    if not all(math.isfinite(v) for v in parsed):
        raise ValueError(f"{name} contains non-finite value")
    return parsed


class MlpDigitClassifier:
    """Compact pure-NumPy/stdlib feed-forward MLP over normalized 16x24 digit patches."""

    def __init__(self, layers: Sequence[dict[str, Any]], *, temperature: float = 1.0) -> None:
        if not layers:
            raise ValueError("MlpDigitClassifier requires at least one layer")
        temp = float(temperature)
        if not math.isfinite(temp) or temp <= 0.0:
            raise ValueError(f"temperature must be finite and > 0, got {temperature!r}")
        self.temperature = temp

        parsed_layers: list[dict[str, Any]] = []
        expected_in = PATCH_DIM
        for idx, layer in enumerate(layers):
            if not isinstance(layer, dict):
                raise ValueError(f"layers[{idx}] must be a JSON object")
            weights = _validate_matrix(layer.get("weights"), expected_in, f"layers[{idx}].weights")
            out_dim = len(weights)
            bias = _validate_vector(layer.get("bias"), out_dim, f"layers[{idx}].bias")
            act = str(layer.get("activation", "relu" if idx < len(layers) - 1 else "linear")).lower()
            if act not in ("relu", "linear"):
                raise ValueError(f"Unsupported activation {act!r} in layers[{idx}]")
            entry: dict[str, Any] = {
                "weights": weights,
                "bias": bias,
                "activation": act,
            }
            if np is not None:
                entry["w_np"] = np.asarray(weights, dtype=np.float64)
                entry["b_np"] = np.asarray(bias, dtype=np.float64)
            parsed_layers.append(entry)
            expected_in = out_dim

        if expected_in not in (10, 11):
            raise ValueError(f"Final MLP output dimension must be 10 or 11, got {expected_in}")
        self.num_classes = expected_in
        self.layers = parsed_layers

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "MlpDigitClassifier":
        if not isinstance(payload, dict) or payload.get("schema") != MLP_SCHEMA:
            raise ValueError(f"Expected MLP schema {MLP_SCHEMA!r}")
        raw_temp = payload.get("temperature", 1.0)
        if not isinstance(raw_temp, (int, float)) or isinstance(raw_temp, bool):
            raise ValueError(f"temperature must be a finite number > 0, got {raw_temp!r}")
        raw_layers = payload.get("layers")
        if not isinstance(raw_layers, list):
            raise ValueError("MLP 'layers' must be a list")
        return cls(raw_layers, temperature=float(raw_temp))

    @classmethod
    def from_file(cls, path: str | Path) -> "MlpDigitClassifier":
        raw = Path(path).read_text(encoding="utf-8")
        return cls.from_payload(json.loads(raw))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": MLP_SCHEMA,
            "patch_size": [16, 24],
            "temperature": round(self.temperature, 6),
            "layers": [
                {
                    "activation": layer["activation"],
                    "weights": layer["weights"],
                    "bias": layer["bias"],
                }
                for layer in self.layers
            ],
        }

    def _forward_logits(self, vec: Sequence[float]) -> list[float] | None:
        if np is not None:
            x = np.asarray(vec, dtype=np.float64)
            if not np.all(np.isfinite(x)):
                return None
            for layer in self.layers:
                x = layer["w_np"] @ x + layer["b_np"]
                if layer["activation"] == "relu":
                    x = np.maximum(x, 0.0)
            logits = [float(v) for v in x.tolist()]
        else:
            vals = [float(v) for v in vec]
            if not all(math.isfinite(v) for v in vals):
                return None
            for layer in self.layers:
                nxt: list[float] = []
                act = layer["activation"]
                for w_row, b_val in zip(layer["weights"], layer["bias"]):
                    z = sum(w * x for w, x in zip(w_row, vals)) + b_val
                    if act == "relu" and z < 0.0:
                        z = 0.0
                    nxt.append(z)
                vals = nxt
            logits = vals

        if len(logits) != self.num_classes or not all(math.isfinite(v) for v in logits):
            return None
        return logits

    def classify_patch(
        self,
        vec: list[float],
        *,
        min_score: float = 0.56,
        min_margin: float = 0.03,
    ) -> tuple[int | None, float | None]:
        """Classify a 384-D normalized digit patch into (digit, conf_pct) or abstain as (None, None)."""
        if len(vec) != PATCH_DIM or not any(vec):
            return None, None
        logits = self._forward_logits(vec)
        if logits is None:
            return None, None

        scaled = [v / self.temperature for v in logits]
        max_logit = max(scaled)
        exps = [math.exp(v - max_logit) for v in scaled]
        denom = sum(exps)
        if not math.isfinite(denom) or denom <= 0.0:
            return None, None
        probs = [e / denom for e in exps]

        best_idx = 0
        best_p = probs[0]
        second_p = -1.0
        for idx in range(1, self.num_classes):
            p = probs[idx]
            if p > best_p:
                second_p = best_p
                best_p = p
                best_idx = idx
            elif p > second_p:
                second_p = p

        # Class 10 (when present) is an explicit non-digit / background OOD rejection class
        if best_idx >= 10:
            return None, None
        margin = best_p - second_p
        if best_p < min_score or margin < min_margin:
            return None, None
        return best_idx, round(best_p * 100.0, 2)
