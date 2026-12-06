#!/usr/bin/env python3
"""Stage-2 Local Authenticated Google Drive Uploader Bridge (Wave 5A).

Consumes compute-queue/vod-intake/queue.json produced by vod_intake_collector.py,
matches local staged video files, computes SHA-256, checks existing manifests to
avoid duplicates, uploads via local authenticated `gdrive` CLI, and updates
manifests/evidence/<split>.manifest.json via drive_manifest.py invariants.
"""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
import pathlib
import sys
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import drive_manifest  # noqa: E402
from extract_hud_crops import evidence_lock  # noqa: E402
from vod_intake_collector import queue_lock, write_json_atomic  # noqa: E402

REPO_ROOT = SCRIPT_DIR.parents[1]
DEFAULT_QUEUE_PATH = REPO_ROOT / "compute-queue" / "vod-intake" / "queue.json"
VALID_VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".mov", ".ts")
BRIDGE_SPLITS = ("vods", "calibration", "holdout-sealed")


def find_staged_file(staging_dir: pathlib.Path, platform: str, video_id: str) -> pathlib.Path | None:
    """Locate a staged local video file named `<video_id>.<ext>` or `<platform>-<video_id>.<ext>`."""
    if not staging_dir.is_dir():
        return None
    prefixes = (f"{platform}-{video_id}", video_id)
    for prefix in prefixes:
        for ext in VALID_VIDEO_EXTS:
            candidate = staging_dir / f"{prefix}{ext}"
            if candidate.is_file():
                return candidate.resolve()
    return None


def load_manifest_index(manifest_path: pathlib.Path, *, registry_path=drive_manifest.patch_registry.DEFAULT_REGISTRY) -> tuple[set[str], set[str]]:
    """Return (known_sha256s, known_sources) from an existing split manifest if present."""
    if not manifest_path.is_file():
        return set(), set()
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = drive_manifest.validate_manifest_doc(doc, registry_path=registry_path)
    if errors:
        raise ValueError(f"Existing manifest {manifest_path} is invalid: {'; '.join(errors)}")
    hashes = {str(e["sha256"]).lower() for e in doc.get("entries", []) if e.get("sha256")}
    sources = {str(e["source"]).strip() for e in doc.get("entries", []) if e.get("source")}
    return hashes, sources


