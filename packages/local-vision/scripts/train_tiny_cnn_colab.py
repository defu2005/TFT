#!/usr/bin/env python3
"""Reproducible Colab Pro GPU trainer for calibration-only TFT HUD digits.

The inspection path needs only the Python standard library and Pillow. Install
torch/onnx on a Colab Pro GPU runtime to train and export the ONNX model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path
import sys
from typing import Any

from PIL import Image, ImageOps


def _contains_sealed_path(path: Path) -> bool:
    """Check both the textual path and its resolved target (including symlinks)."""
    candidates = [str(path).replace("\\", "/").lower()]
    try:
        candidates.append(str(path.resolve(strict=False)).replace("\\", "/").lower())
    except (OSError, RuntimeError):
        pass
    return any("holdout-sealed" in p or "holdout_sealed" in p for p in candidates)


def validate_calibration_truth_only(truth_path: str | Path, entries: Any) -> None:
    """Reject holdout truth paths, entry paths, and all non-calibration splits."""
    tpath = Path(truth_path)
    if _contains_sealed_path(tpath):
        raise ValueError(f"Refusing holdout-sealed truth path: {truth_path}")
    if isinstance(entries, dict):
        values = entries.get("entries", entries.get("frames", entries))
        if isinstance(values, dict):
            values = list(values.values())
    else:
        values = entries
    if not isinstance(values, (list, tuple)) and not hasattr(values, "__iter__"):
        raise ValueError("Truth entries must be a list or mapping")
    for entry in values:
        if not isinstance(entry, dict):
            continue
        split = str(entry.get("split", "")).lower()
        if "holdout" in split:
            raise ValueError(f"Refusing holdout split in entry: {entry.get('id', '<unknown>')}")
        for key in ("image_path", "path"):
            value = entry.get(key)
            if value:
                image_path = Path(str(value))
                if not image_path.is_absolute():
                    image_path = tpath.parent / image_path
                if _contains_sealed_path(image_path):
                    raise ValueError(f"Refusing holdout-sealed entry path: {value}")


def _entries(raw: Any) -> list[tuple[str, dict[str, Any]]]:
    if isinstance(raw, dict):
        if isinstance(raw.get("entries"), list):
            return [(str(x.get("id", i)), x) for i, x in enumerate(raw["entries"]) if isinstance(x, dict)]
        if isinstance(raw.get("frames"), list):
            return [(str(x.get("id", i)), x) for i, x in enumerate(raw["frames"]) if isinstance(x, dict)]
        return [(str(k), v) for k, v in raw.items() if isinstance(v, dict)]
    if isinstance(raw, list):
        return [(str(x.get("id", i)), x) for i, x in enumerate(raw) if isinstance(x, dict)]
    raise ValueError("Unsupported truth JSON: expected an object or list")


def _image_for(meta: dict[str, Any], truth_path: Path) -> Path:
    value = meta.get("image_path") or meta.get("path")
    if not value:
        raise ValueError("Every training entry must include image_path or path")
    candidate = Path(str(value))
    if not candidate.is_absolute():
        candidate = truth_path.parent / candidate
    return candidate


def inspect_dataset(truth_path: Path) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, int]]:
    raw = json.loads(truth_path.read_text(encoding="utf-8"))
    entries = _entries(raw)
    validate_calibration_truth_only(truth_path, [m for _, m in entries])
    counts: dict[str, int] = {}
    for _, meta in entries:
        label = str(meta.get("digit", meta.get("label", meta.get("value", "unknown"))))
        counts[label] = counts.get(label, 0) + 1
        path = _image_for(meta, truth_path)
        if not path.is_file():
            raise FileNotFoundError(f"Missing calibration image: {path}")
        with Image.open(path) as image:
            image.verify()
    return entries, counts


def _load_training_data(entries: list[tuple[str, dict[str, Any]]], truth_path: Path, size: int):
    import torch
    from torch.utils.data import TensorDataset

    images, labels = [], []
    for _, meta in entries:
        label = meta.get("digit", meta.get("label", meta.get("value")))
        if label is None or str(label) not in {str(i) for i in range(10)}:
            raise ValueError("Each CNN entry requires a digit/label/value from 0 to 9")
        path = _image_for(meta, truth_path)
        with Image.open(path) as image:
            gray = ImageOps.grayscale(image).resize((size, size), Image.Resampling.LANCZOS)
            images.append([[(pixel / 255.0) for pixel in gray.getdata()]])
        labels.append(int(label))
    x = torch.tensor(images, dtype=torch.float32).reshape(-1, 1, size, size)
    y = torch.tensor(labels, dtype=torch.long)
    return TensorDataset(x, y)


def train_and_export(entries, truth_path: Path, output: Path, manifest_out: Path,
                     *, seed: int, epochs: int, batch_size: int, image_size: int) -> dict:
    try:
        import torch
        from torch import nn
        from torch.utils.data import DataLoader
    except ImportError as exc:
        raise RuntimeError("Training requires PyTorch; use --dry-run for Pillow-only inspection") from exc

    class TinyCNN(nn.Module):
        def __init__(self):
            super().__init__()
            self.features = nn.Sequential(
                nn.Conv2d(1, 8, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
                nn.Conv2d(8, 16, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
                nn.Conv2d(16, 24, 3, padding=1), nn.ReLU(), nn.AdaptiveAvgPool2d((1, 1)),
            )
            self.classifier = nn.Linear(24, 10)

        def forward(self, x):
            return self.classifier(self.features(x).flatten(1))

    random.seed(seed)
    torch.manual_seed(seed)
    if hasattr(torch.backends, "cudnn"):
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    dataset = _load_training_data(entries, truth_path, image_size)
    generator = torch.Generator().manual_seed(seed)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=True, generator=generator)
    model = TinyCNN().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    criterion = nn.CrossEntropyLoss()
    model.train()
    for _ in range(epochs):
        for batch, labels in loader:
            batch, labels = batch.to(device), labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            criterion(model(batch), labels).backward()
            optimizer.step()
    model.eval().cpu()
    output.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(model, torch.zeros(1, 1, image_size, image_size), str(output),
                      input_names=["image"], output_names=["logits"],
                      dynamic_axes={"image": {0: "batch"}, "logits": {0: "batch"}},
                      opset_version=17)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    manifest = {
        "schema": "tft.local_vision.tiny_cnn_manifest.v1",
        "model": output.name,
        "sha256": digest,
        "split": "calibration",
        "evidence_kind": "real",
        "seed": seed,
        "epochs": epochs,
        "image_size": image_size,
        "training_entries": len(dataset),
        "device": str(device),
        "source_truth": truth_path.name,
    }
    manifest_out.parent.mkdir(parents=True, exist_ok=True)
    manifest_out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", type=Path, required=True, help="Calibration truth JSON; holdout is rejected.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect image manifest using Pillow only.")
    parser.add_argument("--out", type=Path, default=Path("tiny_cnn_digits.onnx"))
    parser.add_argument("--manifest-out", type=Path, default=Path("tiny_cnn_digits.manifest.json"))
    parser.add_argument("--seed", type=int, default=1904)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--image-size", type=int, default=28)
    args = parser.parse_args(argv)
    entries, counts = inspect_dataset(args.truth)
    if args.dry_run:
        print(json.dumps({"status": "dry-run", "split": "calibration", "entries": len(entries),
                          "label_counts": counts, "torch_required": False}, sort_keys=True))
        return 0
    result = train_and_export(entries, args.truth, args.out, args.manifest_out,
                              seed=args.seed, epochs=args.epochs,
                              batch_size=args.batch_size, image_size=args.image_size)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
