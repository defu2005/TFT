"""Synthetic Pillow-only tests for flexible viewport rectification."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw, ImageFilter

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.viewport_rectifier import (  # noqa: E402
    assess_region_visibility,
    build_flexible_frame_assessment,
    infer_aspect_profile,
    project_roi_for_aspect,
    rectify_perspective,
)


class ViewportRectifierTests(unittest.TestCase):
    def test_infer_aspect_profiles(self) -> None:
        expected = {
            (1920, 1080): "16:9",
            (2560, 1440): "16:9",
            (2560, 1600): "16:10",
            (2560, 1080): "21:9",
            (3440, 1440): "21:9",
            (1024, 768): "other",
        }
        for size, profile in expected.items():
            with self.subTest(size=size):
                self.assertEqual(infer_aspect_profile(*size), profile)

    def test_project_roi_identity_center_and_edge_anchors(self) -> None:
        roi = (0.40, 0.80, 0.60, 0.90)
        projected = project_roi_for_aspect(roi, 1920, 1080)
        for got, want in zip(projected, roi):
            self.assertAlmostEqual(got, want, delta=1e-6)

        wide_center = project_roi_for_aspect(roi, 2560, 1080, "bottom_center")
        self.assertAlmostEqual((wide_center[0] + wide_center[2]) / 2, 0.5, places=6)
        self.assertLess(wide_center[2] - wide_center[0], roi[2] - roi[0])
        left_roi = (0.05, 0.4, 0.15, 0.6)
        right_roi = (0.85, 0.4, 0.95, 0.6)
        left = project_roi_for_aspect(left_roi, 2560, 1080, "left")
        right = project_roi_for_aspect(right_roi, 2560, 1080, "right")
        self.assertLess(left[0], project_roi_for_aspect(left_roi, 2560, 1080)[0])
        self.assertGreater(right[2], project_roi_for_aspect(right_roi, 2560, 1080)[2])

    def test_rectify_perspective_reorders_checkerboard_to_target(self) -> None:
        source = Image.new("RGB", (420, 300), (8, 8, 8))
        draw = ImageDraw.Draw(source)
        # A 2x2 color board drawn in an axis-aligned local rectangle.
        draw.rectangle((0, 0, 99, 99), fill="red")
        draw.rectangle((100, 0, 199, 99), fill="green")
        draw.rectangle((100, 100, 199, 199), fill="blue")
        draw.rectangle((0, 100, 99, 199), fill="yellow")
        # Four perturbed corners of the board in the larger canvas.
        canvas = Image.new("RGB", (420, 300), (8, 8, 8))
        # Bilinear placement through four quadrilateral corners via Pillow's
        # inverse map, then use those same corners for the rectifier.
        from tft_local_vision.viewport_rectifier import solve_perspective_coeffs

        corners = ((70.0, 45.0), (310.0, 65.0), (285.0, 255.0), (95.0, 230.0))
        target = ((0.0, 0.0), (199.0, 0.0), (199.0, 199.0), (0.0, 199.0))
        coeffs = solve_perspective_coeffs(target, corners)
        warped = source.transform((420, 300), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)
        canvas.paste(warped, (0, 0))
        result = rectify_perspective(canvas, corners, (320, 180))
        samples = {
            (60, 40): (255, 0, 0),
            (260, 40): (0, 128, 0),
            (260, 140): (0, 0, 255),
            (60, 140): (255, 255, 0),
        }
        for point, color in samples.items():
            actual = result.getpixel(point)
            self.assertLess(sum(abs(a - b) for a, b in zip(actual, color)), 80, (point, actual, color))

    def test_assess_visibility_categories(self) -> None:
        pattern = Image.new("L", (100, 60), 0)
        draw = ImageDraw.Draw(pattern)
        for x in range(4, 96, 8):
            draw.rectangle((x, 8, x + 3, 52), fill=240)
        self.assertEqual(assess_region_visibility(pattern)["visibility"], "visible")
        self.assertEqual(assess_region_visibility(Image.new("L", (60, 40), 0))["visibility"], "occluded")
        self.assertEqual(assess_region_visibility(Image.new("L", (60, 40), 250))["visibility"], "glare")
        self.assertEqual(assess_region_visibility(pattern.filter(ImageFilter.GaussianBlur(14)))["visibility"], "blurred")

    def test_build_assessment_rejects_evidence_and_marks_occlusion_unknown(self) -> None:
        frame = Image.new("RGB", (2560, 1080), "white")
        draw = ImageDraw.Draw(frame)
        draw.rectangle((1088, 864, 1472, 972), fill="black")
        # Leave a small sliver of HUD detail visible beneath the occluding cover.
        draw.rectangle((1095, 870, 1110, 890), fill="white")
        # The upper ROI contains crisp text-like strokes and remains readable.
        for x in range(1100, 1460, 24):
            draw.rectangle((x, 125, x + 5, 195), fill="black")
        boxes = {
            "occludedHud": (0.40, 0.80, 0.60, 0.90),
            "visibleHud": (0.40, 0.10, 0.60, 0.20),
        }
        with self.assertRaises(ValueError):
            build_flexible_frame_assessment(frame, boxes, evidence_kind="estimated")
        result = build_flexible_frame_assessment(frame, boxes, evidence_kind="unknown")
        self.assertEqual(result["aspect"], "21:9")
        self.assertEqual(result["unknown_policy"], "unknown != 0")
        self.assertEqual(result["regions"]["occludedHud"]["visibility"], "occluded")
        self.assertFalse(result["regions"]["occludedHud"]["readable"])
        self.assertIn("occludedHud", result["unreadableFields"])
        self.assertTrue(result["regions"]["visibleHud"]["readable"])

    def test_offscreen_and_invalid_roi_guards(self) -> None:
        # An extreme right-edge 16:9 ROI pushed off-screen on 16:10 stays occluded, never 1px visible.
        im_16x10 = Image.new("RGB", (1280, 800), (220, 220, 220))
        res = build_flexible_frame_assessment(
            im_16x10,
            {"farRight": (0.92, 0.2, 0.99, 0.4)},
            anchor_map={"farRight": "left"},
            evidence_kind="synthetic",
        )
        self.assertEqual(res["regions"]["farRight"]["visibility"], "occluded")
        self.assertFalse(res["regions"]["farRight"]["readable"])
        self.assertIn("farRight", res["unreadableFields"])

        # Rectified mode also validates inverted/out-of-bounds ROIs and finite quad points.
        with self.assertRaises(ValueError):
            build_flexible_frame_assessment(
                im_16x10,
                {"bad": (0.8, 0.2, 0.3, 0.5)},
                quad_corners=((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)),
            )
        with self.assertRaises(ValueError):
            rectify_perspective(
                im_16x10,
                ((float("nan"), 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)),
            )


if __name__ == "__main__":
    unittest.main()
