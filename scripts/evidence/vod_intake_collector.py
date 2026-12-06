#!/usr/bin/env python3
"""Stage-1 Set 19 VOD Intake Collector (Wave 5A).

Reads Twitch/YouTube VOD metadata JSON files or public channel URLs (via yt-dlp
with media downloads disabled), filters strictly for TFT Set 19 matches,
preserves unknown duration as None (never 0), deduplicates canonically, and emits
an allowlisted queue for the local Stage-2 gdrive uploader bridge.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import errno
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
from typing import Any

import patch_registry

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_FOLDERS_CONFIG = REPO_ROOT / "contracts" / "evidence-drive-folders.json"
DEFAULT_OUTPUT_PATH = REPO_ROOT / "compute-queue" / "vod-intake" / "queue.json"
DEFAULT_REGISTERED_SOURCES_PATH = REPO_ROOT / "vod-factory" / "sources"

TWITCH_VIDEO_RE = re.compile(r"^/videos/(\d+)$")
YOUTUBE_WATCH_RE = re.compile(r"^/(?:shorts|live)/([A-Za-z0-9_-]{6,})$")
YOUTUBE_ID_RE = re.compile(r"[A-Za-z0-9_-]{6,}")
SET19_TOKEN_RE = re.compile(r"\bset\s*19\b", re.IGNORECASE)
PRISMATIC_TOUR_PATTERN = r"prismatic[\s-]+tour"
SET19_CONTEXT_RE = re.compile(
    rf"\b(?:set\s*19|(?:patch|tft)\s+19\.\d+[a-z]?|(?P<prismatic_tour>{PRISMATIC_TOUR_PATTERN}))\b",
    re.IGNORECASE,
)
OTHER_SET_TITLE_RE = re.compile(r"\bset\s*(?!19\b)\d+(?:\.\d+)?\b", re.IGNORECASE)
FETCH_TRANSIENT_RE = re.compile(
    r"\b(?:429|5\d\d|timed?\s*out|timeout|connection(?:\s+was)?\s+reset|temporar(?:y|ily))\b",
    re.IGNORECASE,
)
SIDE_MODE_TITLE_RE = re.compile(r"\b(?:revival|hyper[\s-]+roll|double[\s-]+up|choncc)\b", re.IGNORECASE)
TFT_TOKEN_RE = re.compile(r"\btft\b|\bteamfight\s+tactics\b", re.IGNORECASE)
PATCH19_RE = re.compile(r"^19(?:\.[0-9a-zA-Z]+)?(?:-[a-zA-Z0-9]+)*$")
TITLE_PATCH19_RE = re.compile(r"(?<![\w.])19\.\d+[a-z]?\b", re.IGNORECASE)
REJECTED_LIVE_STATUSES = {"is_live", "is_upcoming", "post_live"}
REJECTED_AVAILABILITIES = {"private", "subscriber_only", "needs_auth", "premium_only"}
STATUS_PRECEDENCE = {
    status: rank for rank, status in enumerate(("queued", "downloading", "downloaded", "uploaded", "labeled", "verified"))
}
# The uploader bridge can persist either of these outcomes in an existing queue.
STATUS_PRECEDENCE.update(missing_local_file=STATUS_PRECEDENCE["queued"], skipped_duplicate=STATUS_PRECEDENCE["uploaded"])
ENRICHABLE_ITEM_KEYS = ("title", "channel", "duration_sec", "published_at", "patch")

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
    "set_id", "patch_id", "patch_status", "major_patch", "micro_patch", "hotfix_id",
    "environment", "ruleset_id", "candidate_patch_ids", "published_at_utc", "resolution_source",
    "lexicon_path", "lexicon_sha256",
)


@contextmanager
def file_lock(lock_path: pathlib.Path):
    """Acquire a sidecar file lock with a bounded wait."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lock:
        windows = os.name == "nt"
        retry_errnos = {errno.EACCES, errno.EAGAIN}
        if windows:
            import msvcrt

            retry_errnos.add(errno.EDEADLK)
        else:
            import fcntl

        deadline = time.monotonic() + 30
        while True:
            try:
                if windows:
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in retry_errnos:
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"Timed out acquiring lock: {lock_path}") from exc
                time.sleep(min(0.05, remaining))

        try:
            yield
        finally:
            if windows:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_UN)


def queue_lock(queue_path: pathlib.Path):
    """Serialize updates to one intake queue across all writers."""
    path = queue_path.resolve()
    return file_lock(path.with_name(f".{path.name}.lock"))


