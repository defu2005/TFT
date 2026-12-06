#!/usr/bin/env python3
"""Sample the Set 19 HUD from local calibration VODs and register unique PNGs."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import drive_manifest
from vod_intake_collector import canonicalize_vod_url, file_lock, write_json_atomic


# Normalized (left, top, right, bottom) boxes for the default 16:9 desktop HUD.
# Gold, level and shop text follow the repository desktop OCR profile.
SET19_ROIS = {
    "gold": (918 / 1920, 885 / 1080, 953 / 1920, 921 / 1080),
    "level": (238 / 1920, 880 / 1080, 317 / 1920, 909 / 1080),
    "stage": (740 / 1920, 0, 1010 / 1920, 64 / 1080),
    "shop_slots": tuple(
        ((448 + slot * 202.5) / 1920, 1050 / 1080,
         (633 + slot * 202.5) / 1920, 1)
        for slot in range(5)
    ),
}
DEFAULT_CROPS_DIR = drive_manifest.REPO_ROOT / "compute-queue" / "vod-intake" / "ocr-crops"


def evidence_lock(manifest_dir: Path):
    """Serialize writers sharing an evidence manifest directory."""
    return file_lock(manifest_dir / ".vod-evidence.lock")


def read_manifest(path: Path, split: str, *, registry_path=drive_manifest.patch_registry.DEFAULT_REGISTRY) -> dict:
    if not path.exists():
        return {
            "schema": "tft.evidence.manifest.v1",
            "split": split,
            "evidence_kind": "real",
            "entries": [],
        }
    doc = json.loads(path.read_text(encoding="utf-8"))
    errors = drive_manifest.validate_manifest_doc(doc, registry_path=registry_path)
    if not errors and (declared_split := doc.get("split", split)) != split:
        errors.append(f"expected split {split!r}, found {declared_split!r}")
    if errors:
        raise ValueError(f"Invalid {split} manifest {path}: {', '.join(errors)}")
    if any(entry["split"] != split for entry in doc["entries"]):
        raise ValueError(f"Manifest entries in {path} must use split {split}")
    assignments = doc.get("vod_assignments", [])
    if not isinstance(assignments, list) or any(not isinstance(row, dict) for row in assignments):
        raise ValueError(f"Invalid VOD assignments in {path}")
    return doc


def vod_aliases(record: dict) -> set[tuple[str, str]]:
    """Include explicit IDs and normalized legacy source URLs."""
    aliases = set()
    if video_id := str(record.get("video_id") or "").strip():
        aliases.add(("id", video_id))
    for key in ("canonical_url", "source"):
        if source := str(record.get(key) or "").strip():
            canonical = canonicalize_vod_url(source, reject_shorts=False)
            if canonical:
                aliases.update({("id", canonical[1]), ("url", canonical[2])})
            else:
                aliases.add(("url", source))
    # Older bridge records can identify the VOD via the staged filename.
    if file_name := record.get("file_name"):
        stem = Path(file_name).stem
        if match := re.fullmatch(r"(?:twitch-|youtube-)([A-Za-z0-9_-]+)|(\d+)", stem):
            aliases.add(("id", match.group(1) or match.group(2)))
    return aliases


def require_real_manifest(doc: dict) -> None:
    if doc.get("evidence_kind", "real") != "real" or any(
        entry["evidence_kind"] != "real" for entry in doc["entries"]
    ):
        raise ValueError("Cannot append real evidence to a synthetic manifest")


def evidence_entry(
    path: Path, *, split: str, patch: str, source: str, digest: str, drive_id: str, **provenance
) -> dict:
    return {
        "file_name": path.name,
        "sha256": digest,
        "size_bytes": path.stat().st_size,
        "split": split,
        "evidence_kind": "real",
        "patch": patch,
        "source": source,
        "drive_file_id": drive_id,
        "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **provenance,
    }


def append_entry(path: Path, doc: dict, entry: dict, *, registry_path=drive_manifest.patch_registry.DEFAULT_REGISTRY) -> None:
    updated = {**doc, "entries": [*doc["entries"], entry]}
    if any(entry.get(key) is not None for key in ("patch_status", "ruleset_id", "set_id", "patch_id")):
        updated["schema"] = "tft.evidence.manifest.v2"
    errors = drive_manifest.validate_manifest_doc(updated, registry_path=registry_path)
    if errors:
        raise ValueError(f"Invalid evidence entry for {path}: {', '.join(errors)}")
    write_json_atomic(path, updated)
    doc["entries"] = updated["entries"]
    if "schema" in updated:
        doc["schema"] = updated["schema"]


def run_ffmpeg_crop(video_path: Path, out_dir: Path, *, interval_seconds: float = 10) -> None:
    """Decode on CPU and sample all eight regions in one pass."""
    if not 0 < interval_seconds < float("inf"):
        raise ValueError("interval_seconds must be finite and positive")
    if "%" in str(out_dir):
        raise ValueError("FFmpeg crop output directory must not contain '%'")
    regions = [(name, SET19_ROIS[name]) for name in ("gold", "level", "stage")]
    regions.extend((f"shop_slot_{index}", box)
                   for index, box in enumerate(SET19_ROIS["shop_slots"], 1))
    inputs = "".join(f"[roi{index}]" for index in range(len(regions)))
    filters = [f"[0:v]fps=1/{interval_seconds}:round=up,format=rgb24,split={len(regions)}{inputs}"]
    outputs = []
    for index, (name, (left, top, right, bottom)) in enumerate(regions):
        filters.append(
            f"[roi{index}]crop=iw*{right - left}:ih*{bottom - top}:iw*{left}:ih*{top}[{name}]"
        )
        outputs.extend(["-map", f"[{name}]", "-threads", "1", str(out_dir / f"{name}-%06d.png")])
    subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-hwaccel", "none",
         "-i", str(video_path), "-filter_complex_threads", "1",
         "-filter_complex", ";".join(filters), *outputs],
        check=True,
    )


def _crop_folder_id(config_path: Path) -> str:
    cfg = drive_manifest.load_folder_config(config_path)
    if not isinstance(cfg, dict):
        raise ValueError(f"Invalid Drive folder config: {config_path}")
    mappings = cfg.get("split_to_folder", {})
    folders = cfg.get("folders", {})
    if not isinstance(mappings, dict) or not isinstance(folders, dict):
        raise ValueError(f"Invalid Drive folder config: {config_path}")

    folder_key = mappings.get("ocr-crops", "ocr-crops")
    sealed_key = mappings.get("holdout-sealed", "holdout-sealed")
    if not isinstance(folder_key, str) or not isinstance(sealed_key, str):
        raise ValueError(f"Invalid Drive folder mapping: {config_path}")
    folder_id = folders.get(folder_key)
    sealed_folder = folders.get(sealed_key)
    if not isinstance(folder_id, str) or not (folder_id := folder_id.strip()):
        raise ValueError("Configure a separate Drive folder for ocr-crops")
    if sealed_folder is not None:
        if not isinstance(sealed_folder, str) or not (sealed_folder := sealed_folder.strip()):
            raise ValueError(f"Invalid holdout-sealed Drive folder ID: {config_path}")
    if folder_key in ("holdout-sealed", sealed_key) or folder_id == sealed_folder:
        raise ValueError("Configure a separate Drive folder for ocr-crops")
    if folder_key.casefold().startswith("synthetic") or folder_id.casefold().startswith("synthetic"):
        raise ValueError("Cannot upload real OCR crops to a synthetic Drive folder")
    return folder_id


def extract_hud_crops(
    video_path: Path,
    out_dir: Path,
    *,
    canonical_url: str,
    video_id: str | None = None,
    patch: str = "19.x",
    set_id: str | None = None,
    patch_id: str | None = None,
    patch_status: str | None = None,
    ruleset_id: str | None = None,
    lexicon_path: str | None = None,
    lexicon_sha256: str | None = None,
    legacy_patch_hint: str | None = None,
    manifest_dir: Path = drive_manifest.DEFAULT_MANIFEST_DIR,
    config_path: Path = drive_manifest.DEFAULT_FOLDERS_CONFIG,
    patch_registry_path=drive_manifest.patch_registry.DEFAULT_REGISTRY,
    dry_run: bool = False,
    interval_seconds: float = 10,
    max_crops: int | None = None,
) -> dict:
    """Check VOD provenance, then extract and upload unique real OCR crops."""
    if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, (int, float)) or not (0 < interval_seconds < float("inf")):
        raise ValueError("interval_seconds must be finite and positive")
    if max_crops is not None and (isinstance(max_crops, bool) or not isinstance(max_crops, int) or max_crops < 1):
        raise ValueError("max_crops must be a positive integer")
    if patch_status in {"ambiguous", "unresolved", "conflict", "rejected_mode"}:
        raise ValueError(f"Cannot extract HUD crops with patch_status={patch_status!r}")
    resolved_patch = patch_id or patch
    if re.fullmatch(r"\d+\.(?:x|\*)", str(resolved_patch or "").strip(), re.I):
        raise ValueError("Cannot extract HUD crops from a legacy wildcard patch hint")
    if any(value is not None for value in (patch_status, set_id, patch_id, ruleset_id, lexicon_path, lexicon_sha256)):
        if patch_status not in {"resolved", "pinned"} or not all(str(value or "").strip() for value in (set_id, patch_id, ruleset_id, lexicon_path, lexicon_sha256)):
            raise ValueError("Patch metadata requires resolved or pinned status and non-empty set_id, patch_id, ruleset_id, lexicon_path, and lexicon_sha256")
        lexicon_file = Path(lexicon_path)
        if not lexicon_file.is_absolute() and not lexicon_file.is_file():
            repo_relative = drive_manifest.REPO_ROOT / lexicon_file
            if repo_relative.is_file():
                lexicon_file = repo_relative
        if not lexicon_file.is_file():
            raise ValueError(f"Lexicon file is missing: {lexicon_file}")
        actual_sha = hashlib.sha256(lexicon_file.read_bytes().replace(b"\r\n", b"\n")).hexdigest().lower()
        if actual_sha != str(lexicon_sha256).lower():
            raise ValueError(f"Lexicon sha256 mismatch for {lexicon_file}")
    canonical_url = canonical_url.strip()
    canonical = canonicalize_vod_url(canonical_url, reject_shorts=False)
    if canonical is None:
        raise ValueError("A supported VOD URL is required to check holdout-sealed provenance")
    canonical_url = canonical[2]
    provenance = {"canonical_url": canonical_url, "video_id": video_id or canonical[1]}
    result = {"dry_run": dry_run, "recorded": 0, "duplicates": 0}

    def check_holdout():
        held_out = read_manifest(manifest_dir / "holdout-sealed.manifest.json", "holdout-sealed", registry_path=patch_registry_path)
        aliases = vod_aliases({**provenance, "file_name": video_path.name})
        for entry in held_out["entries"] + held_out.get("vod_assignments", []):
            if video_digest == str(entry.get("sha256", "")).lower() or aliases & vod_aliases(entry):
                raise ValueError(f"holdout-sealed VOD cannot produce OCR crops: {canonical_url}")

    with tempfile.TemporaryDirectory(prefix=".crop-video-") as snapshot_dir:
        staged_video = Path(snapshot_dir) / video_path.name
        shutil.copyfile(video_path, staged_video)
        video_digest = drive_manifest.compute_sha256(staged_video)
        manifest_path = manifest_dir / "ocr-crops.manifest.json"
        with nullcontext() if dry_run else evidence_lock(manifest_dir):
            check_holdout()
            require_real_manifest(read_manifest(manifest_path, "ocr-crops", registry_path=patch_registry_path))

        try:
            folder_id = _crop_folder_id(config_path)
        except FileNotFoundError:
            # Dry runs also support offline environments with no Drive registry.
            if not dry_run:
                raise
        if dry_run:
            return result

        out_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".extract-", dir=out_dir) as work:
            extracted = Path(work)
            if interval_seconds == 10:
                run_ffmpeg_crop(staged_video, extracted)
            else:
                run_ffmpeg_crop(staged_video, extracted, interval_seconds=interval_seconds)

            def _crop_sort_key(path: Path) -> tuple[int, str]:
                m = re.search(r"-(\d+)\.png$", path.name)
                return (int(m.group(1)), path.name) if m else (10**9, path.name)

            candidates = [
                (png, drive_manifest.compute_sha256(png))
                for png in sorted(extracted.rglob("*.png"), key=_crop_sort_key)
            ]
            with evidence_lock(manifest_dir):
                check_holdout()
                doc = read_manifest(manifest_path, "ocr-crops", registry_path=patch_registry_path)
                require_real_manifest(doc)
                seen = {entry["sha256"].lower() for entry in doc["entries"]}
                journal_path = manifest_dir / ".pending-crop-uploads.json"
                pending = json.loads(journal_path.read_text(encoding="utf-8")) if journal_path.exists() else {}
                if not isinstance(pending, dict):
                    raise ValueError(f"Invalid pending crop upload journal: {journal_path}")
                for pending_entry in pending.values():
                    if isinstance(pending_entry, str) and pending_entry.strip():
                        continue  # Legacy entry with no verified destination.
                    if not isinstance(pending_entry, dict) or not all(
                        isinstance(value, str) and value.strip()
                        for value in (pending_entry.get("drive_id"), pending_entry.get("folder_id"))
                    ):
                        raise ValueError(f"Invalid pending crop upload journal: {journal_path}")
                # A crash after manifest append can leave committed uploads in the journal.
                if committed := seen.intersection(pending):
                    for digest in committed:
                        del pending[digest]
                    write_json_atomic(journal_path, pending)
                for png, digest in candidates:
                    if digest in seen:
                        result["duplicates"] += 1
                        continue
                    if max_crops is not None and result["recorded"] >= max_crops:
                        break
                    name = f"{digest}-{png.name}"
                    staged = png.replace(png.with_name(name))
                    pending_entry = pending.get(digest)
                    if isinstance(pending_entry, dict) and pending_entry.get("folder_id") == str(folder_id):
                        drive_id = pending_entry["drive_id"]
                    else:
                        drive_id = drive_manifest.upload_to_drive(staged, folder_id)
                        if not isinstance(drive_id, str) or not drive_id.strip():
                            raise ValueError(f"Invalid Drive file ID returned for {staged.name}")
                        pending[digest] = {"drive_id": drive_id, "folder_id": str(folder_id)}
                        write_json_atomic(journal_path, pending)
                    entry = evidence_entry(
                        staged, split="ocr-crops", patch=resolved_patch, source=canonical_url,
                        digest=digest, drive_id=drive_id, source_sha256=video_digest,
                        **{k: v for k, v in {"set_id": set_id, "patch_id": patch_id,
                            "ruleset_id": ruleset_id, "lexicon_path": lexicon_path,
                            "lexicon_sha256": lexicon_sha256, "patch_status": patch_status}.items() if v is not None},
                        **provenance,
                    )
                    destination = staged.replace(out_dir / name)
                    try:
                        append_entry(manifest_path, doc, entry, registry_path=patch_registry_path)
                    except BaseException:
                        destination.unlink(missing_ok=True)
                        raise
                    del pending[digest]
                    write_json_atomic(journal_path, pending)
                    seen.add(digest)
                    result["recorded"] += 1
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video_path", type=Path)
    parser.add_argument("--canonical-url", required=True)
    parser.add_argument("--video-id")
    parser.add_argument("--patch", default="19.x")
    parser.add_argument("--set-id")
    parser.add_argument("--patch-id")
    parser.add_argument("--patch-status")
    parser.add_argument("--ruleset-id")
    parser.add_argument("--lexicon-path")
    parser.add_argument("--lexicon-sha256")
    parser.add_argument("--legacy-patch-hint")
    parser.add_argument("--crops-dir", type=Path, default=DEFAULT_CROPS_DIR)
    parser.add_argument("--manifest-dir", type=Path, default=drive_manifest.DEFAULT_MANIFEST_DIR)
    parser.add_argument("--config", type=Path, default=drive_manifest.DEFAULT_FOLDERS_CONFIG)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--interval-seconds", type=float, default=10.0)
    parser.add_argument("--max-crops", type=int, default=None)
    args = parser.parse_args(argv)
    try:
        result = extract_hud_crops(
            args.video_path, args.crops_dir, canonical_url=args.canonical_url,
            video_id=args.video_id, patch=args.patch, set_id=args.set_id, patch_id=args.patch_id,
            patch_status=args.patch_status, ruleset_id=args.ruleset_id, lexicon_path=args.lexicon_path,
            lexicon_sha256=args.lexicon_sha256, legacy_patch_hint=args.legacy_patch_hint,
            manifest_dir=args.manifest_dir,
            config_path=args.config, dry_run=args.dry_run,
            interval_seconds=args.interval_seconds, max_crops=args.max_crops,
        )
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
