import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.ar_vision_session import ArVisionSession
from tft_local_vision.temporal_ar_tracker import TemporalAnchorTracker


class _Pipeline:
    def __init__(self):
        self._reader = type("Reader", (), {"model": object()})()
        self.calls = []
        self.resets = 0

    def process_frame(self, im, *, now_ms):
        self.calls.append((im, now_ms))
        return {
            "schema": "tft.local_vision.frame.v1",
            "hudDetected": True,
            "gold": 37,
            "level": None,
            "hp": None,
            "stage": "2-1",
            "shopIcons": [],
            "shopPrices": [None],
            "latency_ms": 1.5,
        }

    def reset(self):
        self.resets += 1


class _XpReader:
    def __init__(self):
        self.model = None
        self.calls = []

    def read_xp_from_frame(self, im, *, evidence_kind):
        self.calls.append((im, evidence_kind))
        return {
            "xp_text": "2/10",
            "xp_current": 2,
            "xp_target": 10,
            "xpUnknown": False,
        }


class _Tracker:
    def __init__(self, state="locked", value=(0.2, 0.7, 0.8, 0.9), unknown=False):
        self.state = state
        self.value = value
        self.unknown = unknown
        self.calls = []
        self.resets = 0

    def update(self, value, *, timestamp_s, confidence=1.0, occluded=False):
        self.calls.append((value, timestamp_s, confidence, occluded))
        result = {"state": self.state, "unknown": self.unknown}
        if self.value and isinstance(self.value[0], tuple):
            result["smoothed_quad"] = self.value
        else:
            result["smoothed_box_norm"] = self.value
        return result

    def reset(self):
        self.resets += 1


class ArVisionSessionTests(unittest.TestCase):
    def setUp(self):
        self.pipeline = _Pipeline()
        self.xp_reader = _XpReader()
        self.anchor_tracker = _Tracker()
        self.quad_tracker = _Tracker(value=(
            (0.05, 0.05), (0.95, 0.05), (0.95, 0.95), (0.05, 0.95)
        ))
        self.session = ArVisionSession(
            pipeline=self.pipeline,
            xp_reader=self.xp_reader,
            anchor_tracker=self.anchor_tracker,
            quad_tracker=self.quad_tracker,
            evidence_kind="real",
        )
        self.image = Image.new("RGB", (320, 180), "gray")

    def test_normal_desktop_frame_merges_known_and_unknown_values(self):
        anchor = {
            "detected": True,
            "shop_box_norm": (0.2, 0.7, 0.8, 0.9),
            "anchor_confidence": 0.9,
        }
        with patch("tft_local_vision.ar_vision_session.detect_shop_band_anchor", return_value=anchor):
            result = self.session.process_frame(self.image, timestamp_s=1.25)

        self.assertEqual(result["schema"], "tft.local_vision.ar_session.v1")
        self.assertEqual(result["evidence_kind"], "real")
        self.assertEqual(result["gold"], 37)
        self.assertIsNone(result["level"])
        self.assertEqual(result["xp_text"], "2/10")
        self.assertEqual(result["shopPrices"], [None])
        self.assertEqual(self.pipeline.calls[0][1], 1250.0)
        self.assertFalse(result["rectified"])
        self.assertEqual(result["tracker_state"], "locked")

    def test_tilted_ar_quad_is_smoothed_and_rectified_before_reading(self):
        corners = ((0.08, 0.1), (0.92, 0.08), (0.9, 0.9), (0.1, 0.92))
        anchor = {
            "detected": True,
            "shop_box_norm": (0.2, 0.7, 0.8, 0.9),
            "anchor_confidence": 0.9,
        }
        with patch("tft_local_vision.ar_vision_session.detect_shop_band_anchor", return_value=anchor):
            result = self.session.process_frame(
                self.image, timestamp_s=1.0, quad_corners=corners
            )

        self.assertTrue(result["rectified"])
        self.assertEqual(self.pipeline.calls[0][0].size, (1920, 1080))
        self.assertEqual(self.quad_tracker.calls[0][0], corners)

    def test_explicit_occlusion_abstains_and_notifies_trackers(self):
        result = self.session.process_frame(self.image, timestamp_s=1.0, occluded=True)
        self.assertTrue(result["occluded"])
        self.assertFalse(result["hudDetected"])
        self.assertIsNone(result["gold"])
        self.assertIsNone(result["xp_current"])
        self.assertTrue(result["xpUnknown"])
        self.assertEqual(self.anchor_tracker.calls[-1], (None, 1.0, 0.0, True))
        self.assertFalse(self.pipeline.calls)

    def test_anchor_gate_lost_abstains_with_unknown_policy(self):
        self.anchor_tracker.state = "lost"
        self.anchor_tracker.unknown = True
        with patch("tft_local_vision.ar_vision_session.detect_shop_band_anchor",
                   return_value={"detected": False, "anchor_confidence": 0.0}):
            result = self.session.process_frame(self.image, timestamp_s=1.0)
        self.assertEqual(result["tracker_state"], "lost")
        self.assertEqual(result["unknown_policy"], "unknown != 0")
        self.assertIsNone(result["gold"])
        self.assertIsNone(result["xp_text"])
        self.assertTrue(result["xpUnknown"])
        self.assertFalse(self.pipeline.calls)

    def test_timestamp_validation_does_not_advance_session(self):
        for invalid in (True, math.inf, math.nan, -math.inf):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.session.process_frame(self.image, timestamp_s=invalid)
        self.session.process_frame(self.image, timestamp_s=2.0)
        with self.assertRaises(ValueError):
            self.session.process_frame(self.image, timestamp_s=1.9)
        with self.assertRaises(ValueError):
            self.session.process_frame(self.image, timestamp_s=float("nan"))
        self.assertEqual(self.session.last_timestamp_s, 2.0)

    def test_reset_clears_pipeline_trackers_and_timestamp(self):
        self.session.process_frame(self.image, timestamp_s=2.0)
        self.session.reset()
        self.assertIsNone(self.session.last_timestamp_s)
        self.assertEqual(self.pipeline.resets, 1)
        self.assertEqual(self.anchor_tracker.resets, 1)
        self.assertEqual(self.quad_tracker.resets, 1)
        self.session.process_frame(self.image, timestamp_s=0.0)

    def test_constructor_validates_evidence_kind(self):
        with self.assertRaises(ValueError):
            ArVisionSession(evidence_kind="invented")


if __name__ == "__main__":
    unittest.main()
