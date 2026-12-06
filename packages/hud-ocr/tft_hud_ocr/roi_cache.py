"""Low-latency per-ROI pixel-diff cache wrapper for repeated live/VOD HUD frames."""

from __future__ import annotations

import copy
from typing import Any

from .hud_ocr import crop, padded_price_box, pixel_box
from .set19_postprocess import roi_digest


class CachedHudReader:
    """Wrap a HudReader to skip redundant OCR when monitored HUD ROIs are pixel-identical."""

    def __init__(self, reader: Any) -> None:
        self.reader = reader
        self._last_digests: tuple[bytes, ...] | None = None
        self._last_result: dict[str, Any] | None = None
        self.hits = 0
        self.misses = 0
        self.partial_unchanged_rois = 0

    def reset(self) -> None:
        self._last_digests = None
        self._last_result = None

    def stats(self) -> dict[str, Any]:
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hits / total, 4) if total else 0.0,
            "partial_unchanged_rois": self.partial_unchanged_rois,
        }

    def read_crops(self, im: Any, boxes: Any, *, force_refresh: bool = False) -> dict[str, Any]:
        digest_boxes = list(boxes)
        if len(boxes) > 7:
            digest_boxes.extend(padded_price_box(box, im.height) for box in boxes[7:])
        digests = tuple(roi_digest(im.crop(box)) for box in digest_boxes)

        if not force_refresh and self._last_digests == digests and self._last_result is not None:
            self.hits += 1
            return copy.deepcopy(self._last_result)

        if self._last_digests is not None and len(self._last_digests) == len(digests):
            self.partial_unchanged_rois += sum(
                prev == curr for prev, curr in zip(self._last_digests, digests)
            )
        self.misses += 1
        result = self.reader.read_crops(im, boxes)
        has_transient_error = bool(
            isinstance(result, dict)
            and (result.get("priceOcrError") or result.get("shopOptionOcrError"))
        )
        if has_transient_error:
            self._last_digests = None
            self._last_result = None
        else:
            self._last_digests = digests
            self._last_result = copy.deepcopy(result)
        return result

    def read(self, im: Any, *, force_refresh: bool = False) -> dict[str, Any]:
        viewport = crop(im, self.reader.profile["viewport"])
        boxes = [pixel_box(box, viewport.size) for box in self.reader.hud_boxes()]
        return self.read_crops(viewport, boxes, force_refresh=force_refresh)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.reader, name)
