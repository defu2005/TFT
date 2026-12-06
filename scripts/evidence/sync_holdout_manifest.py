#!/usr/bin/env python3
"""Sync Drive-exported holdout-sealed manifests into the repo cleanly (CODEX-2).

Validates schema `tft.evidence.manifest.v1`, enforces `split == "holdout-sealed"` and
`evidence_kind == "real"`, verifies 100% disjointness against calibration and
ocr-crops manifests, merges new real entries without duplicates or data loss, and
atomically updates `compute-queue/vod-intake/queue.json`.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, nullcontext
import json
from pathlib import Path
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import drive_manifest  # noqa: E402
import extract_hud_crops as crops  # noqa: E402
from vod_intake_collector import DEFAULT_OUTPUT_PATH as DEFAULT_QUEUE_PATH  # noqa: E402
from vod_intake_collector import queue_lock, write_json_atomic  # noqa: E402

REQUIRED_SCHEMA = "tft.evidence.manifest.v1"
REQUIRED_SPLIT = "holdout-sealed"
REQUIRED_EVIDENCE_KIND = "real"
PRESERVED_TERMINAL_STATUSES = frozenset({"labeled", "verified"})


class HoldoutSyncError(ValueError):
    """Raised when a Drive holdout manifest violates schema or isolation invariants."""


def _load_json_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"{label} not found: {path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HoldoutSyncError(f"Failed to parse {label} ({path}): {exc}") from exc
    if not isinstance(doc, dict):
        raise HoldoutSyncError(f"{label} ({path}) must be a JSON object.")
    return doc


def _validate_holdout_manifest(doc: dict[str, Any], label: str) -> None:
    if doc.get("schema") != REQUIRED_SCHEMA:
        raise HoldoutSyncError(
            f"{label} must use schema {REQUIRED_SCHEMA!r}, got {doc.get('schema')!r}."
        )
    if doc.get("split") != REQUIRED_SPLIT:
        raise HoldoutSyncError(
            f"{label} must use split {REQUIRED_SPLIT!r}, got {doc.get('split')!r}."
        )
    if doc.get("evidence_kind") != REQUIRED_EVIDENCE_KIND:
        raise HoldoutSyncError(
            f"{label} must use evidence_kind {REQUIRED_EVIDENCE_KIND!r}, "
            f"got {doc.get('evidence_kind')!r} (synthetic != real)."
        )
    errors = drive_manifest.validate_manifest_doc(doc)
    if errors:
        raise HoldoutSyncError(f"{label} failed manifest invariants: " + "; ".join(errors))


def _manifest_identity_index(doc: dict[str, Any], label: str = "reference manifest") -> tuple[set[str], set[tuple[str, str]]]:
    hashes: set[str] = set()
    aliases: set[tuple[str, str]] = set()
    for field in ("entries", "vod_assignments"):
        if field not in doc:
            if field == "entries":
                raise HoldoutSyncError(f"{label} must contain an 'entries' list.")
            continue
        rows = doc.get(field)
        if not isinstance(rows, list):
            raise HoldoutSyncError(f"{label} field '{field}' must be a list.")
        for row in rows:
            if not isinstance(row, dict):
                raise HoldoutSyncError(f"{label} field '{field}' contains a non-object row.")
            aliases.update(crops.vod_aliases(row))
            for key in ("sha256", "source_sha256"):
                raw = row.get(key)
                if isinstance(raw, str) and raw.strip():
                    hashes.add(raw.strip().lower())
    return hashes, aliases


def _collect_assignments(doc: dict[str, Any], label: str) -> list[dict[str, Any]]:
    if "vod_assignments" not in doc:
        return []
    assignments = doc.get("vod_assignments")
    if not isinstance(assignments, list) or any(not isinstance(row, dict) for row in assignments):
        raise HoldoutSyncError(f"{label} field 'vod_assignments' must be a list of objects.")
    return list(assignments)


def _merge_duplicate_metadata(existing: dict[str, Any], incoming: dict[str, Any], sha: str) -> dict[str, Any]:
    merged = dict(existing)
    for key in ("video_id", "canonical_url"):
        old_val = merged.get(key)
        new_val = incoming.get(key)
        if old_val and new_val and old_val != new_val:
            raise HoldoutSyncError(
                f"Holdout {key} conflict for sha256={sha}: {old_val!r} != {new_val!r}."
            )
        if not old_val and new_val:
            merged[key] = new_val
    return merged


def _check_disjointness(
    rows: list[dict[str, Any]],
    ref_hashes: set[str],
    ref_aliases: set[tuple[str, str]],
    ref_label: str,
) -> None:
    for idx, entry in enumerate(rows):
        sha = str(entry.get("sha256") or "").strip().lower()
        src_sha = str(entry.get("source_sha256") or "").strip().lower()
        if sha and sha in ref_hashes:
            raise HoldoutSyncError(
                f"Disjointness violation against {ref_label}: entries[{idx}] sha256={sha} overlaps."
            )
        if src_sha and src_sha in ref_hashes:
            raise HoldoutSyncError(
                f"Disjointness violation against {ref_label}: entries[{idx}] source_sha256={src_sha} overlaps."
            )
        entry_aliases = crops.vod_aliases(entry)
        overlap = sorted(entry_aliases & ref_aliases)
        if overlap:
            raise HoldoutSyncError(
                f"Disjointness violation against {ref_label}: entries[{idx}] alias {overlap[0]} overlaps."
            )


def _update_queue_doc(
    queue_doc: dict[str, Any],
    synced_entries: list[dict[str, Any]],
) -> tuple[dict[str, Any], int]:
    items = queue_doc.get("items")
    if not isinstance(items, list):
        raise HoldoutSyncError("Queue JSON must contain an 'items' list.")

    alias_to_entry_id: list[set[tuple[str, str]]] = [
        crops.vod_aliases(entry) for entry in synced_entries
    ]
    all_synced_aliases = set().union(*alias_to_entry_id) if alias_to_entry_id else set()

    updated_items: list[dict[str, Any]] = []
    matched_count = 0
    for row in items:
        if not isinstance(row, dict):
            updated_items.append(row)
            continue
        row_aliases = crops.vod_aliases(row)
        if row_aliases & all_synced_aliases:
            existing_split = row.get("split")
            if existing_split not in (None, "", REQUIRED_SPLIT):
                raise HoldoutSyncError(
                    f"Queue split conflict for video {row.get('video_id')!r}: "
                    f"found {existing_split!r}, expected {REQUIRED_SPLIT!r}."
                )
            new_row = dict(row)
            new_row["split"] = REQUIRED_SPLIT
            if new_row.get("status") not in PRESERVED_TERMINAL_STATUSES:
                new_row["status"] = "uploaded"
            updated_items.append(new_row)
            matched_count += 1
        else:
            updated_items.append(row)

    new_queue = dict(queue_doc)
    new_queue["items"] = updated_items
    return new_queue, matched_count


def sync_holdout_manifest(
    *,
    drive_manifest_path: Path,
    target_manifest_path: Path = drive_manifest.DEFAULT_MANIFEST_DIR / "holdout-sealed.manifest.json",
    calibration_manifest_path: Path = drive_manifest.DEFAULT_MANIFEST_DIR / "calibration.manifest.json",
    ocr_crops_manifest_path: Path = drive_manifest.DEFAULT_MANIFEST_DIR / "ocr-crops.manifest.json",
    queue_path: Path = DEFAULT_QUEUE_PATH,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate, check disjointness, merge holdout entries, and atomically update repo files."""
    drive_doc = _load_json_object(drive_manifest_path, "drive holdout manifest")
    _validate_holdout_manifest(drive_doc, "drive holdout manifest")
    drive_assignments = _collect_assignments(drive_doc, "drive holdout manifest")

    optional_vods = calibration_manifest_path.parent / "vods.manifest.json"
    with ExitStack() as stack:
        if not dry_run:
            lock_dirs = sorted(
                {
                    calibration_manifest_path.parent.resolve(),
                    ocr_crops_manifest_path.parent.resolve(),
                    target_manifest_path.parent.resolve(),
                },
                key=lambda p: str(p).lower(),
            )
            for lock_dir in lock_dirs:
                stack.enter_context(crops.evidence_lock(lock_dir))

        calib_doc = _load_json_object(calibration_manifest_path, "calibration manifest")
        ocr_doc = _load_json_object(ocr_crops_manifest_path, "ocr-crops manifest")
        calib_hashes, calib_aliases = _manifest_identity_index(calib_doc, "calibration manifest")
        ocr_hashes, ocr_aliases = _manifest_identity_index(ocr_doc, "ocr-crops manifest")
        if optional_vods.is_file():
            vods_doc = _load_json_object(optional_vods, "vods manifest")
            vods_hashes, vods_aliases = _manifest_identity_index(vods_doc, "vods manifest")
        else:
            vods_hashes, vods_aliases = set(), set()

        if target_manifest_path.exists():
            target_doc = _load_json_object(target_manifest_path, "target holdout manifest")
            _validate_holdout_manifest(target_doc, "target holdout manifest")
        else:
            target_doc = {
                "schema": REQUIRED_SCHEMA,
                "split": REQUIRED_SPLIT,
                "evidence_kind": REQUIRED_EVIDENCE_KIND,
                "entries": [],
            }

        target_assignments = _collect_assignments(target_doc, "target holdout manifest")
        existing_entries = [dict(row) for row in target_doc["entries"]]
        drive_entries = list(drive_doc["entries"])

        all_incoming = [*drive_entries, *drive_assignments]
        all_existing = [*existing_entries, *target_assignments]
        _check_disjointness(all_incoming, calib_hashes, calib_aliases, "calibration.manifest.json")
        _check_disjointness(all_incoming, ocr_hashes, ocr_aliases, "ocr-crops.manifest.json")
        _check_disjointness(all_existing, calib_hashes, calib_aliases, "calibration.manifest.json")
        _check_disjointness(all_existing, ocr_hashes, ocr_aliases, "ocr-crops.manifest.json")
        if vods_hashes or vods_aliases:
            _check_disjointness(all_incoming, vods_hashes, vods_aliases, "vods.manifest.json")
            _check_disjointness(all_existing, vods_hashes, vods_aliases, "vods.manifest.json")

        existing_index_by_sha: dict[str, int] = {}
        existing_alias_to_sha: dict[tuple[str, str], str] = {}
        for idx, entry in enumerate(existing_entries):
            sha = str(entry["sha256"]).strip().lower()
            if sha in existing_index_by_sha:
                raise HoldoutSyncError(f"Duplicate sha256={sha} in existing holdout manifest.")
            existing_index_by_sha[sha] = idx
            for alias in crops.vod_aliases(entry):
                prior_sha = existing_alias_to_sha.get(alias)
                if prior_sha is not None and prior_sha != sha:
                    raise HoldoutSyncError(
                        f"Existing holdout alias conflict for {alias}: sha256={prior_sha} != {sha}."
                    )
                existing_alias_to_sha[alias] = sha

        added_entries: list[dict[str, Any]] = []
        seen_drive_shas: set[str] = set()
        skipped_duplicates = 0
        for entry in drive_entries:
            sha = str(entry["sha256"]).strip().lower()
            if sha in seen_drive_shas:
                raise HoldoutSyncError(f"Duplicate sha256={sha} in incoming drive holdout manifest.")
            seen_drive_shas.add(sha)
            entry_aliases = crops.vod_aliases(entry)
            for alias in entry_aliases:
                prior_sha = existing_alias_to_sha.get(alias)
                if prior_sha is not None and prior_sha != sha:
                    raise HoldoutSyncError(
                        f"Holdout alias conflict for {alias}: existing sha256={prior_sha} != incoming {sha}."
                    )
            if sha in existing_index_by_sha:
                existing_idx = existing_index_by_sha[sha]
                updated_existing = _merge_duplicate_metadata(existing_entries[existing_idx], entry, sha)
                existing_entries[existing_idx] = updated_existing
                for alias in crops.vod_aliases(updated_existing):
                    existing_alias_to_sha[alias] = sha
                skipped_duplicates += 1
                continue
            normalized = dict(entry)
            normalized["sha256"] = sha
            added_entries.append(normalized)
            for alias in entry_aliases:
                existing_alias_to_sha[alias] = sha

        added_entries.sort(
            key=lambda e: (str(e.get("recorded_at") or ""), str(e.get("file_name") or ""), str(e["sha256"]))
        )
        merged_doc = dict(target_doc)
        merged_doc["entries"] = [*existing_entries, *added_entries]
        _validate_holdout_manifest(merged_doc, "merged holdout manifest")

        q_lock = nullcontext() if dry_run else queue_lock(queue_path)
        with q_lock:
            queue_doc = _load_json_object(queue_path, "VOD intake queue")
            new_queue, queue_updated = _update_queue_doc(queue_doc, [*merged_doc["entries"], *drive_entries])

            if not dry_run:
                target_manifest_path.parent.mkdir(parents=True, exist_ok=True)
                write_json_atomic(target_manifest_path, merged_doc)
                write_json_atomic(queue_path, new_queue)

    return {
        "schema": "tft.evidence.holdout-sync.v1",
        "dry_run": dry_run,
        "target_manifest": str(target_manifest_path),
        "queue_path": str(queue_path),
        "existing_entries": len(existing_entries),
        "added_entries": len(added_entries),
        "skipped_duplicates": skipped_duplicates,
        "total_entries": len(merged_doc["entries"]),
        "queue_updated_items": queue_updated,
        "disjoint_verified": True,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--drive-manifest",
        type=Path,
        required=True,
        help="Path to Drive-exported holdout-sealed.manifest.json",
    )
    parser.add_argument(
        "--target-manifest",
        type=Path,
        default=drive_manifest.DEFAULT_MANIFEST_DIR / "holdout-sealed.manifest.json",
    )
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
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE_PATH)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = sync_holdout_manifest(
            drive_manifest_path=args.drive_manifest,
            target_manifest_path=args.target_manifest,
            calibration_manifest_path=args.calibration_manifest,
            ocr_crops_manifest_path=args.ocr_crops_manifest,
            queue_path=args.queue,
            dry_run=args.dry_run,
        )
    except (FileNotFoundError, HoldoutSyncError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
