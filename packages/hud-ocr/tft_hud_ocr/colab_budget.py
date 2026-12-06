"""Finite Colab Pro GPU Budget & Evidence Split Guard for HUD OCR Calibration (Wave 5B)."""

from __future__ import annotations

import json
import os
import pathlib
import time
from typing import Any, Callable


ALLOWED_CALIBRATION_SPLITS = ("calibration", "vods", "ocr-crops", "labels")


class PolicyViolationError(ValueError):
    """Raised when synthetic/real separation or holdout-sealed split guards are violated."""


def auto_disconnect_colab() -> bool:
    """Release Colab Pro GPU runtime immediately when finished; safe no-op off Colab."""
    try:
        from google.colab import runtime  # type: ignore

        runtime.unassign()
        return True
    except Exception:
        return False


class GpuBudgetGuard:
    """Enforces finite GPU budget, CPU-side sha256 dedup, and auto-checkpointing."""

    def __init__(
        self,
        *,
        max_gpu_minutes: float = 30.0,
        checkpoint_every_batches: int = 1,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if max_gpu_minutes <= 0:
            raise ValueError("max_gpu_minutes must be > 0")
        if checkpoint_every_batches < 1:
            raise ValueError("checkpoint_every_batches must be >= 1")
        self.max_gpu_minutes = max_gpu_minutes
        self.checkpoint_every_batches = checkpoint_every_batches
        self._clock = clock or time.monotonic
        self._start_sec: float | None = None

    def start(self) -> None:
        self._start_sec = self._clock()

    def elapsed_minutes(self) -> float:
        if self._start_sec is None:
            return 0.0
        return max(0.0, (self._clock() - self._start_sec) / 60.0)

    def should_stop(self) -> bool:
        return self.elapsed_minutes() >= self.max_gpu_minutes

    @staticmethod
    def prepare_calibration_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Validate split/evidence invariants and deduplicate by sha256 on CPU before touching GPU."""
        seen_hashes: set[str] = set()
        seen_kinds: set[str] = set()
        deduped: list[dict[str, Any]] = []

        for idx, entry in enumerate(entries):
            split = str(entry.get("split") or "").strip().lower().replace("_", "-")
            if split == "holdout-sealed":
                raise PolicyViolationError(
                    f"entries[{idx}]: holdout-sealed data is forbidden during calibration/training."
                )
            if split not in ALLOWED_CALIBRATION_SPLITS:
                raise PolicyViolationError(
                    f"entries[{idx}]: invalid calibration split '{entry.get('split')}' (expected {ALLOWED_CALIBRATION_SPLITS})."
                )
            kind = str(entry.get("evidence_kind") or "").strip()
            if kind not in ("real", "synthetic"):
                raise PolicyViolationError(f"entries[{idx}]: invalid evidence_kind '{kind}'.")
            seen_kinds.add(kind)
            if len(seen_kinds) > 1:
                raise PolicyViolationError(
                    f"Dataset mixes evidence_kind={sorted(seen_kinds)}; synthetic and real must stay separate."
                )
            sha = str(entry.get("sha256") or "").strip().lower()
            if not sha:
                raise PolicyViolationError(f"entries[{idx}]: missing sha256 for CPU deduplication.")
            if sha in seen_hashes:
                continue
            seen_hashes.add(sha)
            deduped.append(entry)

        return deduped

    def checkpoint_if_due(
        self,
        batch_idx: int,
        checkpoint_dir: pathlib.Path | str,
        metrics: dict[str, Any],
        *,
        force: bool = False,
    ) -> pathlib.Path | None:
        if not force and batch_idx % self.checkpoint_every_batches != 0 and not self.should_stop():
            return None
        ckpt_root = pathlib.Path(checkpoint_dir)
        ckpt_root.mkdir(parents=True, exist_ok=True)
        out_path = ckpt_root / f"ckpt-batch-{batch_idx}.json"
        tmp_path = out_path.with_suffix(".tmp")
        payload = {
            "batch_idx": batch_idx,
            "elapsed_gpu_minutes": round(self.elapsed_minutes(), 4),
            "max_gpu_minutes": self.max_gpu_minutes,
            "stopped_on_budget": self.should_stop(),
            "metrics": metrics,
        }
        tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_path, out_path)
        return out_path
