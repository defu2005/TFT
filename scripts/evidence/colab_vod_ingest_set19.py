#!/usr/bin/env python3
"""Ingest a bounded batch of real Set 19 YouTube VODs directly to Google Drive.

Run this from Colab after mounting Drive. The output directory must be on the
mounted Drive (for example, /content/drive/MyDrive/TFT-Coach-Evidence/vods).
No video is staged on the Colab VM's local disk.
"""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

import drive_manifest
import extract_hud_crops as crops
from vod_intake_collector import canonicalize_vod_url, queue_lock


SPLITS = ("calibration", "holdout-sealed")
VIDEO_FORMAT = "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best"
QUEUE_SCHEMA = "tft.vod.intake.queue.v1"


def read_queue(path: Path) -> list[dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != QUEUE_SCHEMA:
        raise ValueError(f"Invalid VOD intake queue schema: {path}")
    items = doc.get("items")
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError(f"VOD intake queue must contain item objects: {path}")
    for item in items:
        status = item.get("status", "queued")
        if not isinstance(status, str) or status not in {
            "queued", "downloading", "downloaded", "missing_local_file", "failed_upload",
            "skipped_duplicate", "uploaded", "labeled", "verified",
        }:
            raise ValueError(f"Unrecognized VOD queue status {status!r} for {item.get('video_id')}")
    return items


def _manifest_docs(manifest_dir: Path, repo_manifest_dir: Path | None = None) -> list[tuple[Path, dict]]:
    docs = []
    directories = [manifest_dir]
    if repo_manifest_dir is not None:
        if not repo_manifest_dir.is_dir():
            raise ValueError(f"Repository manifest directory does not exist: {repo_manifest_dir}")
        if repo_manifest_dir.resolve() != manifest_dir.resolve():
            directories.append(repo_manifest_dir)
    for directory in directories:
        if not directory.exists():
            continue
        for path in sorted(directory.glob("*.manifest.json")):
            raw_doc = json.loads(path.read_text(encoding="utf-8"))
            declared_split = raw_doc.get("split") if isinstance(raw_doc, dict) else None
            if declared_split not in drive_manifest.VALID_SPLITS:
                raise ValueError(f"Manifest has no supported split declaration: {path}")
            doc = crops.read_manifest(path, declared_split)
            crops.require_real_manifest(doc)
            docs.append((path, doc))
    return docs


def _manifest_identity(doc: dict) -> tuple[set[tuple[str, str]], set[str]]:
    aliases: set[tuple[str, str]] = set()
    hashes: set[str] = set()
    records = [*doc.get("entries", []), *doc.get("vod_assignments", [])]
    for row in records:
        aliases.update(crops.vod_aliases(row))
        for field in ("sha256", "source_sha256"):
            digest = row.get(field)
            if isinstance(digest, str) and digest.strip():
                hashes.add(digest.strip().lower())
    return aliases, hashes


def _canonical_item(item: dict) -> tuple[dict, str, str]:
    url = item.get("canonical_url")
    canonical = canonicalize_vod_url(str(url or ""), reject_shorts=False)
    if not canonical or canonical[0] != "youtube" or item.get("platform") != "youtube":
        raise ValueError(f"Only canonical YouTube VOD queue items are accepted: {item}")
    platform, video_id, canonical_url = canonical
    if item.get("video_id") != video_id:
        raise ValueError(f"Queue video_id does not match canonical YouTube URL: {item}")
    return item, video_id, canonical_url


def select_batch(
    items: list[dict], *, batch_size: int, split: str,
    manifest_docs: list[tuple[Path, dict]], min_duration_sec: int | None = None,
    max_duration_sec: int | None = None, patch: str | None = None,
) -> tuple[list[tuple[dict, str, str]], list[dict]]:
    """Select eligible queue rows, checking all manifests before any download."""
    if split not in SPLITS:
        raise ValueError(f"Unsupported VOD split: {split}")
    if isinstance(batch_size, bool) or batch_size < 1:
        raise ValueError("batch_size must be positive")
    if min_duration_sec is not None and min_duration_sec < 1:
        raise ValueError("min_duration_sec must be positive")
    if max_duration_sec is not None and max_duration_sec < 1:
        raise ValueError("max_duration_sec must be positive")
    if min_duration_sec is not None and max_duration_sec is not None and min_duration_sec > max_duration_sec:
        raise ValueError("min_duration_sec cannot exceed max_duration_sec")

    all_aliases: set[tuple[str, str]] = set()
    opposite_aliases: set[tuple[str, str]] = set()
    for _path, doc in manifest_docs:
        aliases, hashes = _manifest_identity(doc)
        all_aliases.update(aliases)
        declared = doc.get("split")
        if declared in SPLITS and declared != split:
            opposite_aliases.update(aliases)
        if split == "holdout-sealed" and declared in ("calibration", "vods", "ocr-crops"):
            opposite_aliases.update(aliases)

    queue_aliases = [(row, crops.vod_aliases(row)) for row in items]
    selected: list[tuple[dict, str, str]] = []
    skipped: list[dict] = []
    selected_aliases: set[tuple[str, str]] = set()
    for raw in items:
        if raw.get("status", "queued") in ("skipped_duplicate", "uploaded", "labeled", "verified"):
            continue
        if raw.get("status", "queued") not in (
            "queued", "downloading", "downloaded", "missing_local_file", "failed_upload",
        ):
            continue
        if raw.get("platform") != "youtube":
            continue
        duration = raw.get("duration_sec")
        if min_duration_sec is not None or max_duration_sec is not None:
            if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
                continue
            if min_duration_sec is not None and duration < min_duration_sec:
                continue
            if max_duration_sec is not None and duration > max_duration_sec:
                continue
        if patch is not None and str(raw.get("patch") or "").strip() != patch:
            continue
        item, video_id, canonical_url = _canonical_item(raw)
        aliases = crops.vod_aliases({**item, "canonical_url": canonical_url, "video_id": video_id})
        if any(aliases & matched_aliases and row.get("split") not in (None, "", split)
               for row, matched_aliases in queue_aliases):
            raise ValueError(f"split_conflict for YouTube video {video_id} in {split}")
        if aliases & opposite_aliases:
            raise ValueError(f"split_conflict for YouTube video {video_id} in {split}")
        if aliases & all_aliases:
            skipped.append({"video_id": video_id, "canonical_url": canonical_url, "status": "skipped_duplicate", "reason": "manifest_identity"})
            continue
        if aliases & selected_aliases:
            skipped.append({"video_id": video_id, "canonical_url": canonical_url, "status": "skipped_duplicate", "reason": "batch_duplicate"})
            continue
        selected.append((item, video_id, canonical_url))
        selected_aliases.update(aliases)
        if len(selected) >= batch_size:
            break
    return selected, skipped


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_vod(canonical_url: str, dest_path: Path) -> None:
    """Download/merge directly to a mounted Drive path via yt-dlp."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "yt-dlp", "--ignore-config", "--no-playlist", "--continue", "-f", VIDEO_FORMAT,
        "--merge-output-format", "mp4", "-o", str(dest_path), canonical_url,
    ], check=True)


def _set_queue_status(queue_path: Path, selected: dict, split: str, status: str) -> None:
    with queue_lock(queue_path):
        doc = json.loads(queue_path.read_text(encoding="utf-8"))
        wanted = crops.vod_aliases(selected)
        matches = [row for row in doc["items"] if wanted & crops.vod_aliases(row)]
        if not matches:
            raise ValueError(f"Selected VOD is no longer in queue: {selected.get('video_id')}")
        for row in matches:
            if row.get("split") not in (None, "", split):
                raise ValueError(f"split_conflict for video {selected.get('video_id')}")
            row["split"] = split
            row["status"] = status
        crops.write_json_atomic(queue_path, doc)


def _reserve_queue_status_locked(doc: dict, selected: dict, split: str, status: str) -> None:
    """Validate every matching alias and update it while the caller holds queue_lock."""
    wanted = crops.vod_aliases(selected)
    matches = [row for row in doc["items"] if wanted & crops.vod_aliases(row)]
    if not matches:
        raise ValueError(f"Selected VOD is no longer in queue: {selected.get('video_id')}")
    for row in matches:
        if row.get("split") not in (None, "", split):
            raise ValueError(f"split_conflict for video {selected.get('video_id')}")
    for row in matches:
        row["split"] = split
        row["status"] = status


def _new_manifest(split: str) -> dict:
    return {"schema": "tft.evidence.manifest.v1", "split": split, "evidence_kind": "real", "entries": [], "vod_assignments": []}


def ingest_batch(
    *, queue_path: Path, manifest_dir: Path, drive_output_dir: Path,
    split: str = "holdout-sealed", batch_size: int = 10,
    min_duration_sec: int | None = None, max_duration_sec: int | None = None,
    patch: str | None = None, output_receipt: Path | None = None,
    dry_run: bool = False, repo_manifest_dir: Path | None = None,
    continue_on_error: bool = False,
) -> dict:
    """Ingest a bounded queue batch directly into the caller-provided Drive folder."""
    if split not in SPLITS:
        raise ValueError(f"Unsupported VOD split: {split}")
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    lock = nullcontext() if dry_run else crops.evidence_lock(manifest_dir)
    with lock:
        queue_lock_context = nullcontext() if dry_run else queue_lock(queue_path)
        with queue_lock_context:
            items = read_queue(queue_path)
        manifest_docs = _manifest_docs(manifest_dir, repo_manifest_dir)
        selected, skipped = select_batch(
            items, batch_size=batch_size, split=split, manifest_docs=manifest_docs,
            min_duration_sec=min_duration_sec, max_duration_sec=max_duration_sec, patch=patch,
        )
        if dry_run:
            receipt = {"schema": "tft.colab.vod-ingest.receipt.v1", "split": split, "dry_run": True,
                       "results": [dict(video_id=vid, canonical_url=url, status="dry_run_ready") for _, vid, url in selected],
                       "skipped": skipped}
            if output_receipt:
                crops.write_json_atomic(output_receipt, receipt)
            return receipt

        drive_output_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = manifest_dir / f"{split}.manifest.json"
        current = next((doc for path, doc in manifest_docs if path == manifest_path), None)
        if current is None and not manifest_path.exists() and repo_manifest_dir is not None:
            repo_path = repo_manifest_dir / f"{split}.manifest.json"
            current = next((doc for path, doc in manifest_docs if path == repo_path), None)
        if current is None:
            current = _new_manifest(split)
        if current.get("evidence_kind") != "real":
            raise ValueError("Cannot append real evidence to a synthetic manifest")
        known_aliases: set[tuple[str, str]] = set()
        known_hashes: set[str] = set()
        opposite_hashes: set[str] = set()
        for _path, doc in manifest_docs:
            aliases, hashes = _manifest_identity(doc)
            known_aliases.update(aliases)
            known_hashes.update(hashes)
            if doc.get("split") in SPLITS and doc.get("split") != split:
                opposite_hashes.update(hashes)
            if split == "holdout-sealed" and doc.get("split") in ("calibration", "vods", "ocr-crops"):
                opposite_hashes.update(hashes)
        for row in skipped:
            if row.get("reason") == "batch_duplicate":
                continue
            item_match = next(
                (item for item in items if item.get("platform") == "youtube" and item.get("video_id") == row["video_id"]),
                None,
            )
            if item_match is not None:
                _set_queue_status(queue_path, item_match, split, "skipped_duplicate")
        results = list(skipped)

        def _build_receipt() -> dict:
            return {
                "schema": "tft.colab.vod-ingest.receipt.v1",
                "split": split,
                "dry_run": False,
                "completed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "drive_output_dir": str(drive_output_dir),
                "results": results,
            }

        def _persist_receipt() -> None:
            if output_receipt:
                crops.write_json_atomic(output_receipt, _build_receipt())

        if results:
            _persist_receipt()

        for item, video_id, canonical_url in selected:
            destination = drive_output_dir / f"youtube-{video_id}.mp4"
            staging_path = destination.with_name(f".downloading-{destination.name}")
            patch_value = str(patch or item.get("patch") or "19.x").strip() or "19.x"
            if not patch_value:
                raise ValueError("Patch metadata is required for real evidence")
            patch_metadata = {
                key: item.get(key)
                for key in ("set_id", "patch_id", "patch_status", "ruleset_id")
                if item.get(key) is not None
            }
            proposed_entry = {
                "file_name": destination.name, "sha256": "0" * 64, "size_bytes": 1,
                "split": split, "evidence_kind": "real", "patch": patch_value,
                "source": canonical_url, "canonical_url": canonical_url, "video_id": video_id,
                "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "drive_file_id": f"mounted-drive:{destination}", **patch_metadata,
            }
            proposed_doc = {**current, "entries": [*current.get("entries", []), proposed_entry]}
            holdout_v2_safe = (
                current.get("schema") == "tft.evidence.manifest.v2"
                or not current.get("entries")
                or all(all(field in entry for field in ("patch_id", "patch_status", "ruleset_id"))
                       for entry in current.get("entries", []))
            )
            if current.get("schema") == "tft.evidence.manifest.v2" or (
                patch_metadata and (split != "holdout-sealed" or holdout_v2_safe)
            ):
                proposed_doc["schema"] = "tft.evidence.manifest.v2"
            errors = drive_manifest.validate_manifest_doc(proposed_doc)
            if patch_metadata and proposed_doc.get("schema") != "tft.evidence.manifest.v2":
                v2_probe = {
                    "schema": "tft.evidence.manifest.v2",
                    "split": split,
                    "evidence_kind": "real",
                    "entries": [proposed_entry],
                }
                errors = [*errors, *drive_manifest.validate_manifest_doc(v2_probe)]
            if errors:
                raise ValueError("Invalid evidence entry: " + "; ".join(errors))

            had_complete_file = destination.is_file() and destination.stat().st_size > 0
            source_path = destination if had_complete_file else staging_path
            try:
                if not had_complete_file:
                    if destination.is_file() and destination.stat().st_size == 0:
                        destination.unlink(missing_ok=True)
                    if staging_path.exists():
                        staging_path.unlink(missing_ok=True)
                    download_vod(canonical_url, staging_path)
                if not source_path.is_file() or source_path.stat().st_size == 0:
                    raise RuntimeError(f"yt-dlp did not produce a non-empty video: {source_path}")
            except (subprocess.SubprocessError, OSError, RuntimeError) as exc:
                cleanup_error = None
                if not had_complete_file:
                    try:
                        staging_path.unlink(missing_ok=True)
                    except OSError as unlink_exc:
                        cleanup_error = str(unlink_exc)
                if not continue_on_error:
                    if cleanup_error:
                        raise RuntimeError(f"{exc} (cleanup failed: {cleanup_error})") from exc
                    raise
                error_detail = f"{exc} (cleanup failed: {cleanup_error})" if cleanup_error else str(exc)
                results.append({
                    "video_id": video_id,
                    "canonical_url": canonical_url,
                    "status": "failed_download",
                    "error": error_detail,
                })
                _persist_receipt()
                continue
            digest = sha256_file(source_path)
            size_bytes = source_path.stat().st_size
            if digest in known_hashes:
                if not had_complete_file:
                    try:
                        staging_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                if digest in opposite_hashes:
                    raise ValueError(f"split_conflict for video {video_id}: downloaded SHA-256 is already assigned to the opposite split")
                results.append({"video_id": video_id, "canonical_url": canonical_url,
                                "status": "skipped_duplicate", "reason": "manifest_sha256"})
                _set_queue_status(queue_path, item, split, "skipped_duplicate")
                _persist_receipt()
                continue
            entry = {
                "file_name": destination.name, "sha256": digest, "size_bytes": size_bytes,
                "split": split, "evidence_kind": "real", "patch": patch_value,
                "source": canonical_url, "canonical_url": canonical_url, "video_id": video_id,
                "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                # Mounted Drive exposes file paths rather than Drive API IDs.
                "drive_file_id": f"mounted-drive:{destination}",
                "storage_path": str(destination),
                **patch_metadata,
            }
            updated = {**current, "entries": [*current.get("entries", []), entry]}
            if proposed_doc.get("schema") == "tft.evidence.manifest.v2":
                updated["schema"] = "tft.evidence.manifest.v2"
            errors = drive_manifest.validate_manifest_doc(updated)
            if errors:
                if not had_complete_file:
                    staging_path.unlink(missing_ok=True)
                raise ValueError("Invalid evidence entry: " + "; ".join(errors))
            if not had_complete_file:
                staging_path.replace(destination)
            manifest_dir.mkdir(parents=True, exist_ok=True)
            with queue_lock(queue_path):
                queue_doc = json.loads(queue_path.read_text(encoding="utf-8"))
                _reserve_queue_status_locked(queue_doc, item, split, "uploaded")
                crops.write_json_atomic(manifest_path, updated)
                crops.write_json_atomic(queue_path, queue_doc)
            current = updated
            known_aliases.update(crops.vod_aliases(entry))
            known_hashes.add(digest)
            results.append({"video_id": video_id, "canonical_url": canonical_url, "status": "ingested",
                            "sha256": digest, "size_bytes": size_bytes,
                            "drive_path": str(destination)})
            _persist_receipt()

    receipt = _build_receipt()
    _persist_receipt()
    return receipt


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--manifest-dir", type=Path, required=True)
    parser.add_argument("--repo-manifest-dir", type=Path)
    parser.add_argument("--drive-output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=SPLITS, default="holdout-sealed")
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--min-duration-sec", type=int)
    parser.add_argument("--max-duration-sec", type=int)
    parser.add_argument("--patch")
    parser.add_argument("--output-receipt", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Record failed per-VOD downloads in the receipt and continue remaining items in the batch.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = ingest_batch(
            queue_path=args.queue, manifest_dir=args.manifest_dir,
            drive_output_dir=args.drive_output_dir, repo_manifest_dir=args.repo_manifest_dir, split=args.split,
            batch_size=args.batch_size, min_duration_sec=args.min_duration_sec,
            max_duration_sec=args.max_duration_sec, patch=args.patch,
            output_receipt=args.output_receipt, dry_run=args.dry_run,
            continue_on_error=args.continue_on_error,
        )
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
