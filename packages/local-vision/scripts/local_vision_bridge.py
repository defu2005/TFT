#!/usr/bin/env python3
"""Persistent zero-Tesseract JSONL stdio bridge for Node.js Coach and Windows Coach."""

from __future__ import annotations

import argparse
import base64
import binascii
import io
import json
import math
from pathlib import Path
import sys
from typing import Any
from PIL import Image, UnidentifiedImageError

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import DigitTemplateModel, LocalHudVisionReader  # noqa: E402
from tft_local_vision.dirty_region import DirtyRegionTracker  # noqa: E402
from tft_local_vision.icon_matcher import IconIndex  # noqa: E402
from tft_local_vision.pipeline import LocalVisionPipeline, VALID_EVIDENCE_KINDS, to_hud_snapshot  # noqa: E402


def _load_rgb_from_request(req: dict[str, Any]) -> Image.Image:
    if "image_path" in req and req["image_path"] is not None:
        raw_path = req["image_path"]
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("image_path must be a non-empty string")
        img_path = Path(raw_path)
        if not img_path.is_file():
            raise FileNotFoundError(f"image_path does not exist: {img_path}")
        with Image.open(img_path) as im:
            return im.convert("RGB")

    if "image_base64" in req and req["image_base64"] is not None:
        raw_b64 = req["image_base64"]
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            raise ValueError("image_base64 must be a non-empty string")
        encoded = raw_b64.strip()
        if encoded.startswith("data:") and "," in encoded:
            encoded = encoded.split(",", 1)[1]
        raw_bytes = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(raw_bytes)) as im:
            return im.convert("RGB")

    raise ValueError("Request must include either 'image_path' or 'image_base64'")


def process_request_line(raw_line: str, pipeline: LocalVisionPipeline) -> dict[str, Any]:
    """Process a single JSON request line without letting malformed inputs crash the worker."""
    try:
        req = json.loads(raw_line)
    except json.JSONDecodeError as exc:
        return {"ok": False, "id": None, "error": f"Invalid JSON: {exc.msg}"}

    if not isinstance(req, dict):
        return {"ok": False, "id": None, "error": "Request must be a JSON object"}

    req_id = req.get("id")
    if req.get("reset") is True:
        pipeline.reset()
        return {"ok": True, "id": req_id, "reset": True}

    now_ms = req.get("now_ms")
    if now_ms is not None and (
        isinstance(now_ms, bool)
        or not isinstance(now_ms, (int, float))
        or (isinstance(now_ms, float) and not math.isfinite(now_ms))
    ):
        return {"ok": False, "id": req_id, "error": "now_ms must be numeric when provided"}

    try:
        im = _load_rgb_from_request(req)
        frame = pipeline.process_frame(im, now_ms=now_ms)
        snapshot = to_hud_snapshot(frame)
    except (OSError, ValueError, binascii.Error, UnidentifiedImageError) as exc:
        return {"ok": False, "id": req_id, "error": str(exc)}

    return {
        "ok": True,
        "id": req_id,
        "frame": frame,
        "snapshot": snapshot,
    }


def _build_pipeline_from_args(args: argparse.Namespace) -> LocalVisionPipeline:
    reader = (
        LocalHudVisionReader(model=DigitTemplateModel.from_file(args.model))
        if args.model is not None
        else LocalHudVisionReader()
    )
    tracker = DirtyRegionTracker(threshold=args.dirty_threshold, max_age_ms=args.max_age_ms)
    icon_index = IconIndex.load(args.icon_index) if args.icon_index is not None else None
    return LocalVisionPipeline(
        reader=reader,
        tracker=tracker,
        icon_index=icon_index,
        evidence_kind=args.evidence_kind,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-Tesseract JSONL stdio bridge for LocalVisionPipeline.")
    parser.add_argument("--model", type=Path, default=None)
    parser.add_argument("--icon-index", type=Path, default=None)
    parser.add_argument("--evidence-kind", choices=sorted(VALID_EVIDENCE_KINDS), default="unknown")
    parser.add_argument("--dirty-threshold", type=float, default=2.5)
    parser.add_argument("--max-age-ms", type=float, default=250.0)
    parser.add_argument("--once", type=Path, default=None)
    args = parser.parse_args(argv)

    pipeline = _build_pipeline_from_args(args)
    if args.once is not None:
        resp = process_request_line(json.dumps({"image_path": str(args.once)}), pipeline)
        print(json.dumps(resp, separators=(",", ":")), flush=True)
        return 0 if resp.get("ok") else 1

    for raw_line in sys.stdin:
        stripped = raw_line.strip()
        if not stripped:
            continue
        resp = process_request_line(stripped, pipeline)
        print(json.dumps(resp, separators=(",", ":")), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
