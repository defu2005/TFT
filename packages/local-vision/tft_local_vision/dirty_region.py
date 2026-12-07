"""Fast dirty-region change detector over normalized HUD ROIs."""

from __future__ import annotations

import time
from typing import Mapping
from PIL import Image


ROI = tuple[float, float, float, float]


def _normalized_pixel_box(roi: ROI, size: tuple[int, int]) -> tuple[int, int, int, int]:
    width, height = size
    x1 = max(0, min(width - 1, round(roi[0] * width)))
    y1 = max(0, min(height - 1, round(roi[1] * height)))
    x2 = max(x1 + 1, min(width, round(roi[2] * width)))
    y2 = max(y1 + 1, min(height, round(roi[3] * height)))
    return (x1, y1, x2, y2)


class DirtyRegionTracker:
    """Tracks mean L1 pixel deltas across HUD ROI strips to skip static frames in sub-ms."""

    def __init__(
        self,
        boxes: Mapping[str, ROI] | None = None,
        *,
        threshold: float = 2.5,
        max_age_ms: float = 250.0,
        sample_size: tuple[int, int] = (24, 12),
    ) -> None:
        if threshold < 0:
            raise ValueError("threshold must be non-negative")
        if max_age_ms <= 0:
            raise ValueError("max_age_ms must be positive")
        self.boxes: dict[str, ROI] = dict(
            boxes
            or {
                "gold": (0.525, 0.815, 0.556, 0.848),
                "level": (0.120, 0.812, 0.222, 0.848),
                "shop": (0.230, 0.960, 0.810, 0.998),
            }
        )
        self.threshold = float(threshold)
        self.max_age_ms = float(max_age_ms)
        self.sample_size = sample_size
        self._prev_samples: dict[str, bytes] | None = None
        self._last_eval_ms: float | None = None

    def reset(self) -> None:
        """Clear cached region snapshots."""
        self._prev_samples = None
        self._last_eval_ms = None

    def _fingerprint(self, im: Image.Image) -> dict[str, bytes]:
        gray = im if im.mode == "L" else im.convert("L")
        out: dict[str, bytes] = {}
        for name, roi in self.boxes.items():
            patch = gray.crop(_normalized_pixel_box(roi, gray.size)).resize(
                self.sample_size, Image.Resampling.BILINEAR
            )
            out[name] = patch.tobytes()
        return out

    @staticmethod
    def _mean_l1(a: bytes, b: bytes) -> float:
        if not a or len(a) != len(b):
            return 255.0
        total = sum(abs(x - y) for x, y in zip(a, b))
        return total / len(a)

    def inspect(self, im: Image.Image, now_ms: float | None = None) -> tuple[bool, float, dict[str, float]]:
        """Return (should_process, check_ms, roi_deltas) for the incoming frame."""
        t0 = time.perf_counter()
        current_ms = time.monotonic() * 1000.0 if now_ms is None else float(now_ms)
        samples = self._fingerprint(im)

        if self._prev_samples is None or self._last_eval_ms is None:
            self._prev_samples = samples
            self._last_eval_ms = current_ms
            return True, (time.perf_counter() - t0) * 1000.0, {k: 255.0 for k in samples}

        deltas = {
            name: self._mean_l1(samples[name], self._prev_samples.get(name, b""))
            for name in samples
        }
        expired = (current_ms - self._last_eval_ms) >= self.max_age_ms
        dirty = any(delta >= self.threshold for delta in deltas.values())
        should_process = dirty or expired
        if should_process:
            self._prev_samples = samples
            self._last_eval_ms = current_ms
        return should_process, (time.perf_counter() - t0) * 1000.0, deltas
