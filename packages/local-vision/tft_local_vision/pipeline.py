"""Zero-Tesseract local Vision pipeline combining dirty-region gating, HUD digits, and icon matching."""

from __future__ import annotations

import copy
import time
from typing import Any, Mapping, Sequence
from PIL import Image

from .digit_reader import LocalHudVisionReader
from .dirty_region import DirtyRegionTracker, ROI, _normalized_pixel_box
from .icon_matcher import IconIndex
from .hp_stage_reader import LocalHpStageReader
from .shop_price_reader import LocalShopPriceReader

VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})


class LocalVisionPipeline:
    """Orchestrates dirty-region caching, zero-Tesseract HUD digit reading, and shop icon matching."""

    def __init__(
        self,
        reader: LocalHudVisionReader | None = None,
        tracker: DirtyRegionTracker | None = None,
        icon_index: IconIndex | None = None,
        *,
        shop_icon_boxes: Sequence[ROI] | None = None,
        evidence_kind: str = "unknown",
        min_icon_score: float = 0.78,
        min_icon_margin: float = 0.04,
        hp_stage_reader: LocalHpStageReader | None = None,
        hp_box: ROI | None = None,
        stage_box: ROI | None = None,
        shop_price_reader: LocalShopPriceReader | None = None,
        shop_price_boxes: Sequence[ROI] | None = None,
    ) -> None:
        if evidence_kind not in VALID_EVIDENCE_KINDS:
            raise ValueError(
                f"evidence_kind must be one of {sorted(VALID_EVIDENCE_KINDS)}, got {evidence_kind!r}"
            )
        boxes_tuple: tuple[ROI, ...] = tuple(tuple(float(v) for v in b) for b in (shop_icon_boxes or ()))
        for box in boxes_tuple:
            if len(box) != 4:
                raise ValueError("Each shop_icon_boxes entry must contain 4 normalized coordinates")
            x1, y1, x2, y2 = box
            if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
                raise ValueError(f"Invalid normalized shop_icon_boxes coordinates: {box!r}")

        def validate_box(box: ROI | None, name: str) -> ROI | None:
            if box is None:
                return None
            normalized = tuple(float(v) for v in box)
            if len(normalized) != 4:
                raise ValueError(f"{name} must contain 4 normalized coordinates")
            x1, y1, x2, y2 = normalized
            if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
                raise ValueError(f"Invalid normalized {name} coordinates: {normalized!r}")
            return normalized

        self._reader = reader or LocalHudVisionReader()
        self._tracker = tracker if tracker is not None else DirtyRegionTracker()
        self._icon_index = icon_index
        self._shop_icon_boxes = boxes_tuple
        self._hp_stage_reader = hp_stage_reader
        self._hp_box = validate_box(hp_box, "hp_box")
        self._stage_box = validate_box(stage_box, "stage_box")
        self._shop_price_boxes = tuple(
            validate_box(box, "shop_price_boxes entry") for box in (shop_price_boxes or ())
        )
        self._shop_price_reader = shop_price_reader
        if tracker is None:
            for name, box in (("hp", self._hp_box), ("stage", self._stage_box)):
                if box is not None:
                    self._tracker.boxes[name] = box
            for idx, box in enumerate(self._shop_price_boxes):
                self._tracker.boxes[f"shopPrice{idx}"] = box
        self.evidence_kind = evidence_kind
        self._min_icon_score = float(min_icon_score)
        self._min_icon_margin = float(min_icon_margin)
        self._last_frame: dict[str, Any] | None = None

    def reset(self) -> None:
        """Reset dirty-region cache and clear the last decoded frame."""
        self._tracker.reset()
        self._last_frame = None

    def process_frame(self, im: Image.Image, *, now_ms: float | None = None) -> dict[str, Any]:
        """Inspect a frame and return a canonical tft.local_vision.frame.v1 payload."""
        t0 = time.perf_counter()
        should_process, check_ms, deltas = self._tracker.inspect(im, now_ms=now_ms)
        if not should_process and self._last_frame is not None:
            cached = copy.deepcopy(self._last_frame)
            cached["skipped"] = True
            cached["dirtyRegions"] = []
            cached["check_ms"] = round(check_ms, 3)
            cached["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)
            return cached

        hud = self._reader.read(im)
        hp = stage = None
        if self._hp_stage_reader is not None:
            if self._hp_box is not None:
                hp, _ = self._hp_stage_reader.read_hp(
                    im.crop(_normalized_pixel_box(self._hp_box, im.size))
                )
            if self._stage_box is not None:
                stage, _ = self._hp_stage_reader.read_stage(
                    im.crop(_normalized_pixel_box(self._stage_box, im.size))
                )
        dirty_regions = sorted(name for name, delta in deltas.items() if delta >= self._tracker.threshold)

        shop_icons: list[dict[str, Any]] = []
        if self._icon_index is not None and self._shop_icon_boxes:
            for idx, box in enumerate(self._shop_icon_boxes):
                crop_im = im.crop(_normalized_pixel_box(box, im.size))
                label, score = self._icon_index.match(
                    crop_im,
                    min_score=self._min_icon_score,
                    min_margin=self._min_icon_margin,
                )
                shop_icons.append(
                    {
                        "slot": idx,
                        "id": label,
                        "score": score,
                        "unknown": label is None,
                    }
                )

        shop_prices: list[int | None] = []
        shop_unknown_price_slots: list[int] = []
        if self._shop_price_reader is not None and self._shop_price_boxes:
            price_result = self._shop_price_reader.read_shop_prices(
                [im.crop(_normalized_pixel_box(box, im.size)) for box in self._shop_price_boxes]
            )
            shop_prices = list(price_result.get("prices") or [])
            shop_unknown_price_slots = list(price_result.get("unknownSlots") or [])

        hud_detected = bool(hud.get("hudDetected"))
        gold = hud.get("gold") if hud_detected else None
        level = hud.get("level") if hud_detected else None
        raw_conf = hud.get("confidences") or {}
        confidences = {
            "gold": raw_conf.get("gold") if hud_detected and gold is not None else None,
            "level": raw_conf.get("level") if hud_detected and level is not None else None,
        }

        frame: dict[str, Any] = {
            "schema": "tft.local_vision.frame.v1",
            "evidence_kind": self.evidence_kind,
            "unknown_policy": "unknown != 0",
            "backend": str(hud.get("backend") or "local-vision"),
            "hudDetected": hud_detected,
            "gold": gold,
            "level": level,
            "hp": hp,
            "stage": stage,
            "hpUnknown": hp is None,
            "stageUnknown": stage is None,
            "hudGoldUnknown": gold is None,
            "hudLevelUnknown": level is None,
            "confidences": confidences,
            "shopIcons": shop_icons,
            "shopPrices": shop_prices,
            "shopUnknownPriceSlots": shop_unknown_price_slots,
            "dirtyRegions": dirty_regions,
            "skipped": False,
            "check_ms": round(check_ms, 3),
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }
        self._last_frame = copy.deepcopy(frame)
        return frame


def to_hud_snapshot(frame: Mapping[str, Any]) -> dict[str, Any]:
    """Convert a tft.local_vision.frame.v1 dict into a Coach-compatible HUD snapshot (unknown != 0)."""
    hud_detected = bool(frame.get("hudDetected"))
    gold = frame.get("gold") if hud_detected else None
    level = frame.get("level") if hud_detected else None
    hp = frame.get("hp")
    stage = frame.get("stage")
    shop_prices = frame.get("shopPrices") or []
    shop_unknown_price_slots = frame.get("shopUnknownPriceSlots") or [
        idx for idx, price in enumerate(shop_prices) if price is None
    ]
    evidence_kind = frame.get("evidence_kind", "unknown")
    if evidence_kind not in VALID_EVIDENCE_KINDS:
        evidence_kind = "unknown"
    return {
        "hudDetected": hud_detected,
        "gold": gold,
        "level": level,
        "hp": hp,
        "stage": stage,
        "shopPrices": shop_prices,
        "shopUnknownPriceSlots": shop_unknown_price_slots,
        "hpUnknown": hp is None,
        "stageUnknown": stage is None,
        "hudGoldUnknown": gold is None,
        "hudLevelUnknown": level is None,
        "backend": str(frame.get("backend") or "local-vision"),
        "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0",
    }
