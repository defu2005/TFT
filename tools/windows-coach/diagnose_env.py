#!/usr/bin/env python3
"""Read-only, offline environment diagnostic CLI for TFT Windows Coach (CODEX-4)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any

TOOLS_COACH_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_COACH_DIR.parents[1]
HUD_OCR_DIR = REPO_ROOT / "packages" / "hud-ocr"
LOCAL_VISION_DIR = REPO_ROOT / "packages" / "local-vision"
LOCAL_VISION_MODEL = (
    LOCAL_VISION_DIR / "tft_local_vision" / "models" / "set19-digits-v1.json"
)
EVIDENCE_DIR = REPO_ROOT / "scripts" / "evidence"
DIAGNOSE_SCHEMA = "tft.windows_coach.diagnose_env.v1"
TARGET_RESOLUTIONS: tuple[tuple[str, tuple[int, int]], ...] = (
    ("1080p", (1920, 1080)),
    ("4K", (3840, 2160)),
)


def _with_tools_path(tools_dir: Path | None) -> str:
    current = os.environ.get("PATH", "")
    if tools_dir is None:
        return current
    return f"{tools_dir}{os.pathsep}{current}" if current else str(tools_dir)


def check_media_tools(
    *,
    tools_dir: Path | None = None,
    probe_ffv1: bool = True,
    runner=subprocess.run,
) -> dict[str, Any]:
    """Check FFmpeg/FFprobe availability and ephemeral FFV1 encode/probe readiness."""
    search_path = _with_tools_path(tools_dir)
    ffmpeg_bin = shutil.which("ffmpeg", path=search_path)
    ffprobe_bin = shutil.which("ffprobe", path=search_path)
    missing = [
        name
        for name, resolved in (("ffmpeg", ffmpeg_bin), ("ffprobe", ffprobe_bin))
        if not resolved
    ]
    if missing:
        return {
            "status": "missing",
            "ffmpeg_path": ffmpeg_bin,
            "ffprobe_path": ffprobe_bin,
            "ffv1_ready": False,
            "codec_detected": None,
            "detail": f"Missing media tool(s): {', '.join(missing)}",
        }
    if not probe_ffv1:
        return {
            "status": "ok",
            "ffmpeg_path": ffmpeg_bin,
            "ffprobe_path": ffprobe_bin,
            "ffv1_ready": None,
            "codec_detected": None,
            "detail": "FFV1 probe skipped by flag.",
        }

    assert ffmpeg_bin is not None and ffprobe_bin is not None
    try:
        with TemporaryDirectory(prefix="tft-diagnose-ffv1-") as tmp_dir:
            probe_file = Path(tmp_dir) / "probe.mkv"
            enc = runner(
                [
                    ffmpeg_bin,
                    "-hide_banner",
                    "-v",
                    "error",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=s=16x16:d=0.04",
                    "-frames:v",
                    "1",
                    "-c:v",
                    "ffv1",
                    str(probe_file),
                ],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if enc.returncode != 0 or not probe_file.is_file():
                detail = (enc.stderr or enc.stdout or f"ffmpeg exit {enc.returncode}").strip()
                return {
                    "status": "error",
                    "ffmpeg_path": ffmpeg_bin,
                    "ffprobe_path": ffprobe_bin,
                    "ffv1_ready": False,
                    "codec_detected": None,
                    "detail": f"FFV1 encode probe failed: {detail}",
                }
            dec = runner(
                [
                    ffprobe_bin,
                    "-hide_banner",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=codec_name",
                    "-of",
                    "default=nw=1:nk=1",
                    str(probe_file),
                ],
                capture_output=True,
                text=True,
                timeout=20,
            )
            dec_stdout = (dec.stdout or "").strip()
            codec = dec_stdout.splitlines()[0].strip().lower() if dec_stdout else None
            if dec.returncode != 0 or codec != "ffv1":
                detail = (dec.stderr or f"detected codec={codec!r}").strip()
                return {
                    "status": "error",
                    "ffmpeg_path": ffmpeg_bin,
                    "ffprobe_path": ffprobe_bin,
                    "ffv1_ready": False,
                    "codec_detected": codec,
                    "detail": f"FFprobe verification failed: {detail}",
                }
            return {
                "status": "ok",
                "ffmpeg_path": ffmpeg_bin,
                "ffprobe_path": ffprobe_bin,
                "ffv1_ready": True,
                "codec_detected": codec,
                "detail": None,
            }
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "status": "error",
            "ffmpeg_path": ffmpeg_bin,
            "ffprobe_path": ffprobe_bin,
            "ffv1_ready": False,
            "codec_detected": None,
            "detail": str(exc),
        }


def check_single_instance_lock(store_probe_dir: Path | None = None) -> dict[str, Any]:
    """Verify SingleInstanceLock acquire, contention rejection, and clean release."""
    if str(TOOLS_COACH_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_COACH_DIR))
    try:
        from operator_ui import SingleInstanceLock
    except (ImportError, OSError) as exc:
        return {
            "status": "error",
            "acquired": False,
            "duplicate_blocked": False,
            "released_cleanly": False,
            "detail": f"Unable to import SingleInstanceLock: {exc}",
        }

    def _run_probe(target: Path, *, owns_probe_store: bool) -> dict[str, Any]:
        primary = SingleInstanceLock(target)
        contender = SingleInstanceLock(target)
        acquired = False
        duplicate_blocked = False
        reacquired = False
        try:
            acquired = bool(primary.acquire())
            if acquired:
                duplicate_blocked = not bool(contender.acquire())
        finally:
            contender.release()
            primary.release()
        if acquired:
            # Re-acquire after release to prove zero stale mutex/lock handle leaks.
            recheck = SingleInstanceLock(target)
            try:
                reacquired = bool(recheck.acquire())
            finally:
                recheck.release()
                if owns_probe_store and os.name != "nt" and reacquired:
                    recheck.lock_path.unlink(missing_ok=True)
        ok = acquired and duplicate_blocked and reacquired
        return {
            "status": "ok" if ok else "error",
            "acquired": acquired,
            "duplicate_blocked": duplicate_blocked,
            "released_cleanly": reacquired,
            "mutex_name": primary.mutex_name,
            "detail": None if ok else "SingleInstanceLock probe did not satisfy acquire/block/release invariants.",
        }

    try:
        if store_probe_dir is not None:
            return _run_probe(store_probe_dir, owns_probe_store=False)
        with TemporaryDirectory(prefix="tft-diagnose-lock-") as tmp_dir:
            return _run_probe(Path(tmp_dir) / "probe-store", owns_probe_store=True)
    except OSError as exc:
        return {
            "status": "error",
            "acquired": False,
            "duplicate_blocked": False,
            "released_cleanly": False,
            "detail": str(exc),
        }


def _boxes_bounded_non_overlapping(
    profile: dict[str, Any],
    pixel_box_fn,
    size: tuple[int, int],
) -> tuple[bool, dict[str, Any], str | None]:
    width, height = size
    vx1, vy1, vx2, vy2 = pixel_box_fn(profile["viewport"], size)
    if not (0 <= vx1 < vx2 <= width and 0 <= vy1 < vy2 <= height):
        return False, {}, f"viewport out of {width}x{height} bounds: {(vx1, vy1, vx2, vy2)}"
    vp_size = (vx2 - vx1, vy2 - vy1)
    vp_w, vp_h = vp_size

    boxes_to_check: list[tuple[str, Any]] = [
        ("gold", profile["gold"]),
        ("level", profile["level"]),
    ]
    for idx, box in enumerate(profile["shop"], start=1):
        boxes_to_check.append((f"shop_{idx}", box))
    if profile.get("shop_price") is not None:
        for idx, box in enumerate(profile["shop_price"], start=1):
            boxes_to_check.append((f"shop_price_{idx}", box))

    rendered: dict[str, list[int]] = {"viewport": [vx1, vy1, vx2, vy2]}
    for name, norm_box in boxes_to_check:
        x1, y1, x2, y2 = pixel_box_fn(norm_box, vp_size)
        if not (0 <= x1 < x2 <= vp_w and 0 <= y1 < y2 <= vp_h):
            return False, {}, f"{name} out of {vp_w}x{vp_h} viewport bounds: {(x1, y1, x2, y2)}"
        rendered[name] = [x1, y1, x2, y2]

    shop_boxes = [rendered[f"shop_{idx}"] for idx in range(1, len(profile["shop"]) + 1)]
    for idx in range(len(shop_boxes) - 1):
        if shop_boxes[idx][2] > shop_boxes[idx + 1][0]:
            return (
                False,
                {},
                f"shop_{idx + 1} overlaps shop_{idx + 2} at {width}x{height}",
            )
    lx1, ly1, lx2, ly2 = rendered["level"]
    gx1, gy1, gx2, gy2 = rendered["gold"]
    if lx1 < gx2 and lx2 > gx1 and ly1 < gy2 and ly2 > gy1:
        return (
            False,
            {},
            f"level overlaps gold at {width}x{height}",
        )
    return (
        True,
        {
            "size": [width, height],
            "gold": rendered["gold"],
            "level": rendered["level"],
            "shop_slots": len(shop_boxes),
            "shop_price_slots": len(profile["shop_price"]) if profile.get("shop_price") is not None else 0,
        },
        None,
    )


def check_roi_profiles(roi_profile_path: Path | None = None) -> dict[str, Any]:
    """Verify HUD OCR ROI profile loading and bounded scaling across 1080p and 4K."""
    if not HUD_OCR_DIR.is_dir():
        return {
            "status": "error",
            "profile_source": str(roi_profile_path) if roi_profile_path else "desktop_default",
            "resolutions": {},
            "detail": f"packages/hud-ocr directory not found at {HUD_OCR_DIR}",
        }
    if str(HUD_OCR_DIR) not in sys.path:
        sys.path.insert(0, str(HUD_OCR_DIR))
    try:
        from tft_hud_ocr import hud_ocr
    except ImportError as exc:
        return {
            "status": "error",
            "profile_source": str(roi_profile_path) if roi_profile_path else "desktop_default",
            "resolutions": {},
            "detail": f"Unable to import tft_hud_ocr.hud_ocr: {exc}",
        }

    try:
        profile = hud_ocr.load_profile(roi_profile_path)
        raw_labels = profile.get("level_labels")
        if (
            not isinstance(raw_labels, list)
            or not raw_labels
            or not all(isinstance(label, str) and label.strip() for label in raw_labels)
        ):
            raise ValueError("HUD profile requires non-empty string list 'level_labels'")
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return {
            "status": "error",
            "profile_source": str(roi_profile_path) if roi_profile_path else "desktop_default",
            "resolutions": {},
            "detail": f"ROI profile load failed: {exc}",
        }

    resolutions: dict[str, Any] = {}
    for label, size in TARGET_RESOLUTIONS:
        ok, summary, err = _boxes_bounded_non_overlapping(profile, hud_ocr.pixel_box, size)
        if not ok:
            return {
                "status": "error",
                "profile_source": str(roi_profile_path) if roi_profile_path else "desktop_default",
                "resolutions": resolutions,
                "detail": err,
            }
        resolutions[label] = summary

    return {
        "status": "ok",
        "profile_source": str(roi_profile_path) if roi_profile_path else "desktop_default",
        "level_labels": list(raw_labels),
        "resolutions": resolutions,
        "detail": None,
    }


def check_contract_invariants() -> dict[str, Any]:
    """Verify unknown != 0 and synthetic != real invariants without mutating state."""
    unknown_nonzero = False
    synthetic_real_separated = False
    details: list[str] = []

    if str(HUD_OCR_DIR) not in sys.path:
        sys.path.insert(0, str(HUD_OCR_DIR))
    try:
        import apply_calibrated_threshold as threshold_cfg
    except ImportError as exc:
        return {
            "status": "error",
            "unknown_nonzero": False,
            "synthetic_real_separated": False,
            "gate_g1_checked": False,
            "detail": f"Unable to import apply_calibrated_threshold: {exc}",
        }

    null_thresh, null_reason, _ = threshold_cfg.validate_checkpoint_payload(
        {"metrics": {"total_entries": 10, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": None}}
    )
    zero_thresh, zero_reason, _ = threshold_cfg.validate_checkpoint_payload(
        {"metrics": {"total_entries": 10, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": 0}}
    )
    syn_thresh, syn_reason, _ = threshold_cfg.validate_checkpoint_payload(
        {"evidence_kind": "synthetic", "metrics": {"total_entries": 10, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": 75}}
    )
    unknown_nonzero = (
        null_thresh is None
        and null_reason == "null_threshold"
        and zero_thresh is None
        and zero_reason == "zero_threshold_rejected"
    )
    if not unknown_nonzero:
        details.append("threshold validation coerced null or zero threshold")

    synthetic_real_separated = syn_thresh is None and syn_reason == "synthetic_or_non_real_rejected"
    if not synthetic_real_separated:
        details.append("threshold validation accepted synthetic evidence_kind")

    gate_g1_checked = False
    if EVIDENCE_DIR.is_dir():
        if str(EVIDENCE_DIR) not in sys.path:
            sys.path.insert(0, str(EVIDENCE_DIR))
        try:
            import eval_gate_g1

            gate_g1_checked = True
            for field, bad_val in (("split", "calibration"), ("evidence_kind", "synthetic")):
                try:
                    eval_gate_g1.validate_provenance({"split": "holdout-sealed", "evidence_kind": "real", field: bad_val}, required=True)
                    synthetic_real_separated = False
                    details.append(f"eval_gate_g1 accepted {field}={bad_val!r}")
                except eval_gate_g1.PolicyViolationError:
                    pass
        except ImportError as exc:
            synthetic_real_separated = False
            details.append(f"Unable to import eval_gate_g1: {exc}")

    ok = unknown_nonzero and synthetic_real_separated
    return {
        "status": "ok" if ok else "error",
        "unknown_nonzero": unknown_nonzero,
        "synthetic_real_separated": synthetic_real_separated,
        "gate_g1_checked": gate_g1_checked,
        "detail": None if ok else "; ".join(details),
    }


def check_local_vision_ready() -> dict[str, Any]:
    """Verify the shipped local-vision model and zero-Tesseract blank-frame path."""
    if not LOCAL_VISION_DIR.is_dir():
        return {
            "status": "error",
            "unknown_nonzero": False,
            "detail": f"packages/local-vision directory not found at {LOCAL_VISION_DIR}",
        }
    if str(LOCAL_VISION_DIR) not in sys.path:
        sys.path.insert(0, str(LOCAL_VISION_DIR))
    try:
        from PIL import Image
        from tft_local_vision import LocalVisionPipeline
        from tft_local_vision.digit_reader import DigitTemplateModel, LocalHudVisionReader
    except ImportError as exc:
        return {
            "status": "error",
            "unknown_nonzero": False,
            "detail": f"Unable to import local-vision dependencies: {exc}",
        }

    try:
        if not LOCAL_VISION_MODEL.is_file():
            raise FileNotFoundError(f"Shipped model not found at {LOCAL_VISION_MODEL}")
        model = DigitTemplateModel.from_file(LOCAL_VISION_MODEL)
        if sorted(model.templates) != [str(digit) for digit in range(10)]:
            raise ValueError("Shipped set19 digit model does not contain templates for digits 0..9")

        reader = LocalHudVisionReader(model=model, profile_path=None)
        pipeline = LocalVisionPipeline(reader=reader)
        frame = pipeline.process_frame(Image.new("RGB", (1280, 720), color=(0, 0, 0)))
        unknown_nonzero = (
            frame.get("hudDetected") is False
            and frame.get("gold") is None
            and frame.get("level") is None
            and frame.get("hudGoldUnknown") is True
            and frame.get("hudLevelUnknown") is True
        )
        if not unknown_nonzero:
            raise ValueError("Blank-frame smoke test violated the unknown != 0 HUD contract")
        return {"status": "ok", "unknown_nonzero": True, "detail": None}
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return {"status": "error", "unknown_nonzero": False, "detail": str(exc)}


def diagnose_environment(
    *,
    tools_dir: Path | None = None,
    roi_profile: Path | None = None,
    store_probe_dir: Path | None = None,
    probe_ffv1: bool = True,
    allow_missing_media: bool = False,
) -> dict[str, Any]:
    """Run all read-only offline diagnostics and return a structured report."""
    media = check_media_tools(tools_dir=tools_dir, probe_ffv1=probe_ffv1)
    lock = check_single_instance_lock(store_probe_dir=store_probe_dir)
    roi = check_roi_profiles(roi_profile_path=roi_profile)
    contracts = check_contract_invariants()

    media_ok = media["status"] == "ok" or (allow_missing_media and media["status"] == "missing")
    overall_ok = (
        media_ok
        and lock["status"] == "ok"
        and roi["status"] == "ok"
        and contracts["status"] == "ok"
    )
    return {
        "schema": DIAGNOSE_SCHEMA,
        "read_only": True,
        "offline": True,
        "ok": overall_ok,
        "checks": {
            "media_tools": media,
            "single_instance_lock": lock,
            "roi_profiles": roi,
            "contracts": contracts,
        },
    }


def format_human_report(report: dict[str, Any]) -> str:
    """Format diagnostic JSON report into a concise human-readable summary."""
    lines = [
        f"TFT Windows Coach Read-Only Env Diagnostic ({'OK' if report['ok'] else 'FAILED'})",
        f"Mode: read_only={report['read_only']}, offline={report['offline']}",
    ]
    checks = report["checks"]
    for name in ("media_tools", "single_instance_lock", "roi_profiles", "contracts"):
        section = checks[name]
        status = str(section.get("status", "unknown")).upper()
        detail = f" - {section['detail']}" if section.get("detail") else ""
        lines.append(f"[{status}] {name}{detail}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    parser.add_argument("--tools-dir", type=Path, help="Optional extra directory containing ffmpeg/ffprobe")
    parser.add_argument("--roi-profile", type=Path, help="Optional HUD OCR ROI profile JSON override")
    parser.add_argument("--skip-ffv1-probe", action="store_true", help="Check binary paths without running lavfi FFV1 encode probe")
    parser.add_argument("--allow-missing-media", action="store_true", help="Exit 0 even if ffmpeg/ffprobe are absent")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = diagnose_environment(
        tools_dir=args.tools_dir,
        roi_profile=args.roi_profile,
        probe_ffv1=not args.skip_ffv1_probe,
        allow_missing_media=args.allow_missing_media,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_human_report(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
