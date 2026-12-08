"""Pillow-only helpers for projecting and assessing TFT HUD regions."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from PIL import Image


VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})
ROI = tuple[float, float, float, float]
_ANCHORS = frozenset({"bottom_center", "top_center", "left", "right"})


def _validate_size(width: int, height: int) -> None:
    if not isinstance(width, int) or isinstance(width, bool) or width <= 0:
        raise ValueError("width must be a positive integer")
    if not isinstance(height, int) or isinstance(height, bool) or height <= 0:
        raise ValueError("height must be a positive integer")


def infer_aspect_profile(width: int, height: int) -> str:
    """Classify a frame using its width-to-height ratio."""
    _validate_size(width, height)
    ratio = width / height
    if abs(ratio - (16.0 / 9.0)) <= 0.035:
        return "16:9"
    if abs(ratio - (16.0 / 10.0)) <= 0.035:
        return "16:10"
    if 2.30 <= ratio <= 2.40:
        return "21:9"
    return "other"


def _validate_roi(roi: Sequence[float], name: str = "ROI") -> ROI:
    if len(roi) != 4:
        raise ValueError(f"{name} must contain four coordinates")
    x1, y1, x2, y2 = (float(value) for value in roi)
    if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
        raise ValueError(f"{name} coordinates must be finite")
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        raise ValueError(f"{name} must lie within [0, 1] with positive width and height")
    return (x1, y1, x2, y2)


def _clamp_interval(start: float, end: float) -> tuple[float, float]:
    """Clamp an interval to [0, 1] without fabricating a sliver on empty overlap."""
    clamped_start = max(0.0, min(1.0, start))
    clamped_end = max(0.0, min(1.0, end))
    if clamped_end < clamped_start:
        return (clamped_start, clamped_start)
    return (clamped_start, clamped_end)


def project_roi_for_aspect(
    roi_16x9: tuple[float, float, float, float],
    width: int,
    height: int,
    anchor: str = "bottom_center",
) -> tuple[float, float, float, float]:
    """Project a normalized 16:9 ROI into a height-anchored target frame.

    Center anchors place the canonical 16:9 canvas in the middle of an
    ultrawide frame. Left and right anchors align that same canvas with the
    corresponding frame edge; this keeps edge HUDs from drifting into flanks.
    Returns zero-width/height bounds when an edge ROI falls outside the viewport.
    """
    _validate_size(width, height)
    if anchor not in _ANCHORS:
        raise ValueError(f"unsupported anchor: {anchor!r}")
    x1, y1, x2, y2 = _validate_roi(roi_16x9, "roi_16x9")

    canonical_width = height * (16.0 / 9.0)
    scale = canonical_width / width
    if anchor in {"bottom_center", "top_center"}:
        projected_x1 = 0.5 + (x1 - 0.5) * scale
        projected_x2 = 0.5 + (x2 - 0.5) * scale
    elif anchor == "left":
        projected_x1, projected_x2 = x1 * scale, x2 * scale
    else:
        projected_x1 = 1.0 - (1.0 - x1) * scale
        projected_x2 = 1.0 - (1.0 - x2) * scale
    projected_x1, projected_x2 = _clamp_interval(projected_x1, projected_x2)
    projected_y1, projected_y2 = _clamp_interval(y1, y2)
    return (projected_x1, projected_y1, projected_x2, projected_y2)


def solve_perspective_coeffs(
    src_quad: Sequence[tuple[float, float]],
    dst_quad: Sequence[tuple[float, float]],
) -> tuple[float, ...]:
    """Solve Pillow perspective coefficients mapping destination to source.

    Pillow's PERSPECTIVE transform samples the input at source coordinates
    `(X, Y)` for each output/destination pixel `(x, y)`. Thus `dst_quad`
    contains output points and `src_quad` contains their corresponding input
    points, with `X=(a*x+b*y+c)/(g*x+h*y+1)` and
    `Y=(d*x+e*y+f)/(g*x+h*y+1)`.
    """
    if len(src_quad) != 4 or len(dst_quad) != 4:
        raise ValueError("source and destination quads must each contain four points")

    matrix: list[list[float]] = []
    rhs: list[float] = []
    for (source_x, source_y), (dest_x, dest_y) in zip(src_quad, dst_quad):
        x, y, X, Y = map(float, (dest_x, dest_y, source_x, source_y))
        if not all(math.isfinite(value) for value in (x, y, X, Y)):
            raise ValueError("quad coordinates must be finite")
        matrix.append([x, y, 1.0, 0.0, 0.0, 0.0, -X * x, -X * y])
        rhs.append(X)
        matrix.append([0.0, 0.0, 0.0, x, y, 1.0, -Y * x, -Y * y])
        rhs.append(Y)

    # Gaussian elimination with partial pivoting.
    for column in range(8):
        pivot = max(range(column, 8), key=lambda row: abs(matrix[row][column]))
        if abs(matrix[pivot][column]) < 1e-12:
            raise ValueError("quad mapping is singular")
        if pivot != column:
            matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
            rhs[column], rhs[pivot] = rhs[pivot], rhs[column]
        divisor = matrix[column][column]
        for j in range(column, 8):
            matrix[column][j] /= divisor
        rhs[column] /= divisor
        for row in range(8):
            if row == column:
                continue
            factor = matrix[row][column]
            if factor == 0.0:
                continue
            for j in range(column, 8):
                matrix[row][j] -= factor * matrix[column][j]
            rhs[row] -= factor * rhs[column]
    return tuple(rhs)


def rectify_perspective(
    im: Image.Image,
    quad_corners: Sequence[tuple[float, float]],
    target_size: tuple[int, int] = (1280, 720),
) -> Image.Image:
    """Warp a source quadrilateral into a canonical 16:9 target image."""
    if len(quad_corners) != 4:
        raise ValueError("quad_corners must contain top-left, top-right, bottom-right, bottom-left")
    target_width, target_height = target_size
    _validate_size(target_width, target_height)
    output_quad = (
        (0.0, 0.0),
        (float(target_width - 1), 0.0),
        (float(target_width - 1), float(target_height - 1)),
        (0.0, float(target_height - 1)),
    )
    coeffs = solve_perspective_coeffs(quad_corners, output_quad)
    return im.transform(
        target_size,
        Image.Transform.PERSPECTIVE,
        coeffs,
        resample=Image.Resampling.BICUBIC,
    )


def assess_region_visibility(
    crop: Image.Image,
    *,
    dark_threshold: float = 18.0,
    glare_threshold: float = 242.0,
    blur_threshold: float = 4.5,
) -> dict[str, Any]:
    """Estimate whether a crop is visible using luma and local gradients."""
    gray = crop.convert("L")
    pixels = list(gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata())
    if not pixels:
        mean_luma = sharpness = dynamic_range = 0.0
    else:
        mean_luma = sum(pixels) / len(pixels)
        dynamic_range = float(max(pixels) - min(pixels))
        width, height = gray.size
        gradients: list[int] = []
        for y in range(height):
            row = y * width
            for x in range(width):
                index = row + x
                if x + 1 < width:
                    gradients.append(abs(pixels[index] - pixels[index + 1]))
                if y + 1 < height:
                    gradients.append(abs(pixels[index] - pixels[index + width]))
        sharpness = sum(gradients) / len(gradients) if gradients else 0.0

    if mean_luma <= dark_threshold:
        visibility = "occluded"
    elif mean_luma >= glare_threshold:
        visibility = "glare"
    elif dynamic_range < 4.0:
        visibility = "occluded"
    elif sharpness < blur_threshold:
        visibility = "blurred"
    else:
        visibility = "visible"
    quality = {
        "visible": 1.0,
        "blurred": 0.35,
        "glare": 0.15,
        "occluded": 0.0,
    }[visibility]
    return {
        "visibility": visibility,
        "visible": visibility == "visible",
        "quality_score": quality,
        "mean_luma": float(mean_luma),
        "sharpness": float(sharpness),
    }


def _pixel_box(roi: ROI, size: tuple[int, int]) -> tuple[int, int, int, int]:
    width, height = size
    x1 = max(0, min(width - 1, round(roi[0] * width)))
    y1 = max(0, min(height - 1, round(roi[1] * height)))
    x2 = max(x1 + 1, min(width, round(roi[2] * width)))
    y2 = max(y1 + 1, min(height, round(roi[3] * height)))
    return (x1, y1, x2, y2)


def build_flexible_frame_assessment(
    im: Image.Image,
    boxes: Mapping[str, tuple[float, float, float, float]],
    *,
    quad_corners: Sequence[tuple[float, float]] | None = None,
    anchor_map: Mapping[str, str] | None = None,
    evidence_kind: str = "unknown",
) -> dict[str, Any]:
    """Assess named HUD regions and preserve explicit unknown evidence state."""
    if evidence_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"invalid evidence_kind: {evidence_kind!r}")
    if quad_corners is not None:
        frame = rectify_perspective(im, quad_corners)
        aspect = "16:9"
        rectified = True
    else:
        frame = im
        aspect = infer_aspect_profile(*im.size)
        rectified = False

    projected_boxes: dict[str, ROI] = {}
    regions: dict[str, dict[str, Any]] = {}
    unreadable_fields: list[str] = []
    for name, box in boxes.items():
        anchor = (anchor_map or {}).get(name, "bottom_center")
        projected = (
            _validate_roi(box, f"box[{name}]")
            if rectified
            else project_roi_for_aspect(box, *frame.size, anchor=anchor)
        )
        projected_boxes[name] = projected
        if projected[2] <= projected[0] or projected[3] <= projected[1]:
            visibility: dict[str, Any] = {
                "visibility": "occluded",
                "visible": False,
                "quality_score": 0.0,
                "mean_luma": 0.0,
                "sharpness": 0.0,
            }
        else:
            visibility = assess_region_visibility(frame.crop(_pixel_box(projected, frame.size)))
        readable = visibility["visibility"] == "visible"
        regions[name] = {**visibility, "readable": readable}
        if not readable:
            unreadable_fields.append(name)
    return {
        "aspect": aspect,
        "rectified": rectified,
        "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0",
        "projectedBoxes": projected_boxes,
        "regions": regions,
        "unreadableFields": unreadable_fields,
    }
