"""Run Set 19 HUD OCR confidence calibration with a Colab time budget.

Manifest entries may include a Tesseract confidence (0?100) and a boolean
correctness label. Entries without either field contribute to progress only.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

from tft_hud_ocr.colab_budget import (
    ALLOWED_CALIBRATION_SPLITS, GpuBudgetGuard, PolicyViolationError, auto_disconnect_colab,
)

SHA256 = re.compile(r"[0-9a-f]{64}", re.IGNORECASE)


def read_manifest(manifest):
    with manifest.open(encoding="utf-8") as handle:
        document = json.load(handle)
    entries = document.get("entries") if isinstance(document, dict) else document
    if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
        raise ValueError("Manifest must be a list of objects or an object with an entries list.")
    metadata = document if isinstance(document, dict) else {}
    return entries, metadata


def validate_verdict(entry, *, inherited=None):
    fields = ("status", "verdict")
    if (
        inherited is not None
        and all(entry.get(field) is None for field in fields)
        and not any(inherited.get(field) == "PROMOTE_CANONICAL" for field in fields)
    ):
        raise PolicyViolationError("Labels manifest entries require explicit PROMOTE_CANONICAL status/verdict")
    for field in fields:
        if field in entry and entry[field] != "PROMOTE_CANONICAL":
            raise PolicyViolationError(f"Label {field} must be PROMOTE_CANONICAL, got {entry[field]!r}.")


def validate_metadata(entry, splits):
    if "split" in entry and entry["split"] not in splits:
        raise PolicyViolationError(f"Invalid split {entry['split']!r}, expected one of {splits}.")
    if "evidence_kind" in entry and entry["evidence_kind"] != "real":
        raise PolicyViolationError(f"Expected real evidence, got evidence_kind={entry['evidence_kind']!r}.")


def load_entries(manifest):
    entries, metadata = read_manifest(manifest)
    validate_metadata(metadata, ALLOWED_CALIBRATION_SPLITS)
    labels_manifest = metadata.get("split") == "labels"
    if labels_manifest:
        validate_verdict(metadata)
        for entry in entries:
            entry.setdefault("split", "labels")
    deduped = GpuBudgetGuard.prepare_calibration_entries(entries)
    for entry in entries:
        kind = entry.get("evidence_kind")
        if not isinstance(kind, str) or kind.strip() != "real":
            raise PolicyViolationError("Synthetic evidence is forbidden during calibration.")
        split = str(entry.get("split") or "").strip().lower().replace("_", "-")
        if labels_manifest or split == "labels":
            validate_verdict(entry, inherited=metadata)
            if not labels_manifest:
                validate_verdict(metadata)
        elif "status" in entry or "verdict" in entry:
            validate_verdict(entry)
    return deduped


def manifest_sha256(value, field):
    if not isinstance(value, str) or SHA256.fullmatch(value) is None:
        raise ValueError(f"{field} must be a 64-character SHA-256 digest.")
    return value.lower()


def read_join_manifest(path, split):
    entries, metadata = read_manifest(path)
    validate_metadata(metadata, (split,))
    for entry in entries:
        validate_metadata(entry, (split,))
        if entry.get("split") != split or entry.get("evidence_kind") != "real":
            raise PolicyViolationError(f"{path}: entries must declare split={split!r} and real evidence.")
        manifest_sha256(entry.get("sha256"), "sha256")
        if split == "labels":
            validate_verdict(entry, inherited=metadata)
    if split == "labels":
        validate_verdict(metadata)
    return entries


def load_joined_entries(crops_manifest, labels_manifest):
    """Join label observations to crop digests. Labels may carry their own sha256."""
    crops = read_join_manifest(crops_manifest, "ocr-crops")
    labels = read_join_manifest(labels_manifest, "labels")

    crops_by_sha = {}
    for crop in crops:
        if "status" in crop or "verdict" in crop:
            validate_verdict(crop)
        digest = crop["sha256"].lower()
        previous = crops_by_sha.setdefault(digest, crop.copy())
        for field in ("confidence", "correct"):
            if field in crop:
                value = previous.setdefault(field, crop[field])
                if value != crop[field]:
                    raise ValueError(f"Conflicting {field} values for crop {digest}.")

    joined = []
    observations = {}
    for label in labels:
        digest = manifest_sha256(label.get("crop_sha256", label["sha256"]), "crop_sha256")
        if digest not in crops_by_sha:
            raise ValueError(f"Label has no matching crop for sha256 {digest}.")
        entry = {**crops_by_sha[digest], "split": "calibration"}
        for key in ("confidence", "correct"):
            if key in label:
                if key in entry and entry[key] != label[key]:
                    raise ValueError(f"Conflicting {key} between crop and label for {digest}.")
                entry[key] = label[key]
        observation = read_observation(entry)
        raw_obs = None if observation is None else (float(entry["confidence"]), entry["correct"])
        if observations.setdefault(digest, raw_obs) != raw_obs:
            raise ValueError(f"Conflicting label observations for crop {digest}.")
        joined.append(entry)

    return GpuBudgetGuard.prepare_calibration_entries(joined)


def read_observation(entry):
    if "confidence" not in entry and "correct" not in entry:
        return None
    confidence, correct = entry.get("confidence"), entry.get("correct")
    if type(confidence) not in (int, float) or not 0 <= confidence <= 100:
        raise ValueError("Calibration confidence must be a number between 0 and 100.")
    if not isinstance(correct, bool):
        raise ValueError("Labeled calibration entries must have a boolean correct field.")
    return int(confidence), correct


def best_threshold(correct_counts, incorrect_counts):
    correct_total = sum(correct_counts)
    incorrect_total = sum(incorrect_counts)
    if not correct_total or not incorrect_total:
        return None

    accepted_correct = correct_total
    rejected_incorrect = 0
    best_score, threshold = -1, None
    for cutoff, (correct, incorrect) in enumerate(zip(correct_counts, incorrect_counts)):
        # Balanced accuracy with a common denominator. Ties favor the higher cutoff.
        score = accepted_correct * incorrect_total + rejected_incorrect * correct_total
        if score >= best_score:
            best_score, threshold = score, cutoff
        accepted_correct -= correct
        rejected_incorrect += incorrect
    return threshold


CKPT_FILE_RE = re.compile(r"ckpt-batch-(\d+)\.json")


def _build_metrics(processed, total_entries, correct_counts, incorrect_counts):
    return {
        "processed_entries": processed,
        "total_entries": total_entries,
        "labeled_entries": sum(correct_counts) + sum(incorrect_counts),
        "confidence_threshold": best_threshold(correct_counts, incorrect_counts),
    }


def _tally_observations(observations):
    correct_counts = [0] * 101
    incorrect_counts = [0] * 101
    for observation in observations:
        if observation is not None:
            confidence, correct = observation
            counts = correct_counts if correct else incorrect_counts
            counts[confidence] += 1
    return correct_counts, incorrect_counts


def load_latest_checkpoint(checkpoint_dir, observations):
    total_entries = len(observations)
    ckpt_root = Path(checkpoint_dir)
    if not ckpt_root.exists():
        return None
    candidates = []
    for path in ckpt_root.iterdir():
        match = CKPT_FILE_RE.fullmatch(path.name)
        if match and path.is_file():
            candidates.append((int(match.group(1)), path))
    if not candidates:
        return None

    batch_idx, latest_path = max(candidates, key=lambda item: item[0])
    payload = json.loads(latest_path.read_text(encoding="utf-8"))
    metrics = payload.get("metrics") if isinstance(payload, dict) else None
    if not isinstance(metrics, dict):
        raise ValueError(f"Checkpoint {latest_path.name} is missing metrics.")
    if metrics.get("total_entries") != total_entries:
        raise ValueError(
            f"Checkpoint total_entries ({metrics.get('total_entries')}) does not match {total_entries}."
        )
    processed = metrics.get("processed_entries")
    if type(processed) is not int or not 0 <= processed <= total_entries:
        raise ValueError(f"Checkpoint processed_entries out of bounds: {processed!r}.")
    correct_counts, incorrect_counts = _tally_observations(observations[:processed])
    if metrics.get("labeled_entries") != sum(correct_counts) + sum(incorrect_counts):
        raise ValueError(f"Checkpoint {latest_path.name} labeled_entries mismatch.")
    if metrics.get("confidence_threshold") != best_threshold(correct_counts, incorrect_counts):
        raise ValueError(f"Checkpoint {latest_path.name} confidence_threshold mismatch.")
    return batch_idx, processed, correct_counts, incorrect_counts


def run_calibration(observations, guard, batch_size, checkpoint_dir, *, resume=False):
    total_entries = len(observations)
    start_batch_idx = 0
    processed = 0
    correct_counts = [0] * 101
    incorrect_counts = [0] * 101
    checkpointed_processed = None

    if resume:
        loaded = load_latest_checkpoint(checkpoint_dir, observations)
        if loaded is not None:
            start_batch_idx, processed, correct_counts, incorrect_counts = loaded
            checkpointed_processed = processed

    guard.start()
    last_batch_idx = start_batch_idx
    stopped = False
    for batch_idx, start in enumerate(
        range(processed, total_entries, batch_size), start_batch_idx + 1,
    ):
        if guard.should_stop():
            stopped = True
            break
        last_batch_idx = batch_idx
        for observation in observations[start:start + batch_size]:
            if guard.should_stop():
                stopped = True
                break
            if observation is not None:
                confidence, correct = observation
                counts = correct_counts if correct else incorrect_counts
                counts[confidence] += 1
            processed += 1

        if guard.checkpoint_if_due(
            batch_idx,
            checkpoint_dir,
            _build_metrics(processed, total_entries, correct_counts, incorrect_counts),
        ) is not None:
            checkpointed_processed = processed

    if (
        (total_entries == 0 and checkpointed_processed is None)
        or processed != checkpointed_processed
        or (stopped and checkpointed_processed is None)
    ):
        guard.checkpoint_if_due(
            last_batch_idx,
            checkpoint_dir,
            _build_metrics(processed, total_entries, correct_counts, incorrect_counts),
            force=True,
        )

    return processed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Calibration manifest JSON")
    parser.add_argument("--crops-manifest", type=Path, help="Real OCR crops manifest JSON")
    parser.add_argument("--labels-manifest", type=Path, help="Real labels manifest JSON keyed by crop_sha256")
    parser.add_argument("--max-gpu-minutes", type=float, default=25)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--checkpoint-dir", type=Path, default=Path("checkpoints"))
    parser.add_argument("--dry-run", action="store_true", help="Validate and deduplicate on CPU")
    parser.add_argument("--resume", action="store_true", help="Resume from latest checkpoint in --checkpoint-dir")
    parser.add_argument("--no-disconnect", action="store_true", help="Leave runtime cleanup to the caller")
    args = parser.parse_args(argv)

    try:
        if not math.isfinite(args.max_gpu_minutes) or args.max_gpu_minutes <= 0:
            parser.error("--max-gpu-minutes must be finite and greater than zero")
        if args.batch_size < 1:
            parser.error("--batch-size must be at least 1")

        if args.manifest and not (args.crops_manifest or args.labels_manifest):
            entries = load_entries(args.manifest)
        elif args.crops_manifest and args.labels_manifest and not args.manifest:
            entries = load_joined_entries(args.crops_manifest, args.labels_manifest)
        else:
            parser.error("provide --manifest or both --crops-manifest and --labels-manifest")
        observations = [read_observation(entry) for entry in entries]
        if args.dry_run:
            print(f"Dry run: {len(entries)} unique calibration entries.")
            return 0

        guard = GpuBudgetGuard(max_gpu_minutes=args.max_gpu_minutes)
        processed = run_calibration(
            observations, guard, args.batch_size, args.checkpoint_dir, resume=args.resume,
        )
        print(f"Processed {processed} of {len(entries)} unique calibration entries.")
        return 0
    except (OSError, ValueError) as exc:
        print(f"Calibration failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if not args.no_disconnect and not args.dry_run:
            auto_disconnect_colab()


if __name__ == "__main__":
    sys.exit(main())
