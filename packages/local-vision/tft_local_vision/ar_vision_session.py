"""Frame orchestration for desktop and perspective-corrected TFT HUD vision."""

from __future__ import annotations

import math
import time
from typing import Any, Sequence

from PIL import Image

from .digit_reader import DigitTemplateModel
from .hud_anchor_detector import detect_shop_band_anchor
from .pipeline import LocalVisionPipeline
from .temporal_ar_tracker import TemporalAnchorTracker, TemporalQuadTracker
from .viewport_rectifier import rectify_perspective
from .xp_reader import LocalXpReader

SCHEMA_AR_SESSION = "tft.local_vision.ar_session.v1"
UNKNOWN_POLICY = "unknown != 0"
VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})


class ArVisionSession:
    """Track viewport geometry and combine HUD, shop, and XP reads per frame."""

    def __init__(
        self,
        *,
        pipeline: LocalVisionPipeline | None = None,
        xp_reader: LocalXpReader | None = None,
        anchor_tracker: TemporalAnchorTracker | None = None,
        quad_tracker: TemporalQuadTracker | None = None,
        evidence_kind: str = "unknown",
        use_anchor_gate: bool = True,
    ) -> None:
        if not isinstance(evidence_kind, str) or evidence_kind not in VALID_EVIDENCE_KINDS:
            raise ValueError(
                f"evidence_kind must be one of {sorted(VALID_EVIDENCE_KINDS)}, got {evidence_kind!r}"
            )
        self.evidence_kind = evidence_kind
        for comp_name, comp in (
            ("pipeline", pipeline),
            ("anchor_tracker", anchor_tracker),
            ("quad_tracker", quad_tracker),
        ):
            if comp is not None:
                comp_kind = getattr(comp, "evidence_kind", None)
                if comp_kind is not None and comp_kind != evidence_kind and comp_kind != "unknown":
                    raise ValueError(f"{comp_name}.evidence_kind={comp_kind!r} conflicts with {evidence_kind!r}")
        self.pipeline = pipeline if pipeline is not None else LocalVisionPipeline(
            evidence_kind=evidence_kind
        )
        if xp_reader is None:
            reader = getattr(self.pipeline, "_reader", None)
            model = getattr(reader, "model", None)
            if model is None:
                model = DigitTemplateModel({})
            xp_reader = LocalXpReader(model=model)
        self.xp_reader = xp_reader
        self.anchor_tracker = (
            anchor_tracker if anchor_tracker is not None else
            TemporalAnchorTracker(evidence_kind=evidence_kind)
        )
        self.quad_tracker = (
            quad_tracker if quad_tracker is not None else
            TemporalQuadTracker(evidence_kind=evidence_kind)
        )
        self.use_anchor_gate = use_anchor_gate
        self.last_timestamp_s: float | None = None

    def reset(self) -> None:
        """Clear cached frame data and temporal geometry state."""
        self.pipeline.reset()
        self.anchor_tracker.reset()
        self.quad_tracker.reset()
        self.last_timestamp_s = None

    @staticmethod
    def _validate_timestamp(timestamp_s: float, last_timestamp_s: float | None) -> float:
        if isinstance(timestamp_s, bool) or not isinstance(timestamp_s, (int, float)):
            raise ValueError("timestamp_s must be a finite non-bool number")
        value = float(timestamp_s)
        if not math.isfinite(value):
            raise ValueError("timestamp_s must be a finite non-bool number")
        if last_timestamp_s is not None and value < last_timestamp_s:
            raise ValueError("timestamp_s must be monotonic")
        return value

    def _abstain(
        self,
        *,
        timestamp_s: float,
        tracker_state: str,
        rectified: bool,
        occluded: bool = False,
        shop_box_norm: Any = None,
        started_at: float,
    ) -> dict[str, Any]:
        return {
            "schema": SCHEMA_AR_SESSION,
            "evidence_kind": self.evidence_kind,
            "unknown_policy": UNKNOWN_POLICY,
            "occluded": occluded,
            "tracker_state": tracker_state,
            "rectified": rectified,
            "shop_box_norm": shop_box_norm,
            "hudDetected": False,
            "gold": None,
            "level": None,
            "hp": None,
            "stage": None,
            "xp_text": None,
            "xp_current": None,
            "xp_target": None,
            "xpUnknown": True,
            "shopIcons": [],
            "shopPrices": [],
            "latency_ms": round((time.perf_counter() - started_at) * 1000.0, 3),
        }

    def process_frame(
        self,
        im: Image.Image,
        *,
        timestamp_s: float,
        quad_corners: Sequence[tuple[float, float]] | None = None,
        occluded: bool = False,
    ) -> dict[str, Any]:
        """Process one frame, preserving missing observations as unknown values."""
        started_at = time.perf_counter()
        timestamp = self._validate_timestamp(timestamp_s, self.last_timestamp_s)
        if not isinstance(occluded, bool):
            raise ValueError("occluded must be a bool")
        width, height = im.size
        if width <= 0 or height <= 0:
            raise ValueError("image width and height must be positive")

        rectified = False
        work_im = im
        quad_state: str | None = None

        if occluded:
            self.anchor_tracker.update(
                None, timestamp_s=timestamp, confidence=0.0, occluded=True
            )
            if quad_corners is not None or getattr(self.quad_tracker, "_locked", False):
                self.quad_tracker.update(
                    None, timestamp_s=timestamp, confidence=0.0, occluded=True
                )
            result = self._abstain(
                timestamp_s=timestamp,
                tracker_state="occluded",
                rectified=False,
                occluded=True,
                started_at=started_at,
            )
            self.last_timestamp_s = timestamp
            return result

        if quad_corners is not None:
            quad_result = self.quad_tracker.update(quad_corners, timestamp_s=timestamp)
            quad_state = quad_result["state"]
            if quad_state in ("locked", "coasting") and not quad_result.get("unknown", False):
                normalized_quad = quad_result.get("smoothed_quad")
                if normalized_quad is None:
                    result = self._abstain(
                        timestamp_s=timestamp,
                        tracker_state=quad_state,
                        rectified=False,
                        started_at=started_at,
                    )
                    self.last_timestamp_s = timestamp
                    return result
                pixel_quad = tuple((x * (width - 1), y * (height - 1)) for x, y in normalized_quad)
                work_im = rectify_perspective(
                    im, pixel_quad, target_size=(1920, 1080)
                )
                rectified = True
            else:
                result = self._abstain(
                    timestamp_s=timestamp,
                    tracker_state=quad_state,
                    rectified=False,
                    started_at=started_at,
                )
                self.last_timestamp_s = timestamp
                return result

        shop_box_norm = None
        tracker_state = quad_state or "desktop"
        if self.use_anchor_gate:
            detection = detect_shop_band_anchor(
                work_im, evidence_kind=self.evidence_kind
            )
            detected = bool(detection.get("detected"))
            anchor_result = self.anchor_tracker.update(
                detection.get("shop_box_norm") if detected else None,
                timestamp_s=timestamp,
                confidence=detection.get("anchor_confidence", 0.0) if detected else 0.0,
                occluded=False,
            )
            tracker_state = anchor_result["state"]
            shop_box_norm = anchor_result.get("smoothed_box_norm")
            if tracker_state in ("occluded", "lost") or bool(anchor_result.get("unknown")):
                result = self._abstain(
                    timestamp_s=timestamp,
                    tracker_state=tracker_state,
                    rectified=rectified,
                    occluded=tracker_state in ("occluded", "lost"),
                    shop_box_norm=shop_box_norm,
                    started_at=started_at,
                )
                self.last_timestamp_s = timestamp
                return result

        frame = self.pipeline.process_frame(work_im, now_ms=timestamp * 1000.0)
        xp = self.xp_reader.read_xp_from_frame(
            work_im, evidence_kind=self.evidence_kind
        )
        result = {
            **frame,
            **xp,
            "schema": SCHEMA_AR_SESSION,
            "evidence_kind": self.evidence_kind,
            "unknown_policy": UNKNOWN_POLICY,
            "occluded": False,
            "tracker_state": tracker_state,
            "rectified": rectified,
            "shop_box_norm": shop_box_norm,
            "latency_ms": round((time.perf_counter() - started_at) * 1000.0, 3),
        }
        self.last_timestamp_s = timestamp
        return result