def process_intake_queue(
    *,
    queue_path: pathlib.Path,
    staging_dir: pathlib.Path,
    split: str = "vods",
    manifest_dir: pathlib.Path = drive_manifest.DEFAULT_MANIFEST_DIR,
    config_path: pathlib.Path = drive_manifest.DEFAULT_FOLDERS_CONFIG,
    dry_run: bool = False,
    patch_registry_path=drive_manifest.patch_registry.DEFAULT_REGISTRY,
) -> dict[str, Any]:
    if split not in BRIDGE_SPLITS:
        raise ValueError(f"Invalid bridge split '{split}'. Expected one of {BRIDGE_SPLITS}.")
    cfg = drive_manifest.load_folder_config(config_path)
    folder_key = cfg.get("split_to_folder", {}).get(split, split)
    folder_id = cfg.get("folders", {}).get(folder_key)
    if not folder_id:
        raise ValueError(f"No Drive folder ID configured for split '{split}' (folder '{folder_key}').")

    # Batch and bridge writers take the evidence lock before the queue lock.
    with (nullcontext() if dry_run else evidence_lock(manifest_dir)), queue_lock(queue_path):
        if not queue_path.is_file():
            raise FileNotFoundError(f"Intake queue file not found: {queue_path}")
        queue_doc = json.loads(queue_path.read_text(encoding="utf-8"))
        items = queue_doc.get("items")
        if not isinstance(items, list):
            raise ValueError(f"Queue file {queue_path} must contain an 'items' list.")

        manifest_path = manifest_dir / f"{split}.manifest.json"
        known_hashes, known_sources = load_manifest_index(manifest_path, registry_path=patch_registry_path)

        counts = {
            "uploaded": 0,
            "skipped_duplicate": 0,
            "missing_local_file": 0,
            "dry_run_ready": 0,
        }
        processed: list[dict[str, Any]] = []

        for item in items:
            if not isinstance(item, dict):
                continue
            platform = str(item.get("platform") or "").strip()
            video_id = str(item.get("video_id") or "").strip()
            canonical_url = str(item.get("canonical_url") or "").strip()
            patch = str(item.get("patch") or "19.x").strip() or "19.x"
            patch_metadata = {key: item[key] for key in (
                "set_id", "patch_id", "patch_status", "ruleset_id",
            ) if item.get(key) is not None}

            staged_file = find_staged_file(staging_dir, platform, video_id)
            if staged_file is None:
                item["status"] = "missing_local_file"
                counts["missing_local_file"] += 1
                processed.append({"video_id": video_id, "status": "missing_local_file"})
                continue

            sha256 = drive_manifest.compute_sha256(staged_file)
            if sha256 in known_hashes or canonical_url in known_sources:
                item["status"] = "skipped_duplicate"
                counts["skipped_duplicate"] += 1
                processed.append({"video_id": video_id, "status": "skipped_duplicate", "sha256": sha256})
                continue

            if dry_run:
                item["status"] = "dry_run_ready"
                counts["dry_run_ready"] += 1
                processed.append(
                    {
                        "video_id": video_id,
                        "status": "dry_run_ready",
                        "sha256": sha256,
                        "target_folder_id": folder_id,
                        "file_name": staged_file.name,
                    }
                )
                known_hashes.add(sha256)
                known_sources.add(canonical_url)
                continue

            if patch_metadata or (
                manifest_path.is_file()
                and json.loads(manifest_path.read_text(encoding="utf-8")).get("schema") == "tft.evidence.manifest.v2"
            ):
                existing_doc = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {
                    "schema": "tft.evidence.manifest.v2", "split": split, "evidence_kind": "real", "entries": [],
                }
                proposed = {
                    "file_name": staged_file.name, "sha256": sha256,
                    "size_bytes": staged_file.stat().st_size, "split": split,
                    "evidence_kind": "real", "patch": patch,
                    "source": canonical_url, "drive_file_id": "PreflightDriveFileId000000000000",
                    "recorded_at": "2000-01-01T00:00:00Z", **patch_metadata,
                }
                if patch_metadata:
                    existing_doc["schema"] = "tft.evidence.manifest.v2"
                    if not proposed.get("patch_id"):
                        proposed["patch_id"] = patch
                proposed_doc = {**existing_doc, "entries": [*existing_doc.get("entries", []), proposed]}
                errors = drive_manifest.validate_manifest_doc(proposed_doc, registry_path=patch_registry_path)
                if errors:
                    raise ValueError(f"Invalid manifest entry before Drive upload: {'; '.join(errors)}")

            drive_id = drive_manifest.upload_to_drive(staged_file, str(folder_id))
            rc = drive_manifest.cmd_record(
                argparse.Namespace(
                    local_file=str(staged_file),
                    split=split,
                    patch=patch,
                    source=canonical_url,
                    drive_id=drive_id,
                    upload=False,
                    evidence_kind="real",
                    config=str(config_path),
                    manifest_dir=str(manifest_dir),
                    patch_registry=str(patch_registry_path),
                    set_id=item.get("set_id"), patch_id=item.get("patch_id"),
                    patch_status=item.get("patch_status"), ruleset_id=item.get("ruleset_id"),
                )
            )
            if rc != 0:
                raise RuntimeError(f"Failed recording manifest entry for {staged_file}")

            known_hashes.add(sha256)
            known_sources.add(canonical_url)
            item["status"] = "uploaded"
            counts["uploaded"] += 1
            processed.append(
                {
                    "video_id": video_id,
                    "status": "uploaded",
                    "sha256": sha256,
                    "drive_file_id": drive_id,
                }
            )

        if not dry_run:
            write_json_atomic(queue_path, queue_doc)

        return {
            "schema": "tft.gdrive.uploader.summary.v1",
            "split": split,
            "dry_run": dry_run,
            "manifest_path": str(manifest_path),
            "counts": counts,
            "results": processed,
        }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage-2 Local Authenticated Drive Uploader Bridge")
    parser.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="Intake queue JSON path")
    parser.add_argument("--staging-dir", required=True, help="Local directory with staged downloaded clips")
    parser.add_argument("--split", default="vods", choices=BRIDGE_SPLITS)
    parser.add_argument("--manifest-dir", default=str(drive_manifest.DEFAULT_MANIFEST_DIR))
    parser.add_argument("--config", default=str(drive_manifest.DEFAULT_FOLDERS_CONFIG))
    parser.add_argument("--patch-registry", default=str(drive_manifest.patch_registry.DEFAULT_REGISTRY))
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        summary = process_intake_queue(
            queue_path=pathlib.Path(args.queue),
            staging_dir=pathlib.Path(args.staging_dir),
            split=args.split,
            manifest_dir=pathlib.Path(args.manifest_dir),
            config_path=pathlib.Path(args.config),
            patch_registry_path=pathlib.Path(args.patch_registry),
            dry_run=args.dry_run,
        )
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
