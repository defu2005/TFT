#!/usr/bin/env python3
"""Score real HUD crop PNGs with Tesseract against dual-pass ground truth."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import csv
import hashlib
from io import StringIO
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any

from colab_calibrate_set19 import manifest_sha256, read_join_manifest
from tft_hud_ocr.colab_budget import PolicyViolationError
from tft_hud_ocr.set19_postprocess import (
    HAS_PIL,
    Set19Lexicon,
    disambiguate_champion,
    is_empty_crop,
    postprocess_field,
    preprocess_dark_crop,
)

if HAS_PIL:
    from PIL import Image


UNKNOWN_VALUES = {"", "?", "unknown", "ambiguous", "obscured", "occluded", "unreviewed", "none", "null"}
CROP_FIELD_RE = re.compile(r"^[0-9a-f]{64}-(gold|level|stage|shop_slot_[1-5])-\d+\.png$", re.IGNORECASE)


def normalize_token(text: object) -> str:
    """Fold OCR / label text to lowercase alphanumerics for exact comparison."""
    if text is None:
        return ""
    return re.sub(r"[^a-z0-9]+", "", str(text).casefold())


def parse_ground_truth(raw: object) -> dict[str, dict[str, Any]]:
    """Extract keyed crop_sha256 -> {field, value} truth from either direct mapping or VOD doc."""
    if not isinstance(raw, dict):
        raise ValueError("Ground truth JSON must be an object.")
    mapping = raw.get("crop_ground_truth") if "crop_ground_truth" in raw else raw
    if not isinstance(mapping, dict):
        raise ValueError("Ground truth mapping must be a JSON object keyed by crop SHA-256.")
    parsed: dict[str, dict[str, Any]] = {}
    for key, entry in mapping.items():
        digest = manifest_sha256(key, "crop_sha256")
        if not isinstance(entry, dict):
            raise ValueError(f"Ground truth entry for {digest} must be an object.")
        parsed[digest] = entry
    return parsed


def is_unknown_truth(entry: dict[str, Any]) -> bool:
    """Return True when dual-pass ground truth marked the crop obscured/unknown."""
    value = entry.get("value")
    crop_status = str(entry.get("crop_status") or entry.get("status") or "").strip().casefold()
    if value is None:
        return True
    if crop_status in {"unknown", "ambiguous", "obscured", "occluded", "unreviewed"}:
        return True
    if isinstance(value, str) and value.strip().casefold() in UNKNOWN_VALUES:
        return True
    return False


def infer_field_kind(crop: dict[str, Any], truth: dict[str, Any]) -> str:
    """Determine and cross-check normalized HUD field type."""
    allowed = {"gold", "level", "stage", *(f"shop_slot_{i}" for i in range(1, 6))}
    file_name = str(crop.get("file_name") or "")
    match = CROP_FIELD_RE.fullmatch(file_name)
    file_field = match.group(1).lower() if match else None
    field = truth.get("field")
    if isinstance(field, str) and field.strip():
        norm_field = field.strip().lower()
        if norm_field not in allowed:
            raise ValueError(f"Unsupported HUD field {norm_field!r} for crop {crop.get('sha256')}")
        if file_field and norm_field != file_field:
            raise ValueError(f"Ground truth field {norm_field!r} disagrees with crop file {file_field!r}")
        return norm_field
    if file_field:
        return file_field
    raise ValueError(f"Unable to determine HUD field kind for crop {crop.get('sha256')}")


def run_tesseract_tsv(
    crop_path: Path, *, tesseract: str = "tesseract", language: str = "eng", digits: bool = False,
) -> tuple[str, int]:
    """Run Tesseract CLI on a crop PNG and return (text, clamped_confidence_0_100)."""
    command = [tesseract, str(crop_path), "stdout", "--psm", "7", "-l", language]
    if digits:
        command += ["-c", "tessedit_char_whitelist=0123456789"]
    result = subprocess.run(
        [*command, "tsv"],
        capture_output=True,
        timeout=15,
        check=True,
        env={"OMP_THREAD_LIMIT": "1", **os.environ},
    )
    words: list[tuple[int, str, float]] = []
    reader = csv.DictReader(StringIO(result.stdout.decode("utf-8", errors="replace")), delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in reader:
        text = (row.get("text") or "").strip()
        if not text:
            continue
        try:
            conf = float(row.get("conf", -1))
            left = int(row.get("left", 0))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(conf) or conf < 0:
            continue
        words.append((left, text, conf))
    if not words:
        return "", 0
    words.sort(key=lambda item: item[0])
    joined = " ".join(text for _, text, _ in words)
    min_conf = min(conf for _, _, conf in words)
    clamped = max(0, min(100, int(round(min_conf))))
    return joined, clamped


def _matches_truth(
    field_kind: str,
    ocr_text: str,
    truth_value: Any,
    *,
    confidence: int = 100,
    min_confidence: int = 0,
    is_empty: bool = False,
    checked_empty: bool = False,
    lexicon: Set19Lexicon | None = None,
) -> bool:
    if isinstance(truth_value, str) and truth_value.strip().casefold() == "empty":
        if checked_empty:
            return bool(is_empty and not ocr_text.strip())
        return ocr_text.strip() == ""
    if min_confidence > 0 and confidence < min_confidence:
        return False
    if field_kind in ("gold", "level"):
        if isinstance(truth_value, bool):
            raise ValueError(f"Boolean ground truth value is invalid for {field_kind}")
        expected_int = int(truth_value)
        if lexicon is not None or min_confidence > 0:
            res = postprocess_field(
                field_kind,
                ocr_text,
                confidence,
                min_confidence=min_confidence,
                is_empty=is_empty,
                lexicon=lexicon,
            )
            return res.status == "observed" and res.value == expected_int
        m = re.fullmatch(r"\s*(\d+)\s*", ocr_text)
        return bool(m and int(m.group(1)) == expected_int and expected_int >= 0)
    if field_kind == "stage":
        match = re.search(r"(\d+)\s*[-.:/_]\s*(\d+)", ocr_text)
        expected = re.fullmatch(r"\s*(\d+)\s*[-.]\s*(\d+)\s*", str(truth_value))
        return bool(match and expected and match.groups() == expected.groups())
    # shop_slot_N: disambiguate via Set 19 lexicon when supplied, otherwise strict alphanumeric equality.
    target = normalize_token(truth_value)
    if not target:
        return False
    if lexicon is not None:
        resolved = disambiguate_champion(ocr_text, lexicon)
        if resolved.status != "observed" or resolved.display_name is None:
            return False
        target_res = disambiguate_champion(str(truth_value), lexicon)
        if target_res.status == "observed" and target_res.champion_id is not None:
            return resolved.champion_id == target_res.champion_id
        return normalize_token(resolved.display_name) == target or normalize_token(resolved.champion_id) == target
    candidate = normalize_token(ocr_text)
    return bool(target and candidate == target)


def score_crops(
    crops_manifest: Path,
    crops_dir: Path,
    ground_truth_path: Path,
    *,
    tesseract: str = "tesseract",
    language: str = "eng",
    preprocess: bool = False,
    lexicon: Set19Lexicon | None = None,
    min_confidence: int = 0,
) -> dict[str, dict[str, Any]]:
    """Score real crop PNGs present on disk whose dual-pass truth is readable."""
    if not crops_dir.is_dir():
        raise ValueError(f"Crops directory does not exist: {crops_dir}")
    if preprocess and not HAS_PIL:
        raise RuntimeError("Pillow is required when --preprocess is enabled.")
    crops = read_join_manifest(crops_manifest, "ocr-crops")
    truth_by_sha = parse_ground_truth(json.loads(ground_truth_path.read_text(encoding="utf-8")))

    crops_root = crops_dir.resolve()
    observations: dict[str, dict[str, Any]] = {}
    dir_ctx = TemporaryDirectory() if preprocess else nullcontext(None)
    with dir_ctx as prep_dir:
        prep_root = Path(prep_dir) if prep_dir is not None else None
        for crop in crops:
            digest = crop["sha256"].lower()
            truth = truth_by_sha.get(digest)
            if truth is None:
                continue
            crop_path = (crops_root / crop["file_name"]).resolve()
            if not crop_path.is_relative_to(crops_root):
                raise PolicyViolationError(f"Crop path escapes crops directory: {crop['file_name']}")
            if is_unknown_truth(truth):
                if crop_path.is_file():
                    actual_sha = hashlib.sha256(crop_path.read_bytes()).hexdigest().lower()
                    if actual_sha != digest:
                        raise PolicyViolationError(f"Crop file SHA-256 mismatch for {crop_path}: {actual_sha} != {digest}")
                continue
            if not crop_path.is_file():
                raise FileNotFoundError(f"Missing crop PNG on disk: {crop_path}")
            actual_sha = hashlib.sha256(crop_path.read_bytes()).hexdigest().lower()
            if actual_sha != digest:
                raise PolicyViolationError(f"Crop file SHA-256 mismatch for {crop_path}: {actual_sha} != {digest}")

            field_kind = infer_field_kind(crop, truth)
            digits = field_kind in ("gold", "level")
            ocr_target_path = crop_path
            crop_is_empty = False
            if preprocess and prep_root is not None:
                with Image.open(crop_path) as im:
                    im.load()
                    if field_kind.startswith("shop_slot_"):
                        crop_is_empty = is_empty_crop(im)
                    if not crop_is_empty:
                        prepped = preprocess_dark_crop(im, field_kind)
                        ocr_target_path = prep_root / Path(crop["file_name"]).name
                        prepped.save(ocr_target_path, format="PNG")
            if crop_is_empty:
                ocr_text, confidence = "", 0
            else:
                ocr_text, confidence = run_tesseract_tsv(
                    ocr_target_path, tesseract=tesseract, language=language, digits=digits,
                )
            observations[digest] = {
                "confidence": confidence,
                "correct": bool(
                    _matches_truth(
                        field_kind,
                        ocr_text,
                        truth.get("value"),
                        confidence=confidence,
                        min_confidence=min_confidence,
                        is_empty=crop_is_empty,
                        checked_empty=bool(preprocess and field_kind.startswith("shop_slot_")),
                        lexicon=lexicon,
                    )
                ),
            }
    return observations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crops-manifest", type=Path, required=True, help="Real OCR crops manifest JSON")
    parser.add_argument("--crops-dir", type=Path, required=True, help="Directory holding crop PNGs")
    parser.add_argument("--ground-truth", type=Path, required=True, help="Dual-pass ground-truth JSON")
    parser.add_argument("--out-observations", type=Path, required=True, help="Output observations JSON path")
    parser.add_argument("--tesseract", default="tesseract", help="Tesseract executable name/path")
    parser.add_argument("--language", default="eng", help="Tesseract language code")
    parser.add_argument("--preprocess", action="store_true", help="Upscale and binarize dark-mode HUD crops before OCR")
    parser.add_argument("--lexicon", type=Path, default=None, help="Set 19 champion lexicon JSON for shop disambiguation")
    parser.add_argument("--min-confidence", type=int, default=0, help="Minimum confidence gate for exact prediction matching")
    args = parser.parse_args(argv)

    try:
        lexicon = Set19Lexicon.load(args.lexicon) if args.lexicon is not None else None
        observations = score_crops(
            args.crops_manifest,
            args.crops_dir,
            args.ground_truth,
            tesseract=args.tesseract,
            language=args.language,
            preprocess=args.preprocess,
            lexicon=lexicon,
            min_confidence=args.min_confidence,
        )
        if not observations:
            raise PolicyViolationError("No readable ground-truth crop observations could be scored.")
        args.out_observations.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.out_observations.parent) as tmp_dir:
            temp_path = Path(tmp_dir) / args.out_observations.name
            temp_path.write_text(json.dumps(observations, indent=2) + "\n", encoding="utf-8")
            temp_path.replace(args.out_observations)
    except (OSError, ValueError, PolicyViolationError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    correct_count = sum(1 for row in observations.values() if row["correct"])
    print(f"Scored {len(observations)} crops ({correct_count} correct) -> {args.out_observations}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
