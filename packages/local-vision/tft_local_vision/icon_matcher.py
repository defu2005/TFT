"""Fast cosine-similarity matcher for Riot Data Dragon champion, item, and augment icons."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any
from PIL import Image


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-9:
        return [0.0] * len(vec)
    inv = 1.0 / norm
    return [v * inv for v in vec]


def compute_icon_descriptor(im: Image.Image, size: tuple[int, int] = (16, 16)) -> list[float]:
    """Build a normalized spatial-RGB + 24-bin channel-histogram icon descriptor."""
    rgb = im.convert("RGB").resize(size, Image.Resampling.BILINEAR)
    raw = list(rgb.tobytes())
    spatial = _l2_normalize([float(v) / 255.0 for v in raw])

    hist = [0.0] * 24
    count = max(1, len(raw) // 3)
    for idx in range(0, len(raw), 3):
        hist[raw[idx] >> 5] += 1.0
        hist[8 + (raw[idx + 1] >> 5)] += 1.0
        hist[16 + (raw[idx + 2] >> 5)] += 1.0
    hist_norm = _l2_normalize([h / count for h in hist])
    return _l2_normalize([*spatial, *hist_norm])


class IconIndex:
    """Zero-dependency cosine similarity icon index with margin-based abstention (unknown != 0)."""

    def __init__(self, items: dict[str, list[float]] | None = None) -> None:
        self._items: dict[str, list[float]] = {
            key: _l2_normalize(list(vec)) for key, vec in (items or {}).items()
        }

    def __len__(self) -> int:
        return len(self._items)

    def add(self, label: str, im: Image.Image) -> None:
        """Register an icon template image under a canonical label."""
        if not label or not isinstance(label, str):
            raise ValueError("label must be a non-empty string")
        self._items[label] = compute_icon_descriptor(im)

    def to_dict(self) -> dict[str, list[float]]:
        """Serialize index descriptors for manifest/JSON storage."""
        return {k: list(v) for k, v in self._items.items()}

    @classmethod
    def from_dict(cls, payload: dict[str, list[float]]) -> "IconIndex":
        """Reconstruct index from serialized descriptors."""
        return cls(payload)

    def save(self, path: str | Path, *, meta: dict[str, Any] | None = None) -> Path:
        """Persist icon index descriptors and metadata to UTF-8 JSON."""
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "tft.local_vision.icon_index.v1",
            "unknown_policy": "unknown != 0",
            "meta": dict(meta or {}),
            "items": self.to_dict(),
        }
        out_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        return out_path

    @classmethod
    def load(cls, path: str | Path) -> "IconIndex":
        """Load an IconIndex from a saved JSON artifact."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("items"), dict):
            return cls.from_dict(raw["items"])
        if isinstance(raw, dict):
            return cls.from_dict(raw)
        raise ValueError(f"Invalid IconIndex JSON payload in {path}")

    def match(
        self,
        im: Image.Image,
        *,
        min_score: float = 0.78,
        min_margin: float = 0.04,
    ) -> tuple[str | None, float | None]:
        """Return (label, confidence_pct) or (None, None) when unknown or ambiguous."""
        if not self._items:
            return None, None
        query = compute_icon_descriptor(im)
        if not any(query):
            return None, None

        best_label: str | None = None
        best_score = -1.0
        second_score = -1.0
        for label, proto in self._items.items():
            if len(proto) != len(query):
                continue
            score = sum(a * b for a, b in zip(query, proto))
            if score > best_score:
                second_score = best_score
                best_score = score
                best_label = label
            elif score > second_score:
                second_score = score

        if best_label is None or best_score < min_score:
            return None, None
        if len(self._items) >= 2 and (best_score - second_score) < min_margin:
            return None, None
        return best_label, round(min(100.0, max(0.0, best_score * 100.0)), 1)
