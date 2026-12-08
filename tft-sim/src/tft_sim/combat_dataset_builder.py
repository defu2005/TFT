"""Build and cross-validate datasets extracted from TFT combat VODs."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any, Mapping, Sequence

from .combat_predictor import (
    CombatOutcomeModel,
    UNKNOWN_POLICY,
    VALID_EVIDENCE_KINDS,
    _finite_number,
    _guard_source_string,
    _guard_source_strings,
    _pos_int,
    _validate_evidence,
    extract_combat_samples_from_vod,
)

_DATASET_SCHEMA = "tft.sim.combat_dataset.v1"
_REPORT_SCHEMA = "tft.sim.combat_cv_report.v1"


def _group_name(value: Any, fallback: str) -> str:
    """Turn a VOD or manifest path into a stable group identifier."""
    if value is None or not str(value).strip():
        return fallback
    raw = str(value)
    _guard_source_string(raw)
    path = Path(raw)
    # A manifest belongs to the VOD folder that contains it.
    if path.suffix:
        return path.parent.name or path.stem or fallback
    return path.stem or path.name or fallback


def _vod_file_group(value: Any, fallback: str) -> str:
    if value is None or not str(value).strip():
        return fallback
    raw = str(value)
    _guard_source_string(raw)
    path = Path(raw)
    return path.stem or path.name or fallback


def _source_payload(source: Mapping[str, Any] | str | Path) -> tuple[Mapping[str, Any], str, str | None]:
    if isinstance(source, Mapping):
        payload = source
        _guard_source_strings(payload)
        source_id = payload.get("source_id")
        _guard_source_string(source_id)
        fallback = str(source_id or "vod")
        group = _vod_file_group(source_id, fallback)
        return payload, group, str(source_id) if source_id is not None else None
    if isinstance(source, (str, Path)):
        path_text = str(source)
        _guard_source_string(path_text)
        path = Path(source)
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, Mapping):
            raise ValueError(f"JSON source {path} must contain an object")
        _guard_source_strings(payload)
        group = _vod_file_group(path, path.stem)
        return payload, group, path.stem
    raise TypeError("each source must be a mapping or JSON path")


def _samples_for_source(
    payload: Mapping[str, Any], group: str, source_id: str | None, evidence_kind: str,
) -> list[dict[str, Any]]:
    # active_learning.v2 batches join otherwise unrelated clip segments. Extract
    # each segment separately so the predictor never pairs across clip boundaries.
    if (
        payload.get("schema") in ("tft.vod.active_learning.v2", "active_learning.v2")
        or isinstance(payload.get("segments"), list)
    ) and isinstance(payload.get("segments"), list):
        result: list[dict[str, Any]] = []
        for index, segment in enumerate(payload["segments"]):
            if not isinstance(segment, Mapping):
                continue
            _guard_source_strings(segment)
            frames = segment.get("frames")
            if not isinstance(frames, list):
                continue
            manifest = segment.get("manifest_path")
            fallback = f"{group}:segment-{index}"
            segment_group = _group_name(manifest, fallback)
            segment_id = str(manifest) if manifest is not None else f"{source_id or group}:segment-{index}"
            clipped = {"frames": frames, "source_id": segment_id}
            result.extend(
                {**sample, "video_group": segment_group}
                for sample in extract_combat_samples_from_vod(
                    clipped, evidence_kind=evidence_kind, source_id=segment_id,
                )
            )
        return result

    # Consensus frames are already one ordered VOD clip. Keep them together as
    # one group, including the 10x summary.consensus_frames format.
    return [
        {**sample, "video_group": group}
        for sample in extract_combat_samples_from_vod(
            payload, evidence_kind=evidence_kind, source_id=source_id or group,
        )
    ]


def build_combat_dataset(
    sources: Sequence[Mapping[str, Any] | str | Path], *, evidence_kind: str = "real",
) -> dict[str, Any]:
    """Extract, group, and deduplicate combat outcome samples."""
    _validate_evidence(evidence_kind)
    if isinstance(sources, (str, bytes, bytearray)) or not isinstance(sources, Sequence):
        raise TypeError("sources must be a sequence of mappings or JSON paths")
    samples: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for source in sources:
        payload, group, source_id = _source_payload(source)
        _guard_source_string(source_id)
        for sample in _samples_for_source(payload, group, source_id, evidence_kind):
            key = (sample["video_group"], sample.get("stage"), sample.get("t_prev"), sample.get("t_cur"))
            if key in seen:
                continue
            seen.add(key)
            samples.append(sample)
    wins = sum(sample.get("outcome") == "win" for sample in samples)
    losses = sum(sample.get("outcome") == "loss" for sample in samples)
    return {
        "schema": _DATASET_SCHEMA,
        "evidence_kind": evidence_kind,
        "unknown_policy": UNKNOWN_POLICY,
        "sample_count": len(samples),
        "win_count": wins,
        "loss_count": losses,
        "video_groups": sorted({sample["video_group"] for sample in samples}),
        "samples": samples,
    }


def _stratified_folds(samples: list[Mapping[str, Any]], k: int, seed: int) -> list[list[int]]:
    folds: list[list[int]] = [[] for _ in range(k)]
    rng = random.Random(seed)
    by_class: dict[str, list[int]] = {"win": [], "loss": []}
    for index, sample in enumerate(samples):
        by_class[str(sample["outcome"])].append(index)
    fold_offset = 0
    for label in ("win", "loss"):
        indexes = by_class[label]
        rng.shuffle(indexes)
        for position, index in enumerate(indexes):
            folds[(fold_offset + position) % k].append(index)
        fold_offset = (fold_offset + len(indexes)) % k
    for fold in folds:
        fold.sort()
    return folds


def _valid_sample_labels(samples: Any) -> list[Mapping[str, Any]]:
    if not isinstance(samples, list):
        raise ValueError("dataset samples must be a list")
    result: list[Mapping[str, Any]] = []
    for sample in samples:
        if not isinstance(sample, Mapping):
            raise ValueError("each sample must be a mapping")
        _guard_source_strings(sample)
        _validate_evidence(sample.get("evidence_kind", "unknown"))
        outcome = sample.get("outcome")
        if outcome not in {"win", "loss"}:
            raise ValueError("sample outcome must be 'win' or 'loss'")
        if sample.get("hp_loss") is None:
            if outcome == "loss":
                raise ValueError("loss sample requires finite non-negative hp_loss")
        else:
            _finite_number(sample["hp_loss"], min_val=0.0)
        result.append(sample)
    return result


def evaluate_combat_model_cv(
    dataset: Mapping[str, Any], *, epochs: int = 80, lr: float = 0.04,
    hidden_dim: int = 8, l2: float = 1e-3, seed: int = 42,
) -> dict[str, Any]:
    """Evaluate the model on held-out samples using grouped or stratified CV."""
    epochs = _pos_int(epochs, "epochs")
    hidden_dim = _pos_int(hidden_dim, "hidden_dim")
    lr = _finite_number(lr, positive=True)
    l2 = _finite_number(l2, min_val=0.0)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    if not isinstance(dataset, Mapping):
        raise TypeError("dataset must be a mapping")
    _guard_source_strings(dataset)
    evidence_kind = dataset.get("evidence_kind", "unknown")
    _validate_evidence(evidence_kind)
    samples = _valid_sample_labels(dataset.get("samples", []))
    class_balance = {
        "win": sum(sample["outcome"] == "win" for sample in samples),
        "loss": sum(sample["outcome"] == "loss" for sample in samples),
    }

    group_indexes: dict[str, list[int]] = {}
    for index, sample in enumerate(samples):
        group = sample.get("video_group")
        if isinstance(group, str) and group:
            group_indexes.setdefault(group, []).append(index)
    groups = sorted(group_indexes)
    logo_splits = [
        ([i for i in range(len(samples)) if i not in set(group_indexes[group])], group_indexes[group])
        for group in groups
    ]
    can_logo = len(groups) >= 2 and all(
        {samples[i]["outcome"] for i in train} == {"win", "loss"} for train, _ in logo_splits
    )
    if can_logo:
        split_strategy = "leave_one_video_group_out"
        splits = logo_splits
    else:
        split_strategy = "stratified_kfold"
        k = min(5, len(samples))
        folds = _stratified_folds(samples, k, seed) if k else []
        splits = [
            ([i for i in range(len(samples)) if i not in set(fold)], fold)
            for fold in folds
        ]

    evaluated: list[tuple[Mapping[str, Any], Mapping[str, Any]]] = []
    abstained_count = 0
    for fold_index, (train_indexes, test_indexes) in enumerate(splits):
        if not test_indexes:
            continue
        if not train_indexes:
            abstained_count += len(test_indexes)
            continue
        model = CombatOutcomeModel()
        model.fit(
            [samples[i] for i in train_indexes], epochs=epochs, lr=lr,
            hidden_dim=hidden_dim, l2=l2, seed=seed + fold_index,
            evidence_kind=evidence_kind,
        )
        for index in test_indexes:
            prediction = model.predict(samples[index], evidence_kind=evidence_kind)
            if prediction.get("abstained"):
                abstained_count += 1
            else:
                evaluated.append((samples[index], prediction))

    evaluated_count = len(evaluated)
    eval_wins = sum(sample["outcome"] == "win" for sample, _ in evaluated)
    eval_losses = sum(sample["outcome"] == "loss" for sample, _ in evaluated)
    if evaluated_count:
        tp_win = sum(
            sample["outcome"] == "win" and prediction["win_prob"] >= 0.5
            for sample, prediction in evaluated
        )
        tp_loss = sum(
            sample["outcome"] == "loss" and prediction["win_prob"] < 0.5
            for sample, prediction in evaluated
        )
        accuracy = (tp_win + tp_loss) / evaluated_count
        brier_score = sum(
            (prediction["win_prob"] - (1.0 if sample["outcome"] == "win" else 0.0)) ** 2
            for sample, prediction in evaluated
        ) / evaluated_count
        hp_loss_mae = sum(
            abs(prediction["expected_hp_loss"] - (0.0 if sample.get("hp_loss") is None else float(sample["hp_loss"])))
            for sample, prediction in evaluated
        ) / evaluated_count
    else:
        accuracy = brier_score = hp_loss_mae = None
        tp_win = tp_loss = 0
    majority_baseline_accuracy = (
        max(eval_wins, eval_losses) / evaluated_count if evaluated_count else None
    )
    lift_over_baseline = (
        accuracy - majority_baseline_accuracy
        if accuracy is not None and majority_baseline_accuracy is not None else None
    )
    balanced_accuracy = (
        (tp_win / eval_wins + tp_loss / eval_losses) / 2.0
        if eval_wins > 0 and eval_losses > 0 else None
    )
    win_count, loss_count = class_balance["win"], class_balance["loss"]
    minority_count = min(win_count, loss_count)
    eval_minority_count = min(eval_wins, eval_losses)
    insufficient_minority_class = minority_count < 5 or eval_minority_count < 2
    warning_parts: list[str] = []
    if minority_count < 5:
        warning_parts.append(f"Dataset minority class has {minority_count} samples; minimum required is 5.")
    if eval_minority_count < 2:
        warning_parts.append(f"Evaluated minority class has {eval_minority_count} samples; minimum required is 2.")
    minority_class_warning = " ".join(warning_parts) if warning_parts else None
    return {
        "schema": _REPORT_SCHEMA,
        "evidence_kind": evidence_kind,
        "unknown_policy": UNKNOWN_POLICY,
        "split_strategy": split_strategy,
        "evaluated_count": evaluated_count,
        "abstained_count": abstained_count,
        "accuracy": accuracy,
        "brier_score": brier_score,
        "hp_loss_mae": hp_loss_mae,
        "class_balance": class_balance,
        "win_count": int(win_count),
        "loss_count": int(loss_count),
        "total_samples": len(samples),
        "majority_baseline_accuracy": majority_baseline_accuracy,
        "lift_over_baseline": lift_over_baseline,
        "balanced_accuracy": balanced_accuracy,
        "insufficient_minority_class": bool(insufficient_minority_class),
        "minority_class_warning": minority_class_warning,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs="+", required=True, help="JSON input objects or paths")
    parser.add_argument("--out-dataset", required=True)
    parser.add_argument("--out-report", required=True)
    parser.add_argument("--evidence-kind", default="real", choices=sorted(VALID_EVIDENCE_KINDS))
    parser.add_argument("--epochs", type=int, default=80)
    args = parser.parse_args(argv)
    dataset = build_combat_dataset(args.inputs, evidence_kind=args.evidence_kind)
    report = evaluate_combat_model_cv(dataset, epochs=args.epochs)
    for output, value in ((args.out_dataset, dataset), (args.out_report, report)):
        _guard_source_string(output)
        with Path(output).open("w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
