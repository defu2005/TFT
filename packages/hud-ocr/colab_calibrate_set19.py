"""Run Set 19 HUD OCR confidence calibration with a Colab time budget.

Manifest entries may include a Tesseract confidence (0?100) and a boolean
correctness label. Entries without either field contribute to progress only.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from tft_hud_ocr.colab_budget import GpuBudgetGuard, auto_disconnect_colab


def load_entries(manifest):
    with manifest.open(encoding="utf-8") as handle:
        document = json.load(handle)
    entries = document.get("entries") if isinstance(document, dict) else document
    if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
        raise ValueError("Manifest must be a list of objects or an object with an entries list.")
    return GpuBudgetGuard.prepare_calibration_entries(entries)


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


def run_calibration(observations, guard, batch_size, checkpoint_dir):
    correct_counts = [0] * 101
    incorrect_counts = [0] * 101
    processed = 0
    guard.start()
    for batch_idx, start in enumerate(range(0, len(observations), batch_size), 1):
        if guard.should_stop():
            break
        for observation in observations[start:start + batch_size]:
            if guard.should_stop():
                break
            if observation is not None:
                confidence, correct = observation
                counts = correct_counts if correct else incorrect_counts
                counts[confidence] += 1
            processed += 1

        guard.checkpoint_if_due(batch_idx, checkpoint_dir, {
            "processed_entries": processed,
            "total_entries": len(observations),
            "labeled_entries": sum(correct_counts) + sum(incorrect_counts),
            "confidence_threshold": best_threshold(correct_counts, incorrect_counts),
        })

    return processed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="Calibration manifest JSON")
    parser.add_argument("--max-gpu-minutes", type=float, default=25)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--checkpoint-dir", type=Path, default=Path("checkpoints"))
    parser.add_argument("--dry-run", action="store_true", help="Validate and deduplicate on CPU")
    parser.add_argument("--no-disconnect", action="store_true", help="Leave runtime cleanup to the caller")
    args = parser.parse_args(argv)

    try:
        if not math.isfinite(args.max_gpu_minutes) or args.max_gpu_minutes <= 0:
            parser.error("--max-gpu-minutes must be finite and greater than zero")
        if args.batch_size < 1:
            parser.error("--batch-size must be at least 1")

        entries = load_entries(args.manifest)
        observations = [read_observation(entry) for entry in entries]
        if args.dry_run:
            print(f"Dry run: {len(entries)} unique calibration entries.")
            return 0

        guard = GpuBudgetGuard(max_gpu_minutes=args.max_gpu_minutes)
        processed = run_calibration(observations, guard, args.batch_size, args.checkpoint_dir)
        print(f"Processed {processed} of {len(entries)} unique calibration entries.")
        return 0
    except (OSError, ValueError) as exc:
        print(f"Calibration failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if not args.no_disconnect:
            auto_disconnect_colab()


if __name__ == "__main__":
    sys.exit(main())
