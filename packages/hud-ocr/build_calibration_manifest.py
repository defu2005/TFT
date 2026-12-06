#!/usr/bin/env python3
"""Promote Tesseract crop observations per VOD and build a merged real calibration manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any

PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from colab_calibrate_set19 import manifest_sha256, read_join_manifest, read_observation  # noqa: E402
from export_calibration_labels import vod_url_identity  # noqa: E402
from score_crops_tesseract import infer_field_kind, is_unknown_truth, parse_ground_truth  # noqa: E402
from tft_hud_ocr.colab_budget import PolicyViolationError  # noqa: E402

STAGE_RE = re.compile(r"^[0-9]+-[0-9]+$")
ASCII_INT_RE = re.compile(r"^[0-9]+$")
SHOP_SLOT_RE = re.compile(r"^shop_slot_([1-5])$")
DEFAULT_LABELER_SCRIPT = REPO_ROOT / "tools" / "chat-worker" / "dual_pass_labeler.py"
DEFAULT_EXPORTER_SCRIPT = PACKAGE_ROOT / "export_calibration_labels.py"


def _parse_ascii_int(value: Any, field_kind: str) -> int:
    if isinstance(value, bool):
        raise PolicyViolationError(f"Invalid boolean {field_kind} value {value!r} for observed crop.")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and ASCII_INT_RE.fullmatch(value.strip()):
        return int(value.strip())
    raise PolicyViolationError(f"Invalid observed {field_kind} value {value!r}.")


def build_telemetry_payload(field_kind: str, truth: dict[str, Any]) -> dict[str, Any] | None:
    """Convert one observed crop truth into valid non-fabricated HUD telemetry, or None if unknown."""
    if is_unknown_truth(truth):
        return None
    value = truth.get("value")
    if field_kind == "gold":
        gold = _parse_ascii_int(value, field_kind)
        if gold < 0:
            raise PolicyViolationError(f"Observed gold cannot be negative: {gold}.")
        return {"gold": gold}

    if field_kind == "level":
        level = _parse_ascii_int(value, field_kind)
        if not 1 <= level <= 10:
            raise PolicyViolationError(f"Observed level must be 1..10, got {level}.")
        return {"level": level}

    if field_kind == "stage":
        if not isinstance(value, str) or not STAGE_RE.fullmatch(value.strip()):
            raise PolicyViolationError(f"Observed stage must match N-N, got {value!r}.")
        return {"stage": value.strip()}

    if match := SHOP_SLOT_RE.fullmatch(field_kind):
        if not isinstance(value, str) or not value.strip():
            raise PolicyViolationError(f"Observed {field_kind} must be a non-empty string, got {value!r}.")
        champ = value.strip()
        slot = int(match.group(1))
        if champ.casefold() == "empty":
            return {"shop": [{"slot": slot, "state": "empty", "empty": True}]}
        return {"shop": [{"slot": slot, "champion": champ, "state": "available"}]}

    raise PolicyViolationError(f"Unsupported HUD field kind {field_kind!r} for observed crop.")


def _crop_vod_id(crop: dict[str, Any], digest: str) -> str:
    video_id = crop.get("video_id")
    if "video_id" in crop and (not isinstance(video_id, str) or not video_id.strip()):
        raise PolicyViolationError(f"Crop {digest} video_id must be a non-empty string.")
    raw_vod = video_id.strip() if isinstance(video_id, str) else ""
    if "/" in raw_vod:
        raw_platform, _, bare_vod = raw_vod.partition("/")
        if raw_platform not in ("youtube", "twitch") or not bare_vod or "/" in bare_vod:
            raise PolicyViolationError(f"Crop {digest} video_id has malformed platform/id: {raw_vod!r}.")
    else:
        raw_platform, bare_vod = "", raw_vod
    resolved_platform = raw_platform
    resolved_id = bare_vod

    for field in ("canonical_url", "source"):
        if field not in crop:
            continue
        identity = vod_url_identity(crop[field])
        if identity is None:
            raise PolicyViolationError(f"Crop {digest} {field} must be a supported VOD URL.")
        url_platform, url_vod = identity
        if resolved_id and resolved_id != url_vod:
            raise PolicyViolationError(f"Crop {digest} {field} conflicts with VOD ID ({url_vod} != {resolved_id}).")
        if resolved_platform and resolved_platform != url_platform:
            raise PolicyViolationError(
                f"Crop {digest} {field} platform conflicts ({url_platform} != {resolved_platform})."
            )
        resolved_platform = url_platform
        resolved_id = url_vod
    if not resolved_id:
        raise PolicyViolationError(f"Crop {digest} is missing VOD identity.")
    inferred_platform = resolved_platform or ("twitch" if resolved_id.isdecimal() else "youtube")
    return f"{inferred_platform}/{resolved_id}"


def _safe_dir_token(vod_id: str) -> str:
    slug = (re.sub(r"[^A-Za-z0-9_-]+", "_", vod_id).strip("_") or "vod")[:48]
    short_hash = hashlib.sha256(vod_id.encode("utf-8")).hexdigest()[:8]
    return f"{slug}-{short_hash}"


def _parse_observations(raw: object) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict):
        raise ValueError("Observations JSON must be an object keyed by crop SHA-256.")
    parsed: dict[str, dict[str, Any]] = {}
    for key, value in raw.items():
        digest = manifest_sha256(key, "crop_sha256")
        if digest in parsed:
            raise ValueError(f"Duplicate observation for crop {digest}.")
        if not isinstance(value, dict):
            raise ValueError(f"Observation for crop {digest} must be a JSON object.")
        if read_observation({"confidence": value.get("confidence"), "correct": value.get("correct")}) is None:
            raise ValueError(f"Observation for crop {digest} requires confidence and correct.")
        parsed[digest] = {"confidence": value["confidence"], "correct": value["correct"]}
    return parsed


def _run_step(cmd: list[str], label: str) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise PolicyViolationError(f"{label} failed (exit {proc.returncode}): {detail}")
    return proc.stdout


def build_calibration_manifest(
    crops_manifest: Path,
    ground_truth_path: Path,
    observations_path: Path,
    out_path: Path,
    *,
    work_dir: Path | None = None,
    labeler_script: Path = DEFAULT_LABELER_SCRIPT,
    exporter_script: Path = DEFAULT_EXPORTER_SCRIPT,
) -> dict[str, Any]:
    """Run shared-filter promotion + export per VOD and atomically write merged calibration manifest."""
    if not labeler_script.is_file():
        raise FileNotFoundError(f"Dual-pass labeler script not found: {labeler_script}")
    if not exporter_script.is_file():
        raise FileNotFoundError(f"Calibration exporter script not found: {exporter_script}")

    crops = read_join_manifest(crops_manifest, "ocr-crops")
    truth_by_sha = parse_ground_truth(json.loads(ground_truth_path.read_text(encoding="utf-8")))
    observations_by_sha = _parse_observations(json.loads(observations_path.read_text(encoding="utf-8")))

    # Apply one shared inclusion predicate to both canonical timeline drafting and vod_observations export.
    by_vod: dict[str, list[dict[str, Any]]] = {}
    seen_crops: dict[str, tuple[str, str]] = {}
    for crop in crops:
        digest = crop["sha256"].lower()
        vod_id = _crop_vod_id(crop, digest)
        truth = truth_by_sha.get(digest)
        obs = observations_by_sha.get(digest)
        field_key = str(crop.get("file_name") or "")
        prev = seen_crops.get(digest)
        if prev is not None:
            if prev[0] != vod_id:
                raise PolicyViolationError(f"Crop {digest} appears under conflicting VODs: {prev[0]} vs {vod_id}.")
            if prev[1] != field_key:
                raise PolicyViolationError(f"Crop {digest} appears with conflicting filenames: {prev[1]} vs {field_key}.")
            continue
        seen_crops[digest] = (vod_id, field_key)

        if truth is None or obs is None:
            continue
        field_kind = infer_field_kind(crop, truth)
        telemetry = build_telemetry_payload(field_kind, truth)
        if telemetry is None:
            continue

        by_vod.setdefault(vod_id, []).append({
            "digest": digest,
            "telemetry": telemetry,
            "obs": obs,
        })

    if not by_vod:
        raise PolicyViolationError("No observed scored crops satisfy the canonical telemetry filter.")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp_ctx = None
    if work_dir is None:
        temp_ctx = TemporaryDirectory(prefix="w8-02-calib-")
        workspace = Path(temp_ctx.name)
    else:
        workspace = work_dir
        workspace.mkdir(parents=True, exist_ok=True)

    try:
        merged_entries: list[dict[str, Any]] = []
        exported_shas: set[str] = set()
        for vod_id in sorted(by_vod):
            items = sorted(by_vod[vod_id], key=lambda item: item["digest"])
            vod_dir = workspace / _safe_dir_token(vod_id)
            try:
                vod_dir.mkdir(parents=True, exist_ok=False)
            except FileExistsError as exc:
                raise PolicyViolationError(f"Per-VOD promotion workspace already exists: {vod_dir}") from exc

            coverage_fields = {
                key: {"status": "observed"}
                for item in items
                for key in item["telemetry"]
            }
            timeline = [
                {
                    "pts_ns": (idx + 1) * 1_000,
                    "status": "observed",
                    **item["telemetry"],
                    "crop_sha256": item["digest"],
                    "confidence": item["obs"]["confidence"],
                    "correct": item["obs"]["correct"],
                }
                for idx, item in enumerate(items)
            ]
            draft_doc = {
                "schema": "tft.vod_vision.v1",
                "vod_id": vod_id,
                "scope": {"timeline_mode": "ocr-crops"},
                "coverage": {"fields": coverage_fields},
                "timeline": timeline,
                "events": [],
                "boundary_candidates": [],
            }
            pass1_path = vod_dir / "pass1.json"
            pass2_path = vod_dir / "pass2.json"
            pass1_path.write_text(json.dumps(draft_doc, indent=2) + "\n", encoding="utf-8")
            pass2_path.write_text(json.dumps(draft_doc, indent=2) + "\n", encoding="utf-8")

            promote_dir = vod_dir / "promoted"
            promote_out = _run_step(
                [
                    sys.executable,
                    str(labeler_script),
                    f"--vod-id={vod_id}",
                    "--pass1",
                    str(pass1_path),
                    "--pass2",
                    str(pass2_path),
                    "--out-dir",
                    str(promote_dir),
                    "--strict",
                ],
                f"dual_pass_labeler ({vod_id})",
            )
            report = json.loads(promote_out)
            if not isinstance(report, dict) or report.get("verdict") != "PROMOTE_CANONICAL":
                verdict = report.get("verdict") if isinstance(report, dict) else type(report).__name__
                raise PolicyViolationError(f"Unexpected promotion verdict for {vod_id}: {verdict!r}")

            vod_obs_path = vod_dir / "vod_observations.json"
            vod_obs_path.write_text(
                json.dumps({item["digest"]: item["obs"] for item in items}, indent=2) + "\n",
                encoding="utf-8",
            )
            vod_labels_path = vod_dir / "vod_labels.json"
            _run_step(
                [
                    sys.executable,
                    str(exporter_script),
                    "--canonical",
                    str(promote_dir / "labels" / "canonical.json"),
                    "--receipt",
                    str(promote_dir / "labels" / "promotion_receipt.json"),
                    "--crops-manifest",
                    str(crops_manifest),
                    "--observations",
                    str(vod_obs_path),
                    "--out",
                    str(vod_labels_path),
                ],
                f"export_calibration_labels ({vod_id})",
            )
            vod_entries = read_join_manifest(vod_labels_path, "labels")
            if not vod_entries or len(vod_entries) != len(items):
                raise PolicyViolationError(
                    f"Per-VOD calibration export count mismatch for {vod_id}: {len(vod_entries)} != {len(items)}."
                )
            for entry in vod_entries:
                sha = manifest_sha256(entry.get("crop_sha256", entry.get("sha256")), "crop_sha256")
                if sha in exported_shas:
                    raise PolicyViolationError(f"Duplicate exported crop entry {sha}.")
                exported_shas.add(sha)
                merged_entries.append(entry)
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()

    if not merged_entries:
        raise PolicyViolationError("Calibration manifest export produced zero real entries.")

    merged_manifest = {
        "split": "labels",
        "evidence_kind": "real",
        "entries": merged_entries,
    }
    with TemporaryDirectory(dir=out_path.parent) as tmp_dir:
        tmp_file = Path(tmp_dir) / out_path.name
        tmp_file.write_text(json.dumps(merged_manifest, indent=2) + "\n", encoding="utf-8")
        tmp_file.replace(out_path)
    return merged_manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crops-manifest", type=Path, required=True, help="Real OCR crops manifest JSON")
    parser.add_argument("--ground-truth", type=Path, required=True, help="Dual-pass ground-truth JSON")
    parser.add_argument("--observations", type=Path, required=True, help="Scored Tesseract observations JSON")
    parser.add_argument("--out", type=Path, required=True, help="Output merged calibration labels manifest JSON")
    parser.add_argument("--work-dir", type=Path, help="Optional fresh working directory for per-VOD artifacts")
    parser.add_argument("--labeler-script", type=Path, default=DEFAULT_LABELER_SCRIPT)
    parser.add_argument("--exporter-script", type=Path, default=DEFAULT_EXPORTER_SCRIPT)
    args = parser.parse_args(argv)

    try:
        manifest = build_calibration_manifest(
            args.crops_manifest,
            args.ground_truth,
            args.observations,
            args.out,
            work_dir=args.work_dir,
            labeler_script=args.labeler_script,
            exporter_script=args.exporter_script,
        )
    except (OSError, ValueError, PolicyViolationError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Built calibration labels manifest with {len(manifest['entries'])} real entries -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
