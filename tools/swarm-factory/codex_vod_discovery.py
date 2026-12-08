#!/usr/bin/env python3
"""Codex Cloud VOD metadata discovery & sharded intake queue generator (media-free)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
EVIDENCE_DIR = REPO_ROOT / "scripts" / "evidence"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(EVIDENCE_DIR) not in sys.path:
    sys.path.insert(0, str(EVIDENCE_DIR))

from gatekeeper import reject_sealed, reject_sealed_path  # noqa: E402
import patch_registry  # noqa: E402
import vod_intake_collector as vic  # noqa: E402

QUEUE_SCHEMA = "tft.vod.intake.queue.v1"
CODEX_DISCOVERY_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "twitch.tv",
    "gql.twitch.tv",
    "ddragon.leagueoflegends.com",
    "raw.communitydragon.org",
)
DEFAULT_CHANNELS = (
    "https://www.youtube.com/@Frodan/videos",
    "https://www.youtube.com/@Dishsoap/videos",
    "https://www.youtube.com/@Robinsongz/videos",
    "https://www.twitch.tv/recls_tft/videos?filter=archives",
    "https://www.twitch.tv/saitamachallenge_/videos?filter=archives",
)


def _known_manifest_keys(repo_root: Path) -> set[tuple[str, str]]:
    known: set[tuple[str, str]] = set()
    for fname in ("calibration.manifest.json", "holdout-sealed.manifest.json"):
        m_path = repo_root / "manifests" / "evidence" / fname
        if not m_path.is_file():
            continue
        doc = json.loads(m_path.read_text(encoding="utf-8"))
        for row in [*(doc.get("entries") or []), *(doc.get("vod_assignments") or [])]:
            if not isinstance(row, dict):
                continue
            vid = row.get("video_id")
            url = row.get("canonical_url") or row.get("source") or ""
            plat = row.get("platform") or ("twitch" if "twitch.tv" in str(url).lower() else "youtube")
            if vid:
                known.add((str(plat).lower(), str(vid)))
    return known


def normalize_discovery_entries(
    raw_entries: list[dict[str, Any]],
    *,
    repo_root: Path = REPO_ROOT,
    registry: dict[str, Any] | None = None,
    min_duration_sec: int = 300,
    set_filter: str = "set19",
) -> dict[str, Any]:
    """Filter, patch-tag, and deduplicate discovered VOD metadata into tft.vod.intake.queue.v1."""
    reg = registry or patch_registry.load_patch_registry()
    known = _known_manifest_keys(repo_root)
    seen: set[tuple[str, str]] = set()
    items: list[dict[str, Any]] = []
    skipped: dict[str, int] = {"invalid_url": 0, "duplicate": 0, "rejected_mode": 0, "wrong_set": 0, "too_short": 0}

    for raw in raw_entries:
        if not isinstance(raw, dict):
            continue
        raw_url = raw.get("webpage_url") or raw.get("url") or raw.get("canonical_url") or ""
        plat_hint = "twitch" if "twitch" in str(raw_url).lower() else "youtube"
        if not raw_url and raw.get("id"):
            raw_url = str(raw["id"])
        canon = vic.canonicalize_vod_url(str(raw_url), platform_hint=plat_hint)
        if not canon:
            skipped["invalid_url"] += 1
            continue
        plat, vid, clean_url = canon
        key = (plat, vid)
        if key in known or key in seen:
            skipped["duplicate"] += 1
            continue

        dur = raw.get("duration") if raw.get("duration") is not None else raw.get("duration_sec")
        if dur is not None and isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur < min_duration_sec:
            skipped["too_short"] += 1
            continue

        res = patch_registry.resolve_patch_metadata(raw, reg)
        if res.patch_status == "rejected_mode":
            skipped["rejected_mode"] += 1
            continue
        if set_filter and res.set_id and res.set_id != set_filter:
            skipped["wrong_set"] += 1
            continue

        seen.add(key)
        item = {
            "platform": plat,
            "video_id": vid,
            "canonical_url": clean_url,
            "title": raw.get("title"),
            "channel": raw.get("channel") or raw.get("uploader"),
            "duration_sec": int(dur) if isinstance(dur, (int, float)) and not isinstance(dur, bool) else None,
            "published_at": raw.get("upload_date") or raw.get("published_at"),
            "status": "queued",
            "set_id": res.set_id,
            "patch": res.patch_id,
            "patch_id": res.patch_id,
            "patch_status": res.patch_status,
            "ruleset_id": res.ruleset_id,
            "candidate_patch_ids": list(res.candidate_patch_ids),
            "published_at_utc": res.published_at_utc,
            "resolution_source": res.resolution_source,
        }
        reject_sealed(item, "discovered item")
        items.append(item)

    return {
        "schema": QUEUE_SCHEMA,
        "evidence_kind": "real",
        "split": "calibration",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_queued": len(items),
        "skipped": skipped,
        "items": items,
    }


def fetch_channel_metadata(channel_url: str, *, playlist_end: int = 25) -> list[dict[str, Any]]:
    """Run metadata-only yt-dlp discovery (--flat-playlist, zero media downloaded)."""
    cmd = [
        "yt-dlp",
        "--dump-single-json",
        "--flat-playlist",
        "--skip-download",
        "--playlist-end",
        str(max(1, playlist_end)),
        channel_url,
    ]
    proc = subprocess.run(cmd, text=True, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp discovery failed for {channel_url}: {proc.stderr.strip()[:250]}")
    doc = json.loads(proc.stdout)
    entries = doc.get("entries") if isinstance(doc, dict) else None
    if isinstance(entries, list):
        return [e for e in entries if isinstance(e, dict)]
    return [doc] if isinstance(doc, dict) else []


def plan_codex_cloud_discovery_shards(channels: list[str], shards: int = 5) -> dict[str, Any]:
    """Build sharded Codex Cloud jobs respecting domain allowlist + zero media storage rules."""
    buckets: list[list[str]] = [[] for _ in range(max(1, shards))]
    for i, ch in enumerate(channels):
        buckets[i % len(buckets)].append(ch)
    jobs = []
    for idx, chs in enumerate(buckets):
        if not chs:
            continue
        jobs.append(
            {
                "job_id": f"vod_disc_{idx:02d}",
                "channels": chs,
                "output_relpath": f"compute-queue/vod-intake/shard_{idx:02d}.json",
                "prompt": (
                    f"With Codex Cloud internet access limited to {list(CODEX_DISCOVERY_DOMAINS)}, "
                    f"run python tools/swarm-factory/codex_vod_discovery.py --discover {' '.join(chs)} "
                    f"--out compute-queue/vod-intake/shard_{idx:02d}.json. Never download video binaries."
                ),
            }
        )
    return {
        "schema": "tft.vod.codex_discovery_plan.v1",
        "required_domains": list(CODEX_DISCOVERY_DOMAINS),
        "jobs": jobs,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan-shards", type=int, default=0, help="Emit N sharded Codex Cloud discovery prompts.")
    p.add_argument("--channels", nargs="*", default=list(DEFAULT_CHANNELS))
    p.add_argument("--discover", nargs="*", default=None, help="Channel URLs to probe via yt-dlp --flat-playlist.")
    p.add_argument("--metadata-json", type=Path, default=None, help="Offline JSON array/object of metadata entries.")
    p.add_argument("--playlist-end", type=int, default=25)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)

    reject_sealed_path(args.out, "output path")
    args.out.parent.mkdir(parents=True, exist_ok=True)

    if args.plan_shards > 0:
        plan = plan_codex_cloud_discovery_shards(args.channels, shards=args.plan_shards)
        args.out.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"jobs": len(plan["jobs"]), "out": str(args.out)}))
        return 0

    raw_entries: list[dict[str, Any]] = []
    if args.metadata_json is not None:
        reject_sealed_path(args.metadata_json, "metadata_json")
        loaded = json.loads(args.metadata_json.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw_entries.extend(loaded.get("entries") or loaded.get("items") or [loaded])
        elif isinstance(loaded, list):
            raw_entries.extend(e for e in loaded if isinstance(e, dict))
    elif args.discover is not None:
        for ch_url in args.discover:
            raw_entries.extend(fetch_channel_metadata(ch_url, playlist_end=args.playlist_end))
    else:
        raise ValueError("Provide --plan-shards, --discover, or --metadata-json")

    queue_doc = normalize_discovery_entries(raw_entries)
    args.out.write_text(json.dumps(queue_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"total_queued": queue_doc["total_queued"], "skipped": queue_doc["skipped"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
