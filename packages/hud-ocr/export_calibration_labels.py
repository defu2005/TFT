"""Export promoted canonical labels and OCR observations for calibration."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from colab_calibrate_set19 import manifest_sha256, read_join_manifest, read_observation
from tft_hud_ocr.colab_budget import PolicyViolationError


def export_calibration_labels(
    canonical: Path, receipt: Path, crops_manifest: Path, observations: Path, out: Path,
) -> None:
    """Write observations for real OCR crops after verifying the promotion receipt."""
    promotion = json.loads(receipt.read_text(encoding="utf-8"))
    if not isinstance(promotion, dict) or promotion.get("verdict") != "PROMOTE_CANONICAL":
        raise PolicyViolationError("Promotion receipt verdict must be PROMOTE_CANONICAL.")
    canonical_sha = manifest_sha256(promotion.get("canonical_sha256"), "canonical_sha256")
    if canonical_sha != hashlib.sha256(canonical.read_bytes()).hexdigest():
        raise PolicyViolationError("Receipt canonical_sha256 does not match the canonical file bytes.")

    crops = read_join_manifest(crops_manifest, "ocr-crops")
    crop_digests = {crop["sha256"].lower() for crop in crops}
    measurements = json.loads(observations.read_text(encoding="utf-8"))
    if not isinstance(measurements, dict):
        raise ValueError("Observations must be a JSON object mapping crop_sha256 to an observation.")

    entries = []
    seen = set()
    for key, observation in measurements.items():
        digest = manifest_sha256(key, "crop_sha256")
        if digest in seen:
            raise ValueError(f"Duplicate observation for crop {digest}.")
        if digest not in crop_digests:
            raise ValueError(f"Observation has no matching crop for sha256 {digest}.")
        if not isinstance(observation, dict):
            raise ValueError(f"Observation for crop {digest} must be an object.")
        entry = {
            "crop_sha256": digest,
            "sha256": digest,
            "split": "labels",
            "evidence_kind": "real",
            "status": "PROMOTE_CANONICAL",
            "verdict": "PROMOTE_CANONICAL",
            "confidence": observation.get("confidence"),
            "correct": observation.get("correct"),
        }
        read_observation(entry)
        entries.append(entry)
        seen.add(digest)

    manifest = {"split": "labels", "evidence_kind": "real", "entries": entries}
    with TemporaryDirectory(dir=out.parent) as directory:
        temporary = Path(directory) / out.name
        temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        temporary.replace(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--canonical", type=Path, required=True, help="Promoted canonical.json")
    parser.add_argument("--receipt", type=Path, required=True, help="Dual-pass promotion_receipt.json")
    parser.add_argument("--crops-manifest", type=Path, required=True, help="Real OCR crops manifest JSON")
    parser.add_argument("--observations", type=Path, required=True, help="Observations JSON keyed by crop SHA-256")
    parser.add_argument("--out", type=Path, required=True, help="Output calibration labels manifest JSON")
    args = parser.parse_args(argv)

    try:
        export_calibration_labels(args.canonical, args.receipt, args.crops_manifest, args.observations, args.out)
    except (OSError, ValueError) as exc:
        print(f"Calibration label export failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
