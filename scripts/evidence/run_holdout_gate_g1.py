#!/usr/bin/env python3
"""Blind holdout inference and Gate G1 runner for Set 19 real VODs (W10-01 / CHAT-1).

Enforces:
- 100% disjointness against calibration, ocr-crops, and vods manifests BEFORE
  reading any holdout media or running inference.
- Blind predictor isolation: ground-truth `expected` / label fields are stripped before
  prediction; traversal in `file_name` is rejected prior to resolution.
- Ephemeral TemporaryDirectory frame decoding & cropping (zero artifacts persisted into
  calibration/crops directories or Git).
- Strict `unknown != 0` (missing/low confidence or upstream unknown flags stay `None`,
  never coerced to `0`), `synthetic != real`, and `candidate != verified`.
- Atomic `--predictions` + Gate G1 receipt emission via `eval_gate_g1`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
HUD_OCR_DIR = REPO_ROOT / "packages" / "hud-ocr"
for _p in (SCRIPT_DIR, HUD_OCR_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import apply_calibrated_threshold as threshold_cfg  # noqa: E402
import drive_manifest  # noqa: E402
import eval_gate_g1  # noqa: E402
import extract_hud_crops as crops  # noqa: E402
from vod_intake_collector import write_json_atomic  # noqa: E402

SPLIT = "holdout-sealed"
BLIND_METADATA_KEYS = frozenset(
    {
        "canonical_url",
        "drive_file_id",
        "duration_sec",
        "evidence_kind",
        "file_name",
        "fps",
        "height",
        "patch",
        "patch_status",
        "recorded_at",
        "ruleset_id",
        "sha256",
        "size_bytes",
        "source",
        "source_sha256",
        "source_url",
        "split",
        "storage_path",
        "url",
        "video_id",
        "vod_id",
        "width",
    }
)
LEVEL_TEXT_RE = re.compile(r"^\s*(?:(?:lvl?|level)\s*[:.]?\s*)?([1-9][0-9]*)\s*$", re.IGNORECASE)
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".webp"})


class GateG1RunnerError(ValueError):
    """Raised when holdout pre-flight, disjointness, or blind isolation fails."""


def _load_json(path: Path, label: str) -> Any:
    if not path.is_file():
        raise FileNotFoundError(f"{label} not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GateG1RunnerError(f"Failed to parse {label} ({path}): {exc}") from exc


def _reference_identity_index(doc: Any, label: str) -> tuple[set[str], set[tuple[str, str]]]:
    if not isinstance(doc, dict):
        raise GateG1RunnerError(f"{label} must be a JSON object.")
    if doc.get("evidence_kind") != "real":
        raise eval_gate_g1.PolicyViolationError(
            f"Reference manifest {label} must use evidence_kind='real', got {doc.get('evidence_kind')!r}."
        )
    if "entries" not in doc and "vod_assignments" not in doc:
        raise GateG1RunnerError(f"{label} must contain an 'entries' or 'vod_assignments' list.")
    hashes: set[str] = set()
    aliases: set[tuple[str, str]] = set()
    for field in ("entries", "vod_assignments"):
        if field not in doc:
            continue
        rows = doc.get(field)
        if not isinstance(rows, list):
            raise GateG1RunnerError(f"{label} field '{field}' must be a list.")
        for row in rows:
            if not isinstance(row, dict):
                raise GateG1RunnerError(f"{label} field '{field}' contains a non-object row.")
            if row.get("evidence_kind") not in (None, "real"):
                raise eval_gate_g1.PolicyViolationError(
                    f"Reference row in {label} must use evidence_kind='real', got {row.get('evidence_kind')!r}."
                )
            aliases.update(crops.vod_aliases(row))
            for key in ("sha256", "source_sha256"):
                val = row.get(key)
                if isinstance(val, str) and val.strip():
                    hashes.add(val.strip().lower())
    return hashes, aliases


def _extract_holdout_rows(holdout_doc: Any) -> list[dict[str, Any]]:
    if isinstance(holdout_doc, dict):
        if holdout_doc.get("evidence_kind") != "real":
            raise eval_gate_g1.PolicyViolationError(
                f"Holdout manifest rejects non-real evidence_kind={holdout_doc.get('evidence_kind')!r}."
            )
        if holdout_doc.get("split") != SPLIT:
            raise eval_gate_g1.PolicyViolationError(
                f"Holdout manifest requires split={SPLIT!r}, got {holdout_doc.get('split')!r}."
            )
        rows = holdout_doc.get("entries")
    else:
        rows = holdout_doc
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise GateG1RunnerError("Holdout manifest must contain a list of entry objects.")
    seen_hashes: set[str] = set()
    for idx, row in enumerate(rows):
        eval_gate_g1.validate_provenance(row, required=True)
        digest = row.get("sha256")
        if not isinstance(digest, str) or eval_gate_g1.DIGEST.fullmatch(digest.strip()) is None:
            raise GateG1RunnerError(f"holdout[{idx}] requires a valid 64-char sha256.")
        norm = digest.strip().lower()
        if norm in seen_hashes:
            raise GateG1RunnerError(f"Duplicate holdout sha256: {norm}.")
        seen_hashes.add(norm)
    return rows


def verify_holdout_disjointness(
    holdout_rows: list[dict[str, Any]],
    *,
    calibration_manifest_path: Path,
    ocr_crops_manifest_path: Path,
    vods_manifest_path: Path | None = None,
) -> None:
    """Verify holdout rows have zero SHA or VOD alias overlap with calibration/crops/vods."""
    resolved_vods = (
        vods_manifest_path
        if vods_manifest_path is not None
        else (calibration_manifest_path.parent / "vods.manifest.json")
    )
    refs: list[tuple[str, Path]] = [
        ("calibration.manifest.json", calibration_manifest_path),
        ("ocr-crops.manifest.json", ocr_crops_manifest_path),
        ("vods.manifest.json", resolved_vods),
    ]

    for label, ref_path in refs:
        ref_doc = _load_json(ref_path, label)
        ref_hashes, ref_aliases = _reference_identity_index(ref_doc, label)
        for idx, row in enumerate(holdout_rows):
            sha = str(row["sha256"]).strip().lower()
            src_sha = str(row.get("source_sha256") or "").strip().lower()
            if sha in ref_hashes or (src_sha and src_sha in ref_hashes):
                raise eval_gate_g1.PolicyViolationError(
                    f"Holdout disjointness violation against {label}: holdout[{idx}] sha256={sha}."
                )
            overlap = sorted(crops.vod_aliases(row) & ref_aliases)
            if overlap:
                raise eval_gate_g1.PolicyViolationError(
                    f"Holdout disjointness violation against {label}: holdout[{idx}] alias {overlap[0]}."
                )


def _strip_blind_sample(row: dict[str, Any], *, media_dir: Path | None) -> dict[str, Any]:
    """Build a blind view from an explicit metadata allowlist and traversal-safe media path."""
    blind = {
        key: value
        for key, value in row.items()
        if key in BLIND_METADATA_KEYS and eval_gate_g1.unknown_flag_field(key) is None
    }
    blind["sha256"] = str(row["sha256"]).strip().lower()

    resolved_media: Path | None = None
    if media_dir is not None:
        base = media_dir.resolve()
        file_name = str(row.get("file_name") or "").strip()
        if not file_name:
            raise GateG1RunnerError(f"Holdout row {blind['sha256']} missing file_name for --media-dir resolution.")
        rel_path = Path(file_name)
        if rel_path.is_absolute() or ".." in rel_path.parts or rel_path.drive:
            raise GateG1RunnerError(f"Unsafe file_name path outside --media-dir: {file_name!r}")
        candidate = (base / rel_path).resolve()
        if candidate == base or not candidate.is_relative_to(base):
            raise GateG1RunnerError(f"Unsafe file_name path outside --media-dir: {file_name!r}")
        resolved_media = candidate
    elif isinstance(row.get("storage_path"), str) and row["storage_path"].strip():
        raw_storage = Path(row["storage_path"].strip())
        if ".." in raw_storage.parts:
            raise GateG1RunnerError(f"Unsafe storage_path traversal rejected: {row['storage_path']!r}")
        resolved_media = raw_storage.resolve()

    blind["resolved_media_path"] = str(resolved_media) if resolved_media is not None else None
    return blind


def _extract_ephemeral_frame(
    media_path: Path,
    work_dir: Path,
    *,
    offset_sec: float = 0.0,
) -> Path:
    if not media_path.is_file():
        raise FileNotFoundError(f"Holdout media file not found: {media_path}")
    suffix = media_path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        out_img = work_dir / f"frame{suffix}"
        shutil.copy2(media_path, out_img)
        if out_img.stat().st_size == 0:
            raise GateG1RunnerError(f"Holdout image file is empty: {media_path}")
        return out_img

    out_png = work_dir / "frame.png"
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg binary not found for holdout frame decode.")
    proc = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-v",
            "error",
            "-y",
            "-ss",
            f"{max(0.0, offset_sec):.3f}",
            "-i",
            str(media_path),
            "-frames:v",
            "1",
            str(out_png),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0 or not out_png.is_file() or out_png.stat().st_size == 0:
        detail = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(f"Failed decoding holdout frame from {media_path}: {detail}")
    return out_png


def _apply_confidence_gate(
    value: Any,
    confidence: float | int | None,
    resolution: threshold_cfg.ThresholdResolution,
    *,
    explicit_unknown: bool = False,
) -> Any:
    """Fail closed to None (`unknown`) on missing/low confidence or upstream unknown flag."""
    if explicit_unknown or value is None or confidence is None:
        return None
    if not threshold_cfg.accept_ocr_prediction(confidence, resolution):
        return None
    return value


def _parse_level_token(text: object) -> int | None:
    if not isinstance(text, str):
        return None
    match = LEVEL_TEXT_RE.fullmatch(text)
    if not match:
        return None
    return int(match.group(1))


def _valid_conf(val: object) -> float | int | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return val
    return None


def _extract_reading_confidences(reading: dict[str, Any]) -> tuple[float | int | None, float | int | None]:
    confidences = reading.get("confidences")
    if isinstance(confidences, dict):
        return _valid_conf(confidences.get("gold")), _valid_conf(confidences.get("level"))
    ocr_rows = reading.get("ocr")
    returned_level = reading.get("level")
    target_level = returned_level if isinstance(returned_level, int) and not isinstance(returned_level, bool) else None
    if isinstance(ocr_rows, list) and len(ocr_rows) >= 2:
        gold_conf = _valid_conf(ocr_rows[0].get("confidence")) if isinstance(ocr_rows[0], dict) else None
        matching_level_confs: list[float | int] = []
        candidate_level_rows: list[Any] = [ocr_rows[1]]
        if "levelRetry" in reading:
            candidate_level_rows.append(reading.get("levelRetry"))
        if isinstance(reading.get("levelAlternatives"), list):
            candidate_level_rows.extend(reading["levelAlternatives"])
        for row in candidate_level_rows:
            if not isinstance(row, dict):
                continue
            conf = _valid_conf(row.get("confidence"))
            if conf is None:
                continue
            if target_level is None:
                continue
            parsed_lvl = _parse_level_token(row.get("text"))
            if parsed_lvl == target_level:
                matching_level_confs.append(conf)
        level_conf = max(matching_level_confs) if matching_level_confs else None
        return gold_conf, level_conf
    return None, None


def _snapshot_and_verify_media(media_path: Path, work_dir: Path, expected_sha256: str) -> Path:
    """Copy holdout media into a private work_dir snapshot and verify its SHA-256 before decoding."""
    if not media_path.is_file():
        raise FileNotFoundError(f"Holdout media file not found: {media_path}")
    snapshot = work_dir / f"verified_media{media_path.suffix.lower()}"
    shutil.copyfile(media_path, snapshot)
    hasher = hashlib.sha256()
    with snapshot.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    actual_sha = hasher.hexdigest().lower()
    if actual_sha != expected_sha256.strip().lower():
        raise eval_gate_g1.PolicyViolationError(
            f"Holdout media SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}."
        )
    return snapshot


def default_ephemeral_predictor(
    blind_sample: dict[str, Any],
    resolution: threshold_cfg.ThresholdResolution,
    *,
    roi_profile: Path | None = None,
    offset_sec: float = 0.0,
    frame_extractor: Callable[[Path, Path], Path] | None = None,
    hud_reader_factory: Callable[[Path | None, int], Any] | None = None,
) -> dict[str, Any]:
    """Decode a verified holdout snapshot in an ephemeral TemporaryDirectory and run gated HUD OCR."""
    raw_media = blind_sample.get("resolved_media_path")
    if not raw_media:
        raise GateG1RunnerError(
            f"Holdout sample {blind_sample['sha256']} has no resolved media path; supply --media-dir or custom predictor."
        )
    media_path = Path(str(raw_media))

    with TemporaryDirectory(prefix="tft-g1-ephemeral-") as tmp_dir:
        work_dir = Path(tmp_dir)
        verified_media = _snapshot_and_verify_media(media_path, work_dir, blind_sample["sha256"])
        if frame_extractor is not None:
            decoded_frame = Path(frame_extractor(verified_media, work_dir / "frame.png"))
        else:
            decoded_frame = _extract_ephemeral_frame(verified_media, work_dir, offset_sec=offset_sec)

        reader = None
        image_input: Any = None
        try:
            if hud_reader_factory is not None:
                reader = hud_reader_factory(roi_profile, resolution.threshold)
                image_input = decoded_frame
            else:
                from PIL import Image  # noqa: E402
                from tft_hud_ocr import hud_ocr  # noqa: E402

                reader = hud_ocr.HudReader(profile=roi_profile, min_confidence=resolution.threshold)
                image_input = Image.open(decoded_frame)
            reading = reader.read(image_input)
        finally:
            if hud_reader_factory is None and hasattr(image_input, "close"):
                image_input.close()
            close_fn = getattr(reader, "close", None)
            if callable(close_fn):
                close_fn()

    if not isinstance(reading, dict):
        raise GateG1RunnerError("HUD reader must return a dictionary reading.")

    hud_absent = reading.get("hudDetected") is False
    gold_conf, level_conf = _extract_reading_confidences(reading)
    gold_unknown_flag = hud_absent or bool(reading.get("gold_unknown") or reading.get("hudGoldUnknown"))
    level_unknown_flag = hud_absent or bool(reading.get("level_unknown") or reading.get("hudLevelUnknown"))

    gold = _apply_confidence_gate(
        reading.get("gold"), gold_conf, resolution, explicit_unknown=gold_unknown_flag
    )
    level = _apply_confidence_gate(
        reading.get("level"), level_conf, resolution, explicit_unknown=level_unknown_flag
    )
    prediction: dict[str, Any] = {"gold": gold, "level": level}
    if gold is None:
        prediction["gold_unknown"] = True
    if level is None:
        prediction["level_unknown"] = True
    return prediction


def _build_prediction_row(
    blind_sample: dict[str, Any],
    prediction: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(prediction, dict):
        raise GateG1RunnerError(f"Predictor for {blind_sample['sha256']} must return a dict.")

    out_row: dict[str, Any] = {
        "sha256": blind_sample["sha256"],
        "split": SPLIT,
        "evidence_kind": "real",
        "prediction": dict(prediction),
    }
    if blind_sample.get("ruleset_id"):
        out_row["ruleset_id"] = blind_sample["ruleset_id"]
    if blind_sample.get("patch_status"):
        out_row["patch_status"] = blind_sample["patch_status"]
    return out_row


def run_holdout_gate_g1(
    *,
    holdout_manifest_path: Path,
    predictions_out_path: Path,
    receipt_out_path: Path,
    calibration_manifest_path: Path = drive_manifest.DEFAULT_MANIFEST_DIR / "calibration.manifest.json",
    ocr_crops_manifest_path: Path = drive_manifest.DEFAULT_MANIFEST_DIR / "ocr-crops.manifest.json",
    vods_manifest_path: Path | None = None,
    checkpoint_dir: Path | None = None,
    checkpoint_file: Path | None = None,
    threshold_config: Path | None = None,
    default_threshold: int = threshold_cfg.DEFAULT_CONFIDENCE_THRESHOLD,
    media_dir: Path | None = None,
    roi_profile: Path | None = None,
    min_samples: int = 50,
    min_accuracy: float = 0.90,
    max_unknown_coercion: float = 0.0,
    require_ruleset_isolation: bool = False,
    predictor: Callable[[dict[str, Any], threshold_cfg.ThresholdResolution], dict[str, Any]] | None = None,
    offset_sec: float = 0.0,
) -> dict[str, Any]:
    """Run blind holdout predictions, write predictions JSON, and emit Gate G1 receipt."""
    protected_inputs = {
        holdout_manifest_path.resolve(),
        calibration_manifest_path.resolve(),
        ocr_crops_manifest_path.resolve(),
    }
    resolved_vods = vods_manifest_path or (calibration_manifest_path.parent / "vods.manifest.json")
    protected_inputs.add(resolved_vods.resolve())
    effective_threshold_config = threshold_config
    if (
        checkpoint_dir is None
        and checkpoint_file is None
        and effective_threshold_config is None
        and threshold_cfg.DEFAULT_THRESHOLD_CONFIG_PATH.is_file()
    ):
        effective_threshold_config = threshold_cfg.DEFAULT_THRESHOLD_CONFIG_PATH
    if effective_threshold_config is not None:
        protected_inputs.add(effective_threshold_config.resolve())
    pred_resolved = predictions_out_path.resolve()
    receipt_resolved = receipt_out_path.resolve()
    if pred_resolved == receipt_resolved or pred_resolved in protected_inputs or receipt_resolved in protected_inputs:
        raise ValueError("--predictions and --output must be distinct and separate from manifest inputs.")

    holdout_doc = _load_json(holdout_manifest_path, "holdout manifest")
    holdout_rows = _extract_holdout_rows(holdout_doc)
    verify_holdout_disjointness(
        holdout_rows,
        calibration_manifest_path=calibration_manifest_path,
        ocr_crops_manifest_path=ocr_crops_manifest_path,
        vods_manifest_path=vods_manifest_path,
    )

    resolution = threshold_cfg.load_set19_confidence_threshold(
        checkpoint_dir=checkpoint_dir,
        checkpoint_file=checkpoint_file,
        threshold_config=effective_threshold_config,
        default_threshold=default_threshold,
    )
    if effective_threshold_config is not None and resolution.source != "threshold_config":
        raise ValueError(
            f"threshold config {effective_threshold_config} rejected: {resolution.fallback_reason}"
        )

    predict_fn = predictor or (
        lambda sample, res: default_ephemeral_predictor(
            sample,
            res,
            roi_profile=roi_profile,
            offset_sec=offset_sec,
        )
    )

    prediction_rows: list[dict[str, Any]] = []
    for raw_row in holdout_rows:
        blind = _strip_blind_sample(raw_row, media_dir=media_dir)
        pred = predict_fn(blind, resolution)
        prediction_rows.append(_build_prediction_row(blind, pred))

    predictions_doc = {
        "schema": "tft.evidence.gate-g1.predictions.v1",
        "split": SPLIT,
        "evidence_kind": "real",
        "threshold_used": resolution.threshold,
        "threshold_source": resolution.source,
        "predictions": prediction_rows,
    }
    predictions_out_path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(predictions_out_path, predictions_doc)

    try:
        receipt = eval_gate_g1.evaluate(
            holdout_manifest_path,
            predictions_out_path,
            min_accuracy=min_accuracy,
            max_unknown_coercion=max_unknown_coercion,
            min_samples=min_samples,
            require_ruleset_isolation=require_ruleset_isolation,
        )
    except (OSError, ValueError) as exc:
        receipt = {
            "gate": "G1",
            "decision": "FAIL",
            "order1_a06_a10_unwired": True,
            "error": str(exc),
        }
        if isinstance(exc, eval_gate_g1.UnknownCoercionError):
            receipt["unknown_coercion"] = exc.count
            receipt["max_unknown_coercion"] = max_unknown_coercion

    receipt_out_path.parent.mkdir(parents=True, exist_ok=True)
    eval_gate_g1.write_receipt(receipt_out_path, receipt)
    return receipt


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout-manifest", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--calibration-manifest",
        type=Path,
        default=drive_manifest.DEFAULT_MANIFEST_DIR / "calibration.manifest.json",
    )
    parser.add_argument(
        "--ocr-crops-manifest",
        type=Path,
        default=drive_manifest.DEFAULT_MANIFEST_DIR / "ocr-crops.manifest.json",
    )
    parser.add_argument("--vods-manifest", type=Path)
    parser.add_argument("--checkpoint-dir", type=Path)
    parser.add_argument("--checkpoint-file", type=Path)
    parser.add_argument("--threshold-config", type=Path)
    parser.add_argument(
        "--default-threshold",
        type=int,
        default=threshold_cfg.DEFAULT_CONFIDENCE_THRESHOLD,
    )
    parser.add_argument("--media-dir", type=Path)
    parser.add_argument("--roi-profile", type=Path)
    parser.add_argument("--offset-sec", type=float, default=0.0)
    parser.add_argument("--min-samples", type=int, default=50)
    parser.add_argument("--min-accuracy", type=float, default=0.90)
    parser.add_argument("--max-unknown-coercion", type=float, default=0.0)
    parser.add_argument("--require-ruleset-isolation", action="store_true")
    parser.add_argument("--strict-pass", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        receipt = run_holdout_gate_g1(
            holdout_manifest_path=args.holdout_manifest,
            predictions_out_path=args.predictions,
            receipt_out_path=args.output,
            calibration_manifest_path=args.calibration_manifest,
            ocr_crops_manifest_path=args.ocr_crops_manifest,
            vods_manifest_path=args.vods_manifest,
            checkpoint_dir=args.checkpoint_dir,
            checkpoint_file=args.checkpoint_file,
            threshold_config=args.threshold_config,
            default_threshold=args.default_threshold,
            media_dir=args.media_dir,
            roi_profile=args.roi_profile,
            min_samples=args.min_samples,
            min_accuracy=args.min_accuracy,
            max_unknown_coercion=args.max_unknown_coercion,
            require_ruleset_isolation=args.require_ruleset_isolation,
            offset_sec=args.offset_sec,
        )
    except (FileNotFoundError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(receipt, indent=2))
    if args.strict_pass:
        return int(receipt["decision"] != "PASS")
    return int(receipt["decision"] == "FAIL")


if __name__ == "__main__":
    raise SystemExit(main())
