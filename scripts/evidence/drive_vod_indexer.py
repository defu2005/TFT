#!/usr/bin/env python3
"""Index, tag (Set/Patch via patch_registry), smart-extract frames, and ingest Drive VODs."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import patch_registry  # noqa: E402
from vod_intake_collector import canonicalize_vod_url, queue_lock, write_json_atomic  # noqa: E402

SCHEMA_DRIVE_INDEX = "tft.vod.drive_index.v1"
VIDEO_EXTS = frozenset({".mp4", ".mkv", ".webm", ".mov"})
SEALED_RE = re.compile(r"holdout[\W_]*sealed|sealed[\W_]*holdout", re.I)
WINDOWS_RESERVED_RE = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)

TWITCH_PART_RE = re.compile(
    r"^(?P<channel>[A-Za-z0-9_-]+)_VOD(?P<vod_id>\d+)_(?P<game>Game\d+)_Part(?P<part>\d+)$",
    re.I,
)
TWITCH_FOLDER_RE = re.compile(r"VOD(?P<vod_id>\d+)|(?P<vod_num>\d{9,11})", re.I)
YT_NAME_RE = re.compile(r"(?:^|[-_])(?P<vid>[A-Za-z0-9_-]{11})(?:$|[-_])")
DATE_HINT_RE = re.compile(r"(20\d{2}[-_]?(?:0[1-9]|1[0-2])[-_]?(?:0[1-9]|[12]\d|3[01]))")
VIDEO_FORMAT = "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best"


def _assert_not_sealed_path(path: Path, label: str = "path") -> None:
    for candidate in (str(path), str(path.resolve(strict=False))):
        norm = candidate.replace("\\", "/")
        if SEALED_RE.search(norm):
            raise ValueError(f"Policy violation: holdout-sealed forbidden in {label}: {path}")


def _assert_not_sealed_value(value: Any, label: str = "input") -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _assert_not_sealed_value(k, label)
            _assert_not_sealed_value(v, label)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _assert_not_sealed_value(item, label)
    elif value is not None and SEALED_RE.search(str(value)):
        raise ValueError(f"Policy violation: holdout-sealed reference in {label}")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def parse_vod_filename(path: Path) -> dict[str, Any]:
    """Extract platform, channel, vod_id, game/part, and date hints from Drive filenames/folders."""
    stem = path.stem
    parents_text = " ".join(p.name for p in list(path.parents)[:3])

    m_tw = TWITCH_PART_RE.match(stem)
    if m_tw:
        channel = m_tw.group("channel")
        vod_id = m_tw.group("vod_id")
        game = m_tw.group("game")
        part = int(m_tw.group("part"))
        return {
            "platform": "twitch",
            "channel": channel,
            "video_id": vod_id,
            "game_label": game,
            "part_index": part,
            "group_key": f"twitch:{vod_id}:{game.lower()}",
        }

    m_yt = YT_NAME_RE.search(stem)
    if m_yt and ("youtube" in stem.lower() or "youtube" in parents_text.lower() or len(stem) == 11):
        vid = m_yt.group("vid")
        return {
            "platform": "youtube",
            "channel": None,
            "video_id": vid,
            "game_label": None,
            "part_index": None,
            "group_key": f"youtube:{vid}",
        }

    m_tw_dir = TWITCH_FOLDER_RE.search(stem) or TWITCH_FOLDER_RE.search(parents_text)
    if m_tw_dir:
        vod_id = m_tw_dir.group("vod_id") or m_tw_dir.group("vod_num")
        return {
            "platform": "twitch",
            "channel": None,
            "video_id": vod_id,
            "game_label": None,
            "part_index": None,
            "group_key": f"twitch:{vod_id}",
        }

    return {
        "platform": None,
        "channel": None,
        "video_id": None,
        "game_label": None,
        "part_index": None,
        "group_key": f"file:{stem}",
    }


def _collect_sidecar_text(
    video_path: Path,
    video_id: str | None,
    drive_root_resolved: Path,
    *,
    split: str,
) -> tuple[str, str | None]:
    """Read sibling README/Manifest notes strictly inside drive_root without crossing sealed paths."""
    snippets: list[str] = [video_path.stem.replace("_", " ")]
    for parent in list(video_path.parents)[:2]:
        try:
            parent_resolved = parent.resolve(strict=False)
        except OSError:
            continue
        if not parent_resolved.is_relative_to(drive_root_resolved):
            continue
        snippets.append(parent.name.replace("_", " "))
        for candidate in ([parent / "README.txt"] + sorted(parent.glob(f"*{video_id}*.txt"))[:4] + sorted(parent.glob(f"*{video_id}*.json"))[:4] if video_id else [parent / "README.txt"]):
            if not candidate.is_file():
                continue
            if split != "holdout-sealed":
                _assert_not_sealed_path(candidate, "sidecar")
            txt = candidate.read_text(encoding="utf-8", errors="replace")[:4000]
            if split != "holdout-sealed":
                _assert_not_sealed_value(txt, f"sidecar {candidate.name}")
            snippets.append(txt)

    combined = "\n".join(snippets)
    m_date = DATE_HINT_RE.search(combined)
    date_hint = m_date.group(1).replace("-", "").replace("_", "") if m_date else None
    return combined, date_hint


def index_drive_vods(
    drive_root: Path,
    *,
    split: str = "calibration",
    compute_sha256: bool = False,
    registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Scan Drive VOD files recursively, resolve Set/Patch, and group multi-part Twitch games."""
    if split != "holdout-sealed":
        _assert_not_sealed_path(drive_root, split)
    if not drive_root.is_dir():
        raise FileNotFoundError(f"Drive root does not exist: {drive_root}")

    drive_root_resolved = drive_root.resolve()
    reg = registry or patch_registry.load_patch_registry()
    records: list[dict[str, Any]] = []
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for p in sorted(drive_root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in VIDEO_EXTS:
            continue
        if split != "holdout-sealed":
            _assert_not_sealed_path(p, split)
        parsed = parse_vod_filename(p)
        sidecar_text, date_hint = _collect_sidecar_text(p, parsed.get("video_id"), drive_root_resolved, split=split)

        res = patch_registry.resolve_patch_metadata(
            {
                "title": sidecar_text,
                "upload_date": date_hint,
            },
            reg,
        )
        stat = p.stat()
        row: dict[str, Any] = {
            "relpath": str(p.relative_to(drive_root)).replace("\\", "/"),
            "abs_path": str(p.resolve()),
            "file_name": p.name,
            "size_bytes": int(stat.st_size),
            "sha256": _sha256_file(p) if compute_sha256 else None,
            "platform": parsed["platform"],
            "channel": parsed["channel"],
            "video_id": parsed["video_id"],
            "game_label": parsed["game_label"],
            "part_index": parsed["part_index"],
            "group_key": parsed["group_key"],
            "set_id": res.set_id,
            "patch_id": res.patch_id,
            "patch_status": res.patch_status,
            "ruleset_id": res.ruleset_id,
            "candidate_patch_ids": list(res.candidate_patch_ids),
            "published_at_hint": res.published_at_utc,
            "split": split,
            "evidence_kind": "real",
        }
        records.append(row)
        groups[row["group_key"]].append(row)

    group_entries = []
    for gkey, items in sorted(groups.items()):
        items_sorted = sorted(items, key=lambda x: (x["part_index"] if x["part_index"] is not None else 0, x["relpath"]))
        first = items_sorted[0]
        uniq_sets = {i["set_id"] for i in items_sorted if i["set_id"] is not None}
        uniq_patches = {i["patch_id"] for i in items_sorted if i["patch_id"] is not None}
        g_set = next(iter(uniq_sets)) if len(uniq_sets) == 1 else None
        if len(uniq_patches) > 1 or len(uniq_sets) > 1:
            g_patch = None
            g_status = "conflict"
        else:
            g_patch = next(iter(uniq_patches), None)
            g_status = first["patch_status"]
        group_entries.append(
            {
                "group_key": gkey,
                "platform": first["platform"],
                "channel": first["channel"],
                "video_id": first["video_id"],
                "game_label": first["game_label"],
                "part_count": len(items_sorted),
                "total_bytes": sum(i["size_bytes"] for i in items_sorted),
                "set_id": g_set,
                "patch_id": g_patch,
                "patch_status": g_status,
                "files": [i["relpath"] for i in items_sorted],
            }
        )

    total_bytes = sum(r["size_bytes"] for r in records)
    set_counts = Counter(r["set_id"] or "unknown" for r in records)
    patch_counts = Counter(r["patch_id"] or f"{r['patch_status']}:{r['set_id'] or 'unknown'}" for r in records)

    return {
        "schema": SCHEMA_DRIVE_INDEX,
        "evidence_kind": "real",
        "split": split,
        "drive_root": str(drive_root_resolved),
        "total_files": len(records),
        "groups_count": len(group_entries),
        "total_bytes": total_bytes,
        "total_gb": round(total_bytes / (1024**3), 3),
        "set_summary": dict(sorted(set_counts.items())),
        "patch_summary": dict(sorted(patch_counts.items())),
        "groups": group_entries,
        "files": records,
    }


def _safe_frame_subdir(relpath: str, stem: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "video"
    if WINDOWS_RESERVED_RE.match(slug):
        slug = f"v_{slug}"
    digest = hashlib.sha256(relpath.encode("utf-8")).hexdigest()[:8]
    return f"{slug[:64]}_{digest}"


def extract_smart_frames(
    index_doc: dict[str, Any],
    frames_out_dir: Path,
    *,
    fps: float = 1.0,
    max_videos: int | None = None,
    workers: int = 4,
    dedupe: bool = True,
    ffmpeg_timeout_s: int = 600,
) -> dict[str, Any]:
    """Extract compact 1-fps (with optional mpdecimate frame dedupe) JPEGs using ffmpeg."""
    if not math.isfinite(fps) or fps <= 0.0:
        raise ValueError(f"fps must be finite and > 0, got {fps!r}")
    if "holdout" in str(index_doc.get("split", "")).lower():
        raise ValueError("Policy violation: refuse frame extraction from holdout manifest")
    _assert_not_sealed_path(frames_out_dir, "frames_out_dir")
    frames_out_dir.mkdir(parents=True, exist_ok=True)
    items = list(index_doc.get("files") or [])
    if max_videos is not None:
        items = items[:max_videos]

    for item in items:
        if "holdout" in str(item.get("split", "")).lower():
            raise ValueError(f"Policy violation: holdout item {item.get('file_name')!r} in extract_smart_frames")
        _assert_not_sealed_path(Path(str(item["abs_path"])), "item abs_path")

    vf = f"fps={fps}"
    if dedupe:
        vf += ",mpdecimate=hi=64*12:lo=64*5:frac=0.33,setpts=N/FRAME_RATE/TB"

    def _run_one(item: dict[str, Any]) -> dict[str, Any]:
        src = Path(item["abs_path"]).resolve()
        sub_name = _safe_frame_subdir(str(item.get("relpath") or src.name), src.stem)
        sub = (frames_out_dir / sub_name).resolve()
        existing = sorted(sub.glob("*.jpg")) if sub.is_dir() else []
        if existing:
            return {"file": item["file_name"], "status": "skipped_existing", "frames": len(existing), "dir": str(sub)}
        sub.mkdir(parents=True, exist_ok=True)
        out_pat = str(sub / f"{sub_name}_%05d.jpg")
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf", vf, "-q:v", "4", out_pat]
        try:
            proc = subprocess.run(
                cmd, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=ffmpeg_timeout_s
            )
            frames = sorted(sub.glob("*.jpg"))
            return {
                "file": item["file_name"],
                "status": "ok" if proc.returncode == 0 else "failed",
                "frames": len(frames),
                "dir": str(sub),
                "stderr": proc.stderr.strip()[:300] if proc.returncode != 0 else "",
            }
        except Exception as exc:
            return {
                "file": item["file_name"],
                "status": "failed",
                "frames": len(sorted(sub.glob("*.jpg"))),
                "dir": str(sub),
                "stderr": f"{type(exc).__name__}: {exc}",
            }

    results = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for res in ex.map(_run_one, items):
            results.append(res)
    return {
        "processed": len(results),
        "ok": sum(1 for r in results if r["status"] in ("ok", "skipped_existing")),
        "total_frames": sum(r["frames"] for r in results),
        "results": results,
    }


def _holdout_sealed_ids(repo_root: Path) -> set[tuple[str, str]]:
    known: set[tuple[str, str]] = set()
    holdout_path = repo_root / "manifests" / "evidence" / "holdout-sealed.manifest.json"
    if not holdout_path.is_file():
        return known
    doc = json.loads(holdout_path.read_text(encoding="utf-8"))
    for row in [*(doc.get("entries") or []), *(doc.get("vod_assignments") or [])]:
        if not isinstance(row, dict):
            continue
        vid = row.get("video_id")
        url = str(row.get("canonical_url") or row.get("source") or "")
        plat = str(row.get("platform") or ("twitch" if "twitch.tv" in url.lower() else "youtube")).lower()
        if vid:
            known.add((plat, str(vid)))
        elif url:
            canon = canonicalize_vod_url(url, platform_hint=plat)
            if canon:
                known.add((canon[0], canon[1]))
    return known


def download_queue_to_drive(
    queue_path: Path,
    drive_vod_dir: Path,
    *,
    limit: int = 10,
    workers: int = 4,
    concurrent_fragments: int = 16,
    download_timeout_s: int = 1800,
    repo_root: Path = REPO_ROOT,
) -> dict[str, Any]:
    """Multi-threaded yt-dlp direct download of queued calibration Set 19 VODs into mounted Drive."""
    _assert_not_sealed_path(queue_path, "queue_path")
    _assert_not_sealed_path(drive_vod_dir, "drive_vod_dir")
    doc = json.loads(queue_path.read_text(encoding="utf-8"))
    _assert_not_sealed_value(doc, "queue")
    if "holdout" in str(doc.get("split", "")).lower():
        raise ValueError("Policy violation: refuse downloading holdout queue into calibration Drive")

    sealed_ids = _holdout_sealed_ids(repo_root)
    drive_vod_dir.mkdir(parents=True, exist_ok=True)
    items = doc.get("items") or []
    pending = [it for it in items if isinstance(it, dict) and it.get("status", "queued") == "queued"][:limit]

    def _download_one(it: dict[str, Any]) -> tuple[tuple[str, str], bool, str]:
        url = str(it.get("canonical_url") or "")
        canon = canonicalize_vod_url(url, platform_hint=it.get("platform"))
        if not canon:
            return (str(it.get("platform") or ""), str(it.get("video_id") or "")), False, "invalid canonical url"
        plat, vid, clean_url = canon
        if (plat, vid) in sealed_ids:
            raise ValueError(f"Policy violation: {(plat, vid)} belongs to holdout-sealed")
        out_tmpl = str(drive_vod_dir.resolve() / f"{plat}-{vid}.%(ext)s")
        cmd = [
            "yt-dlp",
            "--ignore-config",
            "--no-playlist",
            "--concurrent-fragments",
            str(max(1, concurrent_fragments)),
            "-f",
            VIDEO_FORMAT,
            "--merge-output-format",
            "mp4",
            "-o",
            out_tmpl,
            "--",
            clean_url,
        ]
        try:
            proc = subprocess.run(
                cmd, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=download_timeout_s
            )
            if proc.returncode != 0:
                return (plat, vid), False, proc.stderr.strip()[-300:]
            return (plat, vid), True, "downloaded"
        except Exception as exc:
            return (plat, vid), False, f"{type(exc).__name__}: {exc}"

    outcomes: dict[tuple[str, str], tuple[bool, str]] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [ex.submit(_download_one, it) for it in pending]
        for fut in as_completed(futs):
            key, ok, msg = fut.result()
            outcomes[key] = (ok, msg)

    with queue_lock(queue_path):
        fresh = json.loads(queue_path.read_text(encoding="utf-8"))
        for it in fresh.get("items") or []:
            if not isinstance(it, dict) or it.get("status", "queued") != "queued":
                continue
            canon = canonicalize_vod_url(str(it.get("canonical_url") or ""), platform_hint=it.get("platform"))
            key = (canon[0], canon[1]) if canon else (str(it.get("platform") or ""), str(it.get("video_id") or ""))
            if key in outcomes:
                ok, msg = outcomes[key]
                if ok:
                    it["status"] = "downloaded"
                else:
                    it["last_error"] = msg

        write_json_atomic(queue_path, fresh)

    return {
        "attempted": len(pending),
        "downloaded": sum(1 for ok, _ in outcomes.values() if ok),
        "failed": sum(1 for ok, _ in outcomes.values() if not ok),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--drive-root", type=Path, required=True, help="Mounted Drive VOD directory.")
    p.add_argument("--split", choices=("calibration", "holdout-sealed"), default="calibration")
    p.add_argument("--out", type=Path, default=None, help="Output drive index manifest JSON.")
    p.add_argument("--hash", action="store_true", help="Compute SHA-256 digests for indexed videos.")
    p.add_argument("--extract-frames", type=Path, default=None, help="Extract 1-fps deduped JPEGs to this directory.")
    p.add_argument("--fps", type=float, default=1.0)
    p.add_argument("--max-videos", type=int, default=None)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--download-queue", type=Path, default=None, help="Optional intake queue JSON to download via yt-dlp.")
    p.add_argument("--download-limit", type=int, default=10)
    args = p.parse_args(argv)

    if args.split != "holdout-sealed":
        _assert_not_sealed_path(args.drive_root, "drive_root")
    if args.out is not None and args.split != "holdout-sealed":
        _assert_not_sealed_path(args.out, "output path")
    if args.download_queue is not None:
        dl = download_queue_to_drive(
            args.download_queue, args.drive_root, limit=args.download_limit, workers=args.workers
        )
        print(json.dumps({"download": dl}, indent=2))

    index_doc = index_drive_vods(args.drive_root, split=args.split, compute_sha256=args.hash)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(index_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    summary = {
        "schema": index_doc["schema"],
        "total_files": index_doc["total_files"],
        "groups_count": index_doc["groups_count"],
        "total_gb": index_doc["total_gb"],
        "set_summary": index_doc["set_summary"],
        "patch_summary": index_doc["patch_summary"],
    }
    if args.extract_frames is not None:
        summary["frames"] = extract_smart_frames(
            index_doc, args.extract_frames, fps=args.fps, max_videos=args.max_videos, workers=args.workers
        )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
