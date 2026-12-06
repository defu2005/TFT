"""Export promoted canonical labels and OCR observations for calibration."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from colab_calibrate_set19 import manifest_sha256, read_join_manifest, read_observation
from tft_hud_ocr.colab_budget import PolicyViolationError


VOD_URL_FIELDS = ("canonical_url", "source")


def has_hud_telemetry(row: dict) -> bool:
    if any(row.get(field) is not None for field in ("gold", "level", "stage", "shop")):
        return True
    return any(
        isinstance(row.get(field), dict) and has_hud_telemetry(row[field])
        for field in ("hud", "economy", "player", "state")
    )


def canonical_observations(document: object) -> dict[str, dict]:
    """Index observations recorded on telemetry rows by their crop SHA-256."""
    if not isinstance(document, dict):
        raise PolicyViolationError("Canonical telemetry must be a JSON object.")
    timeline, events = document.get("timeline"), document.get("events")
    if not isinstance(timeline, list) or not isinstance(events, list) or not (timeline or events):
        raise PolicyViolationError("Canonical telemetry requires timeline and events arrays with at least one entry.")

    approved = {}
    for section, rows in (("timeline", timeline), ("events", events)):
        for row in rows:
            if not isinstance(row, dict):
                raise PolicyViolationError(f"Canonical {section} entries must be objects.")
            pts = row.get("pts_ns")
            if pts is None:
                pts = row.get("vod_ns")
            if type(pts) is not int:
                raise PolicyViolationError(f"Canonical {section} entries require integer pts_ns or vod_ns.")
            if section == "events":
                kind = row.get("kind") or row.get("event_kind") or row.get("type")
                if not isinstance(kind, str) or not kind.strip():
                    raise PolicyViolationError("Canonical events require an event kind.")
            elif not has_hud_telemetry(row):
                raise PolicyViolationError("Canonical timeline entries require HUD telemetry.")
            if "crop_sha256" not in row:
                continue
            digest = manifest_sha256(row["crop_sha256"], "canonical crop_sha256")
            if digest in approved:
                raise PolicyViolationError(f"Duplicate canonical observation for crop {digest}.")
            approved[digest] = row
    return approved


def vod_url_identity(url: object) -> tuple[str, str] | None:
    if not isinstance(url, str):
        return None
    if twitch := re.fullmatch(r"https://www\.twitch\.tv/videos/(\d+)", url):
        return "twitch", twitch[1]
    if youtube := re.fullmatch(r"https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{6,})", url):
        return "youtube", youtube[1]
    return None


def promoted_vod(promotion: dict) -> tuple[str, list[str]]:
    raw_vod_id = promotion.get("vod_id")
    vod_id = raw_vod_id.strip() if isinstance(raw_vod_id, str) else ""
    if "vod_id" in promotion and not vod_id:
        raise PolicyViolationError("Promotion receipt vod_id must be a non-empty string.")
    platform, _, video_id = vod_id.rpartition("/")
    urls = []
    for field in VOD_URL_FIELDS:
        if field not in promotion:
            continue
        url = promotion[field]
        identity = vod_url_identity(url)
        if identity is None:
            raise PolicyViolationError(f"Promotion receipt {field} must be a supported VOD URL.")
        if urls and url != urls[0]:
            raise PolicyViolationError("Promotion receipt has conflicting VOD URLs.")
        url_platform, url_video_id = identity
        if (video_id and video_id != url_video_id) or (platform and platform != url_platform):
            raise PolicyViolationError("Promotion receipt vod_id and URL identify different VODs.")
        video_id = url_video_id
        urls.append(url)
    if not (video_id or urls):
        raise PolicyViolationError("Promotion receipt must identify the VOD by vod_id or URL.")
    if not urls and video_id:
        # The dual-pass worker currently emits only vod_id. Crops use canonical URLs.
        if platform == "twitch" or (not platform and video_id.isdecimal()):
            urls.append(f"https://www.twitch.tv/videos/{video_id}")
        if platform == "youtube" or (not platform and not video_id.isdecimal()):
            urls.append(f"https://www.youtube.com/watch?v={video_id}")
    return video_id, urls


def verify_crop_vod(crop: dict, digest: str, video_id: str, urls: list[str]) -> None:
    if "video_id" in crop:
        raw_crop_vod = crop["video_id"]
        if not isinstance(raw_crop_vod, str) or not raw_crop_vod.strip() or not video_id:
            raise PolicyViolationError(f"Crop {digest} video_id does not match the promoted VOD.")
        cleaned = raw_crop_vod.strip()
        if "/" in cleaned:
            crop_plat, _, crop_bare = cleaned.partition("/")
            promoted_platforms = {ident[0] for url in urls if (ident := vod_url_identity(url)) is not None}
            if crop_plat not in ("youtube", "twitch") or not crop_bare or "/" in crop_bare:
                raise PolicyViolationError(f"Crop {digest} video_id does not match the promoted VOD.")
            if crop_bare != video_id or (promoted_platforms and crop_plat not in promoted_platforms):
                raise PolicyViolationError(f"Crop {digest} video_id does not match the promoted VOD.")
        elif cleaned != video_id:
            raise PolicyViolationError(f"Crop {digest} video_id does not match the promoted VOD.")
    for field in VOD_URL_FIELDS:
        if field in crop and crop[field] not in urls:
            raise PolicyViolationError(f"Crop {digest} {field} does not match the promoted VOD.")
    if not any(field in crop for field in ("video_id", *VOD_URL_FIELDS)):
        raise PolicyViolationError(f"Crop {digest} is missing VOD provenance.")


def export_calibration_labels(
    canonical: Path, receipt: Path, crops_manifest: Path, observations: Path, out: Path,
) -> None:
    """Export only real crop observations recorded in the promoted telemetry."""
    promotion = json.loads(receipt.read_text(encoding="utf-8"))
    if not isinstance(promotion, dict) or promotion.get("verdict") != "PROMOTE_CANONICAL":
        raise PolicyViolationError("Promotion receipt verdict must be PROMOTE_CANONICAL.")
    canonical_sha = manifest_sha256(promotion.get("canonical_sha256"), "canonical_sha256")
    canonical_bytes = canonical.read_bytes()
    if canonical_sha != hashlib.sha256(canonical_bytes).hexdigest():
        raise PolicyViolationError("Receipt canonical_sha256 does not match the canonical file bytes.")
    approved = canonical_observations(json.loads(canonical_bytes.decode("utf-8")))
    video_id, urls = promoted_vod(promotion)

    crops_by_sha: dict[str, list[dict]] = {}
    for crop in read_join_manifest(crops_manifest, "ocr-crops"):
        digest = crop["sha256"].lower()
        for field in VOD_URL_FIELDS:
            if field in crop and vod_url_identity(crop[field]) is None:
                raise PolicyViolationError(f"Crop {digest} {field} must be a supported VOD URL.")
        crops_by_sha.setdefault(digest, []).append(crop)
    measurements = json.loads(observations.read_text(encoding="utf-8"))
    if not isinstance(measurements, dict):
        raise ValueError("Observations must be a JSON object mapping crop_sha256 to an observation.")

    entries = []
    observations_by_sha = {}
    for key, observation in measurements.items():
        digest = manifest_sha256(key, "crop_sha256")
        if digest in observations_by_sha:
            raise ValueError(f"Duplicate observation for crop {digest}.")
        observations_by_sha[digest] = observation

    for digest, observation in observations_by_sha.items():
        if digest not in crops_by_sha:
            raise ValueError(f"Observation has no matching crop for sha256 {digest}.")
        if not isinstance(observation, dict):
            raise ValueError(f"Observation for crop {digest} must be an object.")
        values = {field: observation.get(field) for field in ("confidence", "correct")}
        read_observation(values)
        for crop in crops_by_sha[digest]:
            verify_crop_vod(crop, digest, video_id, urls)
        if digest not in approved:
            raise PolicyViolationError(f"No canonical observation for crop {digest}.")
        canonical_values = {field: approved[digest].get(field) for field in values}
        read_observation(canonical_values)
        if values != canonical_values:
            raise PolicyViolationError(f"Observation for crop {digest} does not match canonical confidence/correct values.")
        entries.append({
            "crop_sha256": digest,
            "sha256": digest,
            "split": "labels",
            "evidence_kind": "real",
            "status": "PROMOTE_CANONICAL",
            "verdict": "PROMOTE_CANONICAL",
            **canonical_values,
        })

    if not entries:
        raise PolicyViolationError("Label export requires at least one approved crop observation.")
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
