#!/usr/bin/env python3
"""Stage-1 Set 19 VOD Intake Collector (Wave 5A).

Reads Twitch/YouTube VOD metadata JSON files or public channel URLs (via yt-dlp
with media downloads disabled), filters strictly for TFT Set 19 matches,
preserves unknown duration as None (never 0), deduplicates canonically, and emits
an allowlisted queue for the local Stage-2 gdrive uploader bridge.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
import urllib.parse
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_FOLDERS_CONFIG = REPO_ROOT / "contracts" / "evidence-drive-folders.json"
DEFAULT_OUTPUT_PATH = REPO_ROOT / "compute-queue" / "vod-intake" / "queue.json"
DEFAULT_REGISTERED_SOURCES_PATH = REPO_ROOT / "vod-factory" / "sources"

TWITCH_VIDEO_RE = re.compile(r"^/videos/(\d+)$")
YOUTUBE_WATCH_RE = re.compile(r"^/(?:shorts|live)/([A-Za-z0-9_-]{6,})$")
SET19_TOKEN_RE = re.compile(r"\bset\s*19\b|\bset19\b", re.IGNORECASE)
TFT_TOKEN_RE = re.compile(r"\btft\b|\bteamfight\s+tactics\b", re.IGNORECASE)
PATCH19_RE = re.compile(r"^19(?:\.[0-9a-zA-Z]+)?$")

ALLOWLISTED_ITEM_KEYS = (
    "platform",
    "video_id",
    "canonical_url",
    "title",
    "channel",
    "patch",
    "duration_sec",
    "published_at",
    "status",
)


def load_target_vods_folder_id(config_path: pathlib.Path) -> str:
    if not config_path.exists():
        raise FileNotFoundError(f"Drive folder config not found: {config_path}")
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    folder_key = cfg.get("split_to_folder", {}).get("vods", "vods")
    folder_id = cfg.get("folders", {}).get(folder_key)
    if not folder_id:
        raise ValueError(f"Missing folder ID for 'vods' in {config_path}")
    return str(folder_id)


def canonicalize_vod_url(raw_url: str) -> tuple[str, str, str] | None:
    """Return (platform, video_id, canonical_url) for supported Twitch/YouTube VOD URLs."""
    text = (raw_url or "").strip()
    if not text:
        return None
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme not in ("http", "https"):
        return None
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]

    if host == "twitch.tv":
        match = TWITCH_VIDEO_RE.match(parsed.path.rstrip("/"))
        if not match:
            return None
        vid = match.group(1)
        return ("twitch", vid, f"https://www.twitch.tv/videos/{vid}")

    if host == "youtu.be":
        vid = parsed.path.strip("/").split("/")[0]
        if not vid or not re.match(r"^[A-Za-z0-9_-]{6,}$", vid):
            return None
        return ("youtube", vid, f"https://www.youtube.com/watch?v={vid}")

    if host == "youtube.com":
        if parsed.path == "/watch":
            qs = urllib.parse.parse_qs(parsed.query)
            vid = (qs.get("v") or [""])[0].strip()
            if vid and re.match(r"^[A-Za-z0-9_-]{6,}$", vid):
                return ("youtube", vid, f"https://www.youtube.com/watch?v={vid}")
            return None
        match = YOUTUBE_WATCH_RE.match(parsed.path.rstrip("/"))
        if match:
            vid = match.group(1)
            return ("youtube", vid, f"https://www.youtube.com/watch?v={vid}")

    return None


def parse_duration_sec(raw_entry: dict[str, Any]) -> int | None:
    """Parse duration in seconds, preserving missing/unknown as None (never 0)."""
    for key in ("duration_sec", "duration"):
        if key in raw_entry and raw_entry[key] is not None:
            val = raw_entry[key]
            if isinstance(val, bool):
                return None
            if isinstance(val, (int, float)):
                return int(val)
            if isinstance(val, str) and val.strip().isdigit():
                return int(val.strip())
            return None
    return None


def is_set19_eligible(raw_entry: dict[str, Any]) -> bool:
    """Strictly verify TFT Set 19 eligibility without guessing."""
    explicit_set = raw_entry.get("set")
    if explicit_set is not None and str(explicit_set).strip():
        if str(explicit_set).strip() != "19":
            return False

    patch_val = str(raw_entry.get("patch") or "").strip()
    if patch_val:
        if not PATCH19_RE.match(patch_val):
            return False
        if explicit_set is None or str(explicit_set).strip() == "19":
            return True

    if str(explicit_set or "").strip() == "19":
        return True

    title = str(raw_entry.get("title") or "")
    description = str(raw_entry.get("description") or "")
    tags = raw_entry.get("tags") or []
    tags_text = " ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags)
    combined = f"{title}\n{tags_text}\n{description}"

    return bool(SET19_TOKEN_RE.search(combined) and TFT_TOKEN_RE.search(combined))


def load_entries_from_json_path(path: pathlib.Path) -> list[dict[str, Any]]:
    files = sorted(path.glob("*.json")) if path.is_dir() else [path]
    out: list[dict[str, Any]] = []
    for file_path in files:
        if not file_path.is_file():
            raise FileNotFoundError(f"Metadata JSON not found: {file_path}")
        payload = json.loads(file_path.read_text(encoding="utf-8"))
        if isinstance(payload, dict) and isinstance(payload.get("entries"), list):
            out.extend(x for x in payload["entries"] if isinstance(x, dict))
        elif isinstance(payload, list):
            out.extend(x for x in payload if isinstance(x, dict))
        elif isinstance(payload, dict):
            out.append(payload)
    return out


def fetch_channel_entries(channel_url: str) -> list[dict[str, Any]]:
    """Inspect public channel/playlist metadata via yt-dlp without downloading media or loading user configs."""
    cmd = [
        "yt-dlp",
        "--ignore-config",
        "--flat-playlist",
        "--dump-single-json",
        "--skip-download",
        channel_url,
    ]
    proc = subprocess.run(cmd, text=True, capture_output=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp metadata fetch failed for {channel_url}: {proc.stderr.strip()}")
    payload = json.loads(proc.stdout)
    entries = payload.get("entries") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return []
    channel_name = payload.get("uploader") or payload.get("channel") or payload.get("title")
    normalized: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        if not item.get("url") and item.get("webpage_url"):
            item["url"] = item["webpage_url"]
        if not item.get("channel") and channel_name:
            item["channel"] = channel_name
        normalized.append(item)
    return normalized


def load_existing_sources(manifest_paths: list[str]) -> set[str]:
    known: set[str] = set()
    for raw_path in manifest_paths:
        p = pathlib.Path(raw_path)
        files = sorted(p.glob("*.manifest.json")) if p.is_dir() else [p]
        for mp in files:
            if not mp.is_file():
                continue
            doc = json.loads(mp.read_text(encoding="utf-8"))
            for entry in doc.get("entries", []):
                if not isinstance(entry, dict):
                    continue
                src = str(entry.get("source") or "").strip()
                if src:
                    known.add(src)
                    canon = canonicalize_vod_url(src)
                    if canon:
                        known.add(canon[2])
    return known


def collect_intake_queue(
    raw_entries: list[dict[str, Any]],
    *,
    target_drive_folder_id: str,
    existing_sources: set[str] | None = None,
    min_duration_sec: int = 600,
    default_patch: str = "19.x",
    trust_registered_sources: bool = False,
) -> dict[str, Any]:
    known_urls = set(existing_sources or set())
    seen_keys: set[tuple[str, str]] = set()
    accepted: list[dict[str, Any]] = []
    stats = {
        "accepted": 0,
        "rejected_non_set19": 0,
        "rejected_duplicate": 0,
        "rejected_invalid": 0,
    }

    for entry in raw_entries:
        raw_url = str(entry.get("canonical_url") or entry.get("url") or entry.get("webpage_url") or "").strip()
        canon = canonicalize_vod_url(raw_url)
        if canon is None:
            stats["rejected_invalid"] += 1
            continue
        platform, video_id, canonical_url = canon

        source_status = str(entry.get("status") or "").strip().lower()
        if source_status == "blocked" or not (
            (trust_registered_sources and source_status == "registered")
            or is_set19_eligible(entry)
        ):
            stats["rejected_non_set19"] += 1
            continue

        duration_sec = parse_duration_sec(entry)
        if duration_sec is not None and duration_sec < min_duration_sec:
            stats["rejected_invalid"] += 1
            continue

        dedup_key = (platform, video_id)
        if dedup_key in seen_keys or canonical_url in known_urls:
            stats["rejected_duplicate"] += 1
            continue

        seen_keys.add(dedup_key)
        known_urls.add(canonical_url)

        patch_val = str(entry.get("patch") or default_patch).strip() or default_patch
        title_val = str(entry.get("title") or "").strip() or None
        channel_val = str(entry.get("channel") or entry.get("uploader") or "").strip() or None
        published_val = str(entry.get("published_at") or entry.get("upload_date") or "").strip() or None

        item = {
            "platform": platform,
            "video_id": video_id,
            "canonical_url": canonical_url,
            "title": title_val,
            "channel": channel_val,
            "patch": patch_val,
            "duration_sec": duration_sec,
            "published_at": published_val,
            "status": "queued",
        }
        # Guarantee strictly allowlisted keys only
        accepted.append({k: item[k] for k in ALLOWLISTED_ITEM_KEYS})

    accepted.sort(key=lambda x: (x["platform"], x["video_id"]))
    stats["accepted"] = len(accepted)

    return {
        "schema": "tft.vod.intake.queue.v1",
        "target_drive_folder_id": target_drive_folder_id,
        "items": accepted,
        "stats": stats,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage-1 Set 19 VOD Intake Collector")
    parser.add_argument("--input-json", action="append", default=[], help="Metadata JSON file or directory")
    parser.add_argument("--channel-url", action="append", default=[], help="Public Twitch/YouTube channel URL")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="Output intake queue JSON path")
    parser.add_argument(
        "--existing-manifest",
        action="append",
        default=[],
        help="Existing manifest file or directory to deduplicate against",
    )
    parser.add_argument("--min-duration-sec", type=int, default=600)
    parser.add_argument("--patch", default="19.x")
    parser.add_argument("--config", default=str(DEFAULT_FOLDERS_CONFIG))
    parser.add_argument(
        "--trust-registered-sources",
        action="store_true",
        help="Treat registered entries in vod-factory/sources as Set 19 eligible",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.input_json and not args.channel_url:
        parser.error("Provide at least one --input-json or --channel-url.")

    try:
        target_folder_id = load_target_vods_folder_id(pathlib.Path(args.config))
        raw_entries: list[dict[str, Any]] = []
        for path_str in args.input_json:
            raw_entries.extend(load_entries_from_json_path(pathlib.Path(path_str)))
        for url in args.channel_url:
            raw_entries.extend(fetch_channel_entries(url))
        if args.trust_registered_sources and DEFAULT_REGISTERED_SOURCES_PATH.is_dir():
            raw_entries.extend(load_entries_from_json_path(DEFAULT_REGISTERED_SOURCES_PATH))

        known = load_existing_sources(args.existing_manifest)
        queue_doc = collect_intake_queue(
            raw_entries,
            target_drive_folder_id=target_folder_id,
            existing_sources=known,
            min_duration_sec=args.min_duration_sec,
            default_patch=args.patch,
            trust_registered_sources=args.trust_registered_sources,
        )

        out_path = pathlib.Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(queue_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"output": str(out_path), "stats": queue_doc["stats"]}, indent=2))
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
