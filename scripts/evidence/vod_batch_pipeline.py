#!/usr/bin/env python3
"""Download, split, and register a bounded batch of real Set 19 VODs."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import drive_manifest
import extract_hud_crops as crops
import gdrive_uploader_bridge as bridge
from vod_intake_collector import queue_lock


SPLIT_FOLDERS = {"calibration": "vods", "holdout-sealed": "holdout-sealed"}
DEFAULT_STAGING_DIR = bridge.DEFAULT_QUEUE_PATH.parent / "staging"
STATUS_ORDER = {status: rank for rank, status in enumerate(
    ("queued", "downloading", "downloaded", "skipped_duplicate", "uploaded", "labeled", "verified")
)}
STATUS_ORDER["missing_local_file"] = STATUS_ORDER["queued"]
VIDEO_FORMAT = "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best"


def download_vod(canonical_url: str, dest_path: Path) -> None:
    """Download a VOD to a caller-owned staging path."""
    subprocess.run(
        ["yt-dlp", "--ignore-config", "-f", VIDEO_FORMAT, "-o", str(dest_path), canonical_url],
        check=True,
    )


def queue_status(item: dict) -> str:
    status = item.get("status", "queued")
    if not isinstance(status, str) or status not in STATUS_ORDER:
        raise ValueError(f"Unrecognized VOD queue status {status!r} for video {item.get('video_id')}")
    return status


def read_queue(path: Path) -> list[dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != "tft.vod.intake.queue.v1":
        raise ValueError(f"Invalid VOD intake queue schema: {path}")
    items = doc.get("items")
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError(f"VOD intake queue must contain a list of item objects: {path}")
    for item in items:
        queue_status(item)
    return items


def advance_queue(path: Path, selected: dict, split: str, status: str) -> None:
    with queue_lock(path):
        # Re-read to preserve metadata and any progress published since selection.
        doc = json.loads(path.read_text(encoding="utf-8"))
        aliases = crops.vod_aliases(selected)
        rows = [row for row in doc["items"] if aliases & crops.vod_aliases(row)]
        if not rows:
            raise ValueError(f"Selected VOD is no longer in the queue: {selected['video_id']}")
        changed = False
        for row in rows:
            if row.get("split") not in (None, "", split):
                raise ValueError(f"split_conflict for video {selected['video_id']}")
            row_status = queue_status(row)
            if row.get("split") != split:
                row["split"] = split
                changed = True
            if STATUS_ORDER[status] > STATUS_ORDER[row_status]:
                row["status"] = status
                changed = True
        if changed:
            crops.write_json_atomic(path, doc)


def find_folder(config_path: Path, split: str) -> str:
    cfg = drive_manifest.load_folder_config(config_path)
    mappings = cfg.get("split_to_folder", {})
    if any(mappings.get(key, folder) != folder for key, folder in SPLIT_FOLDERS.items()):
        raise ValueError("Calibration must use vods and holdout-sealed must use holdout-sealed")
    folders = cfg.get("folders", {})
    folder_id = folders.get(SPLIT_FOLDERS[split])
    if not folder_id or folders.get("vods") == folders.get("holdout-sealed"):
        raise ValueError(f"Configure a separate Drive folder for {split}")
    return str(folder_id)


def process_batch(
    *,
    queue_path: Path = bridge.DEFAULT_QUEUE_PATH,
    batch_size: int = 5,
    split: str = "calibration",
    staging_dir: Path = DEFAULT_STAGING_DIR,
    manifest_dir: Path = drive_manifest.DEFAULT_MANIFEST_DIR,
    config_path: Path = drive_manifest.DEFAULT_FOLDERS_CONFIG,
    dry_run: bool = False,
    extract_crops: bool = False,
    crops_dir: Path = crops.DEFAULT_CROPS_DIR,
    platform: str | None = None,
    min_duration_sec: int | None = None,
    max_duration_sec: int | None = None,
    video_ids: str | list[str] | tuple[str, ...] | set[str] | None = None,
    crop_interval_sec: float = 10,
    max_crops_per_vod: int | None = None,
    patch_registry_path=drive_manifest.patch_registry.DEFAULT_REGISTRY,
) -> dict:
    """Process eligible queue items in queue order and persist progress after each step."""
    if split not in SPLIT_FOLDERS:
        raise ValueError(f"Unsupported VOD split: {split}")
    if extract_crops and split == "holdout-sealed":
        raise ValueError("holdout-sealed VODs cannot produce OCR crops")
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    if platform is not None and platform not in ("youtube", "twitch"):
        raise ValueError(f"Unsupported platform filter: {platform!r}")
    if min_duration_sec is not None and (isinstance(min_duration_sec, bool) or not isinstance(min_duration_sec, int) or min_duration_sec < 1):
        raise ValueError("min_duration_sec must be a positive integer")
    if max_duration_sec is not None and (isinstance(max_duration_sec, bool) or not isinstance(max_duration_sec, int) or max_duration_sec < 1):
        raise ValueError("max_duration_sec must be a positive integer")
    if min_duration_sec is not None and max_duration_sec is not None and min_duration_sec > max_duration_sec:
        raise ValueError("min_duration_sec cannot exceed max_duration_sec")
    allowed_video_ids: set[str] | None = None
    if video_ids is not None:
        if isinstance(video_ids, str):
            raw_ids = video_ids.split(",")
        elif isinstance(video_ids, (list, tuple, set)):
            if any(not isinstance(v, str) for v in video_ids):
                raise ValueError("video_ids must contain strings")
            raw_ids = video_ids
        else:
            raise ValueError("video_ids must be a comma-separated string or collection of strings")
        allowed_video_ids = {v.strip() for v in raw_ids if v.strip()}
        if not allowed_video_ids:
            raise ValueError("video_ids cannot be empty")
    if isinstance(crop_interval_sec, bool) or not isinstance(crop_interval_sec, (int, float)) or not (0 < crop_interval_sec < float("inf")):
        raise ValueError("crop_interval_sec must be finite and positive")
    if max_crops_per_vod is not None and (isinstance(max_crops_per_vod, bool) or not isinstance(max_crops_per_vod, int) or max_crops_per_vod < 1):
        raise ValueError("max_crops_per_vod must be a positive integer")

    results = []
    crop_jobs = []
    crop_errors = []
    deferred_error: ValueError | None = None
    with nullcontext() if dry_run else crops.evidence_lock(manifest_dir):
        with nullcontext() if dry_run else queue_lock(queue_path):
            items = read_queue(queue_path)
        manifests = {
            name: crops.read_manifest(manifest_dir / f"{name}.manifest.json", name, registry_path=patch_registry_path)
            for name in (*SPLIT_FOLDERS, "vods", "ocr-crops")
        }
        for manifest in manifests.values():
            crops.require_real_manifest(manifest)

        manifest_entries = {
            "calibration": manifests["calibration"]["entries"] + manifests["vods"]["entries"],
            "holdout-sealed": manifests["holdout-sealed"]["entries"],
        }
        opposite = "holdout-sealed" if split == "calibration" else "calibration"
        blocked_entries = manifest_entries[opposite]
        opposite_assignments = manifests[opposite].get("vod_assignments", [])
        if split == "holdout-sealed":
            opposite_assignments = opposite_assignments + manifests["vods"].get("vod_assignments", [])
        blocked_aliases = set().union(
            *(crops.vod_aliases(entry) for entry in blocked_entries + opposite_assignments)
        )
        blocked_hashes = {
            digest.lower() for entry in blocked_entries + opposite_assignments
            if isinstance(digest := entry.get("sha256"), str) and digest
        }
        for item in items:
            if item.get("split") == opposite:
                blocked_aliases.update(crops.vod_aliases(item))

        # Existing crops can also expose a calibration source, even when they
        # were produced independently of VOD intake.
        if split == "holdout-sealed":
            for entry in manifests["ocr-crops"]["entries"]:
                blocked_aliases.update(crops.vod_aliases(entry))
                if source_digest := entry.get("source_sha256"):
                    blocked_hashes.add(source_digest.lower())

        doc = manifests[split]
        assignments = {entry["canonical_url"]: entry for entry in doc.get("vod_assignments", [])}
        pending_aliases = set().union(*(
            crops.vod_aliases(entry) for entry in assignments.values() if entry.get("crops_pending")
        ))
        selected = []
        selected_aliases = set()
        for item in items:
            status = item.get("status", "queued")
            if status == "skipped_duplicate":
                continue
            aliases = crops.vod_aliases(item)
            uploaded = STATUS_ORDER[status] >= STATUS_ORDER["uploaded"]
            if uploaded and not (extract_crops and aliases & pending_aliases):
                continue
            if platform is not None and item.get("platform") != platform:
                continue
            if allowed_video_ids is not None and item.get("video_id") not in allowed_video_ids:
                continue
            if min_duration_sec is not None or max_duration_sec is not None:
                dur = item.get("duration_sec")
                if (
                    isinstance(dur, bool)
                    or not isinstance(dur, (int, float))
                    or not math.isfinite(dur)
                    or dur <= 0
                ):
                    continue
                if min_duration_sec is not None and dur < min_duration_sec:
                    continue
                if max_duration_sec is not None and dur > max_duration_sec:
                    continue
            if blocked_aliases & aliases or item.get("split") not in (None, "", split):
                raise ValueError(f"split_conflict for video {item.get('video_id')} in {split}")
            if selected_aliases & aliases:
                continue
            item_platform = item.get("platform", "")
            video_id = item.get("video_id", "")
            canonical_url = item.get("canonical_url", "")
            canonical = crops.canonicalize_vod_url(canonical_url)
            if (
                canonical is None or item_platform != canonical[0]
                or video_id != canonical[1]
            ):
                raise ValueError(f"Invalid VOD queue item: {item}")
            selected.append((item, aliases, canonical[2]))
            selected_aliases.update(aliases)
            if len(selected) == batch_size:
                break

        if dry_run:
            return {
                "split": split, "dry_run": True,
                "results": [{"video_id": item["video_id"], "status": "dry_run_ready"}
                            for item, _, _ in selected],
            }
        if not selected:
            return {"split": split, "dry_run": False, "results": [], "crop_errors": []}

        manifest_path = manifest_dir / f"{split}.manifest.json"
        folder_id = find_folder(config_path, split)
        known_entries = manifest_entries[split]
        known_aliases = set().union(*(crops.vod_aliases(entry) for entry in known_entries))
        known_hashes = {entry["sha256"].lower() for entry in known_entries}
        for item, aliases, canonical_url in selected:
            video_id = item["video_id"]
            platform = item["platform"]
            patch = str(item.get("patch") or "19.x").strip() or "19.x"
            video = bridge.find_staged_file(staging_dir, platform, video_id)
            if video is None:
                staging_dir.mkdir(parents=True, exist_ok=True)
                video = staging_dir / f"{platform}-{video_id}.mp4"
                with tempfile.TemporaryDirectory(prefix=".download-", dir=staging_dir) as work:
                    downloaded = Path(work) / video.name
                    download_vod(canonical_url, downloaded)
                    downloaded.replace(video)
            digest = drive_manifest.compute_sha256(video).lower()
            if digest in blocked_hashes:
                raise ValueError(f"split_conflict for video {video_id}: SHA-256 already assigned")

            already_recorded = bool(known_aliases & aliases)
            if not already_recorded and digest in known_hashes:
                advance_queue(queue_path, item, split, "skipped_duplicate")
                results.append({"video_id": video_id, "status": "skipped_duplicate"})
                continue

            previous = assignments.get(canonical_url, {})
            assignment = {
                **previous, "canonical_url": canonical_url, "video_id": video_id, "sha256": digest,
            }
            if extract_crops:
                assignment["crops_pending"] = True
            if assignment != previous:
                assignments[canonical_url] = assignment
                doc["vod_assignments"] = list(assignments.values())
                crops.write_json_atomic(manifest_path, doc)
            advance_queue(queue_path, item, split, "downloaded")

            if already_recorded and not extract_crops:
                advance_queue(queue_path, item, split, "uploaded")
                results.append({"video_id": video_id, "status": "already_recorded"})
                continue
            if not already_recorded:
                patch_metadata = {key: item.get(key) for key in (
                    "set_id", "patch_id", "patch_status", "ruleset_id",
                ) if item.get(key) is not None}
                if doc.get("schema") == "tft.evidence.manifest.v2" or patch_metadata:
                    proposed_entry = crops.evidence_entry(
                        video, split=split, patch=patch, source=canonical_url, digest=digest,
                        drive_id="preflight", video_id=video_id, canonical_url=canonical_url,
                        **patch_metadata,
                    )
                    proposed_doc = {**doc, "entries": [*doc["entries"], proposed_entry]}
                    if patch_metadata:
                        proposed_doc["schema"] = "tft.evidence.manifest.v2"
                    errors = drive_manifest.validate_manifest_doc(proposed_doc, registry_path=patch_registry_path)
                    if errors:
                        deferred_error = ValueError(
                            f"Invalid v2 {split} entry before Drive upload: {', '.join(errors)}"
                        )
                        break
                    if extract_crops and patch_metadata:
                        patch_status = patch_metadata.get("patch_status")
                        if patch_status not in {"resolved", "pinned"}:
                            deferred_error = ValueError(
                                f"Invalid {split} entry for crop extraction before Drive upload: "
                                f"patch_status={patch_status!r} must be resolved or pinned"
                            )
                            break
                drive_id = drive_manifest.upload_to_drive(video, folder_id)
                entry = crops.evidence_entry(
                    video, split=split, patch=patch, source=canonical_url, digest=digest,
                    drive_id=drive_id, video_id=video_id, canonical_url=canonical_url,
                    **patch_metadata,
                )
                crops.append_entry(manifest_path, doc, entry, registry_path=patch_registry_path)
                known_hashes.add(digest)

            known_aliases.update(aliases)
            advance_queue(queue_path, item, split, "uploaded")
            results.append({"video_id": video_id, "status": "uploaded"})
            if extract_crops:
                crop_jobs.append((video, canonical_url, video_id, patch, item))

    # The extractor takes the same writer lock and checks sealed provenance again.
    crop_kwargs: dict = {}
    if crop_interval_sec != 10:
        crop_kwargs["interval_seconds"] = crop_interval_sec
    if max_crops_per_vod is not None:
        crop_kwargs["max_crops"] = max_crops_per_vod
    for video, canonical_url, video_id, patch, source_metadata in crop_jobs:
        try:
            patch_metadata = {key: source_metadata[key] for key in (
                "set_id", "patch_id", "patch_status", "ruleset_id", "lexicon_path", "lexicon_sha256",
            ) if source_metadata.get(key) is not None}
            crops.extract_hud_crops(
                video, crops_dir, canonical_url=canonical_url, video_id=video_id, patch=patch,
                manifest_dir=manifest_dir, config_path=config_path, patch_registry_path=patch_registry_path,
                **patch_metadata, **crop_kwargs,
            )
        except Exception as exc:
            crop_errors.append({"video_id": video_id, "canonical_url": canonical_url, "error": str(exc)})
            continue
        with crops.evidence_lock(manifest_dir):
            doc = crops.read_manifest(manifest_path, split, registry_path=patch_registry_path)
            for assignment in doc.get("vod_assignments", []):
                if assignment["canonical_url"] == canonical_url:
                    assignment.pop("crops_pending", None)
                    crops.write_json_atomic(manifest_path, doc)
                    break
    if deferred_error is not None:
        raise deferred_error
    return {"split": split, "dry_run": False, "results": results, "crop_errors": crop_errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, default=bridge.DEFAULT_QUEUE_PATH)
    parser.add_argument("--batch-size", type=int, default=5)
    parser.add_argument("--split", choices=SPLIT_FOLDERS, default="calibration")
    parser.add_argument("--staging-dir", type=Path, default=DEFAULT_STAGING_DIR)
    parser.add_argument("--manifest-dir", type=Path, default=drive_manifest.DEFAULT_MANIFEST_DIR)
    parser.add_argument("--config", type=Path, default=drive_manifest.DEFAULT_FOLDERS_CONFIG)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--extract-crops", action="store_true")
    parser.add_argument("--crops-dir", type=Path, default=crops.DEFAULT_CROPS_DIR)
    parser.add_argument("--platform", choices=("youtube", "twitch"), default=None)
    parser.add_argument("--min-duration-sec", type=int, default=None)
    parser.add_argument("--max-duration-sec", type=int, default=None)
    parser.add_argument("--video-ids", type=str, default=None)
    parser.add_argument("--crop-interval-sec", type=float, default=10.0)
    parser.add_argument("--max-crops-per-vod", type=int, default=None)
    parser.add_argument("--patch-registry", type=Path, default=drive_manifest.patch_registry.DEFAULT_REGISTRY)
    args = parser.parse_args(argv)
    try:
        result = process_batch(
            queue_path=args.queue, batch_size=args.batch_size, split=args.split,
            staging_dir=args.staging_dir, manifest_dir=args.manifest_dir, config_path=args.config,
            dry_run=args.dry_run, extract_crops=args.extract_crops, crops_dir=args.crops_dir,
            platform=args.platform, min_duration_sec=args.min_duration_sec,
            max_duration_sec=args.max_duration_sec, video_ids=args.video_ids,
            crop_interval_sec=args.crop_interval_sec, max_crops_per_vod=args.max_crops_per_vod,
            patch_registry_path=args.patch_registry,
        )
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 1 if result.get("crop_errors") else 0


if __name__ == "__main__":
    raise SystemExit(main())