def write_json_atomic(path: pathlib.Path, doc: dict) -> None:
    """Replace a JSON file using a fully written temporary sibling."""
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
        ) as handle:
            temp_path = pathlib.Path(handle.name)
            json.dump(doc, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temp_path.replace(path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def load_target_vods_folder_id(config_path: pathlib.Path) -> str:
    if not config_path.exists():
        raise FileNotFoundError(f"Drive folder config not found: {config_path}")
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    folder_key = cfg.get("split_to_folder", {}).get("vods", "vods")
    folder_id = cfg.get("folders", {}).get(folder_key)
    if not folder_id:
        raise ValueError(f"Missing folder ID for 'vods' in {config_path}")
    return str(folder_id)


def canonicalize_vod_url(
    raw_url: str, *, platform_hint: str | None = None, reject_shorts: bool = True
) -> tuple[str, str, str] | None:
    """Return the platform, ID and tracking-free URL for a supported VOD."""
    text = (raw_url or "").strip()
    if (platform_hint or "").lower() == "youtube" and YOUTUBE_ID_RE.fullmatch(text):
        return ("youtube", text, f"https://www.youtube.com/watch?v={text}")

    try:
        parsed = urllib.parse.urlparse(text)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    host = parsed.netloc.lower().removeprefix("www.").removeprefix("m.")
    path = parsed.path.rstrip("/")

    if host == "twitch.tv":
        match = TWITCH_VIDEO_RE.fullmatch(path)
        if match:
            video_id = match.group(1)
            return ("twitch", video_id, f"https://www.twitch.tv/videos/{video_id}")
        return None

    if host == "youtu.be":
        video_id = path.strip("/").split("/")[0]
    elif host == "youtube.com":
        if reject_shorts and path.startswith("/shorts/"):
            return None
        if path == "/watch":
            query = urllib.parse.parse_qs(parsed.query)
            video_id = (query.get("v") or [""])[0].strip()
        else:
            match = YOUTUBE_WATCH_RE.fullmatch(path)
            video_id = match.group(1) if match else ""
    else:
        return None

    if YOUTUBE_ID_RE.fullmatch(video_id):
        return ("youtube", video_id, f"https://www.youtube.com/watch?v={video_id}")
    return None


def parse_duration_sec(raw_entry: dict[str, Any]) -> int | None:
    """Parse a positive duration in seconds, preserving unknown duration as None."""
    for key in ("duration_sec", "duration"):
        val = raw_entry.get(key)
        if isinstance(val, bool):
            continue
        if isinstance(val, str) and val.strip().isdecimal():
            val = int(val.strip())
        if isinstance(val, (int, float)) and 1 <= val < float("inf"):
            return int(val)
    return None


def _normalized_set_value(raw_entry: dict[str, Any]) -> str:
    explicit_set = raw_entry.get("set")
    if explicit_set is None:
        return ""
    return re.sub(r"^set\s+", "", str(explicit_set).strip(), flags=re.IGNORECASE)


def has_conflicting_set_metadata(raw_entry: dict[str, Any]) -> bool:
    set_value = _normalized_set_value(raw_entry)
    patch = str(raw_entry.get("patch") or "").strip()
    title = str(raw_entry.get("title") or "")
    return bool(
        (set_value and set_value != "19")
        or (patch and not PATCH19_RE.fullmatch(patch))
        or SIDE_MODE_TITLE_RE.search(title)
        or (OTHER_SET_TITLE_RE.search(title) and not SET19_TOKEN_RE.search(title))
    )


def is_set19_eligible(raw_entry: dict[str, Any]) -> bool:
    """Verify TFT Set 19 eligibility using supplied metadata."""
    if has_conflicting_set_metadata(raw_entry):
        return False
    if _normalized_set_value(raw_entry) == "19" or PATCH19_RE.fullmatch(
        str(raw_entry.get("patch") or "").strip()
    ):
        return True

    title = str(raw_entry.get("title") or "")
    description = str(raw_entry.get("description") or "")
    tags = raw_entry.get("tags") or []
    tags_text = " ".join(str(tag) for tag in tags) if isinstance(tags, list) else str(tags)
    combined = f"{title}\n{tags_text}\n{description}"
    has_tft_context = TFT_TOKEN_RE.search(combined)
    for match in SET19_CONTEXT_RE.finditer(combined):
        if match.lastgroup == "prismatic_tour":
            if not (SIDE_MODE_TITLE_RE.search(combined) or OTHER_SET_TITLE_RE.search(combined)):
                return True
        elif has_tft_context:
            return True
    if has_tft_context and TITLE_PATCH19_RE.search(combined):
        if not (SIDE_MODE_TITLE_RE.search(combined) or OTHER_SET_TITLE_RE.search(combined)):
            return True
    return False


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


def load_sharded_sources(
    path: pathlib.Path, *, shard_index: int = 0, shard_count: int = 1
) -> list[dict[str, Any]]:
    """Select sources by their zero-based position in the registry."""
    if not 0 <= shard_index < shard_count:
        raise ValueError("Expected 0 <= shard index < shard count")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != "tft.vod.intake.sources.v1":
        raise ValueError(f"Invalid VOD intake sources schema: {path}")
    sources = doc.get("sources")
    if not isinstance(sources, list):
        raise ValueError(f"Expected a list of VOD sources in {path}")
    return [source for index, source in enumerate(sources) if index % shard_count == shard_index]


def fetch_channel_entries(channel_url: str, *, max_items: int | None = None) -> list[dict[str, Any]]:
    """Inspect public channel or search metadata with media downloads disabled."""
    cmd = [
        "yt-dlp",
        "--ignore-config",
        "--flat-playlist",
        "--dump-single-json",
        "--skip-download",
    ]
    if max_items is not None:
        cmd.extend(["--playlist-end", str(max_items)])
    cmd.append(channel_url)
    proc = None
    for attempt in range(3):
        try:
            proc = subprocess.run(
                cmd, text=True, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
            )
            if proc.returncode == 0:
                break
            detail = proc.stderr.strip()
        except subprocess.TimeoutExpired:
            proc = None
            detail = "timeout"
        if attempt < 2 and (proc is None or FETCH_TRANSIENT_RE.search(detail)):
            time.sleep(2 ** attempt)
            continue
        raise RuntimeError(f"yt-dlp metadata fetch failed for {channel_url}: {detail}")
    assert proc is not None
    payload = json.loads(proc.stdout)
    entries = payload.get("entries") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return []
    channel_name = payload.get("uploader") or payload.get("channel")
    if not channel_name and not channel_url.startswith("ytsearch"):
        channel_name = payload.get("title")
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
    patch_registry_path: pathlib.Path | str = patch_registry.DEFAULT_REGISTRY,
    set_filter: str = "set19",
    allow_pbe: bool = False,
) -> dict[str, Any]:
    registry = patch_registry.load_patch_registry(patch_registry_path)
    filters = None if str(set_filter).strip().lower() == "all" else {
        token.strip().lower().replace(" ", "") for token in str(set_filter).split(",") if token.strip()
    }
    if filters is not None:
        filters = {token if token.startswith("set") else f"set{token}" for token in filters}
        unknown = filters - set(registry.get("sets", {}))
        if unknown:
            raise ValueError(f"Unknown set filter(s): {', '.join(sorted(unknown))}")
    known_urls = set(existing_sources or set())
    seen_keys: set[tuple[str, str]] = set()
    accepted: list[dict[str, Any]] = []
    stats = {
        "accepted": 0,
        "rejected_non_set19": 0,
        "rejected_duplicate": 0,
        "rejected_invalid": 0,
        "rejected_live_or_unavailable": 0,
    }
    if filters is None or filters != {"set19"}:
        stats["rejected_mode"] = 0

    for entry in raw_entries:
        if (
            entry.get("live_status") in REJECTED_LIVE_STATUSES
            or entry.get("availability") in REJECTED_AVAILABILITIES
            or entry.get("is_live") is True
            or entry.get("title") in ("[Private video]", "[Deleted video]", "[Unavailable video]")
        ):
            stats["rejected_live_or_unavailable"] += 1
            continue

        raw_url = str(entry.get("canonical_url") or entry.get("url") or entry.get("webpage_url") or entry.get("id") or "")
        hint = "youtube" if entry.get("ie_key") == "Youtube" else str(entry.get("platform") or "")
        canon = canonicalize_vod_url(raw_url, platform_hint=hint)
        if canon is None:
            stats["rejected_invalid"] += 1
            continue
        platform, video_id, canonical_url = canon

        source_status = str(entry.get("status") or "").strip().lower()
        trusted = trust_registered_sources and source_status == "registered"
        resolution = patch_registry.resolve_patch_metadata(entry, registry, allow_pbe=allow_pbe)
        selected_patch = next((p for p in registry.get("patches", [])
                               if p.get("patch_id") == resolution.patch_id and p.get("set_id") == resolution.set_id), None)
        if resolution.patch_status == "rejected_mode":
            if "rejected_mode" in stats: stats["rejected_mode"] += 1
            else: stats["rejected_non_set19"] += 1
            continue
        resolved_set = resolution.set_id
        explicit_set = _normalized_set_value(entry)
        explicit_set_id = f"set{explicit_set}" if explicit_set.isdecimal() else None
        patch_major = re.match(r"^(\d+)\.", str(entry.get("patch") or "").strip())
        patch_set_id = f"set{patch_major.group(1)}" if patch_major else None
        contradictory_set_metadata = (
            explicit_set_id is not None and (
                (resolved_set is not None and explicit_set_id != resolved_set)
                or (patch_set_id is not None and explicit_set_id != patch_set_id)
            )
        )
        conflicting_set_metadata = (
            has_conflicting_set_metadata(entry) if filters == {"set19"} else False
        )
        if contradictory_set_metadata or conflicting_set_metadata:
            stats["rejected_non_set19"] += 1
            continue
        if filters is not None and resolved_set and resolved_set not in filters:
            stats["rejected_non_set19"] += 1
            continue
        legacy_eligible = filters == {"set19"} and is_set19_eligible(entry)
        raw_tags = entry.get("tags") or ""
        if isinstance(raw_tags, (list, tuple, set)):
            tags_text = " ".join(str(tag or "") for tag in raw_tags)
        else:
            tags_text = str(raw_tags)
        searchable_pbe_text = " ".join(str(entry.get(k) or "") for k in ("title", "description")) + " " + tags_text
        explicit_pbe = str(entry.get("environment") or "").strip().lower() == "pbe" or bool(re.search(r"\bpbe\b", searchable_pbe_text, re.I)) or str(entry.get("patch") or "").lower().endswith("-pbe")
        legacy_patch_compat = legacy_eligible and resolution.reason == "PBE metadata is disabled" and not explicit_pbe
        if filters == {"set19"}:
            admitted = (
                legacy_eligible
                or (resolution.patch_status in {"resolved", "pinned"} and resolved_set == "set19")
                or (trusted and not conflicting_set_metadata)
            )
        elif filters is None:
            admitted = (
                resolution.patch_status in {"resolved", "pinned"}
                and resolved_set in registry.get("sets", {})
                and not conflicting_set_metadata
            )
        else:
            admitted = (
                resolution.patch_status in {"resolved", "pinned"}
                and resolved_set in filters
                and not conflicting_set_metadata
            )
        if source_status == "blocked" or (resolution.patch_status == "conflict" and not legacy_patch_compat) or not admitted:
            stats["rejected_non_set19"] += 1
            continue
        if (resolution.environment == "pbe" or explicit_pbe) and not allow_pbe:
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

        title_val = str(entry.get("title") or "").strip() or None
        patch_val = str(entry.get("patch") or "").strip()
        if not patch_val:
            match = TITLE_PATCH19_RE.search(title_val or "")
            patch_val = match.group(0).lower() if match else default_patch
        channel_val = str(entry.get("channel") or entry.get("uploader") or "").strip() or None
        published_val = str(entry.get("published_at") or entry.get("upload_date") or "").strip() or None

        item = {
            "platform": platform,
            "video_id": video_id,
            "canonical_url": canonical_url,
            "title": title_val,
            "channel": channel_val,
            "patch": resolution.patch_id if resolution.patch_status == "resolved" else patch_val,
            "duration_sec": duration_sec,
            "published_at": published_val,
            "status": "queued",
            "set_id": resolution.set_id,
            "patch_id": resolution.patch_id,
            "patch_status": resolution.patch_status,
            "major_patch": resolution.major_patch,
            "micro_patch": resolution.micro_patch,
            "hotfix_id": resolution.hotfix_id,
            "environment": resolution.environment,
            "ruleset_id": resolution.ruleset_id,
            "candidate_patch_ids": list(resolution.candidate_patch_ids),
            "published_at_utc": resolution.published_at_utc,
            "resolution_source": resolution.resolution_source,
            "lexicon_path": resolution.lexicon_path,
            "lexicon_sha256": selected_patch.get("lexicon_sha256") if selected_patch else None,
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


def _merge_item_metadata(item: dict[str, Any], other: dict[str, Any]) -> None:
    if STATUS_PRECEDENCE.get(other["status"], 0) > STATUS_PRECEDENCE.get(item["status"], 0):
        item["status"] = other["status"]
    for key in ENRICHABLE_ITEM_KEYS:
        if item[key] is not None and not (key == "patch" and item[key] == "19.x"):
            continue
        value = other[key]
        if key == "patch" and value != "19.x" and not TITLE_PATCH19_RE.fullmatch(str(value)):
            continue
        if value is not None:
            item[key] = value
    if (other.get("patch_status") in {"resolved", "pinned"}
            and other.get("patch_id") and other.get("ruleset_id")):
        resolution_bundle = (
            "patch", "patch_id", "patch_status", "set_id", "major_patch", "micro_patch",
            "hotfix_id", "environment", "ruleset_id", "candidate_patch_ids", "published_at_utc",
            "resolution_source", "lexicon_path", "lexicon_sha256",
        )
        for key in resolution_bundle:
            item[key] = other.get(key)


def merge_intake_queues(
    existing_queue: dict[str, Any] | None = None,
    shard_queues: list[dict[str, Any]] | None = None,
    *,
    target_drive_folder_id: str | None = None,
    existing_sources: set[str] | None = None,
) -> dict[str, Any]:
    """Merge queue documents, matching both video keys and canonical URLs."""
    existing_queue = existing_queue or {}
    queues = [existing_queue, *(shard_queues or [])]
    known_urls = {
        (canon[2] if (canon := canonicalize_vod_url(url, reject_shorts=False)) else url)
        for url in existing_sources or ()
    }
    groups: dict[int, tuple[dict[str, Any], set[str | tuple[str, str]]]] = {}
    group_by_alias: dict[str | tuple[str, str], int] = {}
    next_group_id = 0

    for index, queue in enumerate(queues):
        target_drive_folder_id = target_drive_folder_id or queue.get("target_drive_folder_id")
        for raw_item in queue.get("items", []):
            if not isinstance(raw_item, dict):
                continue
            platform = str(raw_item.get("platform") or "").lower()
            video_id = str(raw_item.get("video_id") or "")
            url = str(raw_item.get("canonical_url") or "")
            if not url and platform == "twitch" and video_id.isdecimal():
                url = f"https://www.twitch.tv/videos/{video_id}"
            canon = canonicalize_vod_url(url or video_id, platform_hint=platform, reject_shorts=index != 0)
            if canon is None:
                continue

            item = {key: raw_item.get(key) for key in ALLOWLISTED_ITEM_KEYS}
            item["platform"], item["video_id"], item["canonical_url"] = canon
            item["status"] = str(item["status"] or "").strip().lower() or "queued"
            item["duration_sec"] = parse_duration_sec(item)

            aliases: set[str | tuple[str, str]] = {canon[:2], canon[2]}
            if platform and video_id:
                aliases.add((platform, video_id))
            matches = sorted({group_by_alias[alias] for alias in aliases if alias in group_by_alias})
            if matches:
                group_id = matches[0]
                primary, primary_aliases = groups[group_id]
                for duplicate_id in matches[1:]:
                    duplicate, duplicate_aliases = groups.pop(duplicate_id)
                    _merge_item_metadata(primary, duplicate)
                    aliases.update(duplicate_aliases)
                _merge_item_metadata(primary, item)
                primary_aliases.update(aliases)
            else:
                group_id = next_group_id
                next_group_id += 1
                groups[group_id] = (item, aliases)
            for alias in aliases:
                group_by_alias[alias] = group_id

    items = [item for item, aliases in groups.values() if known_urls.isdisjoint(aliases)]
    items.sort(key=lambda item: (item["platform"], item["video_id"]))
    stats = dict(existing_queue.get("stats") or {})
    stats["accepted"] = len(items)
    return {
        "schema": "tft.vod.intake.queue.v1",
        "target_drive_folder_id": target_drive_folder_id,
        "items": items,
        "stats": stats,
    }


def _load_shard_queues(paths: list[str]) -> list[dict[str, Any]]:
    files = {}
    for value in paths:
        path = pathlib.Path(value)
        candidates = sorted(path.glob("*.json")) if path.is_dir() else [path]
        files.update(dict.fromkeys(file.resolve() for file in candidates))
    return [_read_queue(path) for path in files]


def _read_queue(path: pathlib.Path) -> dict[str, Any]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        raise ValueError(f"Invalid VOD intake queue: {path}")
    return doc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage-1 Set 19 VOD Intake Collector")
    parser.add_argument("--input-json", action="append", default=[], help="Metadata JSON file or directory")
    parser.add_argument("--channel-url", action="append", default=[], help="Public Twitch/YouTube channel URL")
    parser.add_argument("--sources-file", type=pathlib.Path, help="Ordered VOD source registry")
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--max-per-channel", type=int, help="Override the yt-dlp playlist limit")
    parser.add_argument("--continue-on-channel-error", action="store_true")
    parser.add_argument("--existing-queue", type=pathlib.Path, help="Intake queue to merge into the output")
    parser.add_argument("--merge-shards", action="append", default=[], help="Shard queue file or directory")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="Output intake queue JSON path")
    parser.add_argument(
        "--existing-manifest",
        action="append",
        default=[],
        help="Existing manifest file or directory to deduplicate against",
    )
    parser.add_argument("--min-duration-sec", type=int, default=600)
    parser.add_argument("--patch", default="19.x")
    parser.add_argument("--patch-registry", type=pathlib.Path, default=patch_registry.DEFAULT_REGISTRY)
    parser.add_argument("--set-filter", default="set19", help='Set id(s), comma separated, or "all"')
    parser.add_argument("--allow-pbe", action="store_true")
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
    if not any((args.input_json, args.channel_url, args.sources_file, args.merge_shards, args.existing_queue)):
        parser.error("Provide --input-json, --channel-url, --sources-file, --merge-shards or --existing-queue.")
    if not 0 <= args.shard_index < args.shard_count:
        parser.error("Expected 0 <= --shard-index < --shard-count.")
    if args.max_per_channel is not None and args.max_per_channel < 1:
        parser.error("--max-per-channel must be positive.")

    try:
        target_folder_id = load_target_vods_folder_id(pathlib.Path(args.config))
        known = load_existing_sources(args.existing_manifest)
        raw_entries: list[dict[str, Any]] = []
        for path_str in args.input_json:
            raw_entries.extend(load_entries_from_json_path(pathlib.Path(path_str)))

        sources = [{"url": url} for url in args.channel_url]
        if args.sources_file:
            sources.extend(load_sharded_sources(
                args.sources_file, shard_index=args.shard_index, shard_count=args.shard_count
            ))
        channel_errors = []
        for source in sources:
            url = source["url"]
            limit = args.max_per_channel if args.max_per_channel is not None else source.get("max_items")
            if source.get("kind") == "search" and source.get("max_items") is not None:
                limit = min(limit, source["max_items"])
            try:
                entries = fetch_channel_entries(url) if limit is None else fetch_channel_entries(url, max_items=limit)
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
                if not args.continue_on_channel_error:
                    raise
                channel_errors.append({"source": url, "error": str(exc)})
                print(str(exc), file=sys.stderr)
                continue
            for entry in entries:
                if not entry.get("platform") and source.get("platform"):
                    entry["platform"] = source["platform"]
            raw_entries.extend(entries)

        if args.trust_registered_sources and DEFAULT_REGISTERED_SOURCES_PATH.is_dir():
            raw_entries.extend(load_entries_from_json_path(DEFAULT_REGISTERED_SOURCES_PATH))

        queue_doc = collect_intake_queue(
            raw_entries,
            target_drive_folder_id=target_folder_id,
            existing_sources=known,
            min_duration_sec=args.min_duration_sec,
            default_patch=args.patch,
            trust_registered_sources=args.trust_registered_sources,
            patch_registry_path=args.patch_registry, set_filter=args.set_filter, allow_pbe=args.allow_pbe,
        )
        out_path = pathlib.Path(args.output)
        with queue_lock(out_path):
            existing_path = args.existing_queue or (out_path if out_path.exists() else None)
            if args.merge_shards or existing_path:
                existing = (
                    _read_queue(existing_path)
                    if existing_path and existing_path.exists() and existing_path.stat().st_size > 0
                    else None
                )
                shards = _load_shard_queues(args.merge_shards)
                if raw_entries:
                    shards.append(queue_doc)
                queue_doc = merge_intake_queues(
                    existing, shards, target_drive_folder_id=target_folder_id, existing_sources=known
                )
            if args.continue_on_channel_error:
                queue_doc["channel_errors"] = channel_errors
            write_json_atomic(out_path, queue_doc)
        print(json.dumps({"output": str(out_path), "stats": queue_doc["stats"]}, indent=2))
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
