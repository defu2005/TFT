#!/usr/bin/env python3
"""Audit channel tabs in the VOD intake source contract without downloading media."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
from typing import Any
from urllib.parse import urlsplit

if __package__:
    from .vod_intake_collector import REPO_ROOT, load_sharded_sources
else:
    from vod_intake_collector import REPO_ROOT, load_sharded_sources

DEFAULT_SOURCES_FILE = REPO_ROOT / "contracts" / "vod-intake-sources.json"
STATES = ("ALIVE", "WRONG_TAB", "TRANSIENT_ERROR", "DEAD_CONFIRMED")
TRANSIENT_RE = re.compile(
    r"\b(?:(?:http(?:\s+error)?|status(?:\s+code)?|response\s+code)\s*:?\s*(?:403|429|5\d\d)"
    r"|403\s+forbidden|429\s+too many requests|timed?\s*out|timeout|connection(?:\s+was)?\s+reset|proxy\w*"
    r"|not a bot|captcha|consent|sign in|login|geo[- ]?block\w*|not available in your country)\b",
    re.IGNORECASE,
)
NOT_FOUND_RE = re.compile(
    r"\b(?:(?:http(?:\s+error)?|status(?:\s+code)?|response\s+code)\s*:?\s*404"
    r"|404\s+not found|channel(?:\s+was)?\s+not found)\b",
    re.IGNORECASE,
)
MISSING_TAB_RE = re.compile(r"\bdoes not have (?:an?\s+)?['\"]?(?:videos|streams)['\"]?\s+tab\b", re.IGNORECASE)


def _probe(url: str) -> tuple[str, int, str]:
    cmd = [
        "yt-dlp", "--ignore-config", "--flat-playlist", "--playlist-end", "5",
        "--dump-single-json", "--skip-download", url,
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
        )
    except subprocess.TimeoutExpired:
        return "TRANSIENT_ERROR", 0, "yt-dlp timed out"
    except OSError as exc:
        return "TRANSIENT_ERROR", 0, str(exc)

    detail = result.stderr.strip()
    if result.returncode == 0:
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            payload = None
        entries = payload.get("entries") if isinstance(payload, dict) else None
        if isinstance(entries, list):
            if entries:
                return "ALIVE", len(entries), ""
            if not TRANSIENT_RE.search(detail) and "ERROR:" not in detail:
                return "EMPTY_TAB", 0, detail

    # Transient evidence takes precedence over any not-found or missing-tab message.
    if TRANSIENT_RE.search(detail):
        return "TRANSIENT_ERROR", 0, detail
    if NOT_FOUND_RE.search(detail):
        return "DEAD_CONFIRMED", 0, detail
    if MISSING_TAB_RE.search(detail):
        return "EMPTY_TAB", 0, detail
    return "TRANSIENT_ERROR", 0, detail or "yt-dlp returned no usable playlist response"


def verify_channel(source: dict[str, Any]) -> dict[str, Any]:
    """Probe a channel's configured tab and its alternate when needed."""
    url = source["url"]
    status, count, detail = _probe(url)
    report = {"id": source["id"], "url": url, "status": status, "entry_count": count}
    if detail:
        report["detail"] = detail
    if status != "EMPTY_TAB":
        return report

    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    base, _, tab = parsed.path.rstrip("/").rpartition("/")
    if not (host == "youtube.com" or host.endswith(".youtube.com")) or tab not in {"videos", "streams"}:
        report.update(status="TRANSIENT_ERROR", detail="No alternate videos or streams tab to verify")
        return report

    alternate_tab = "streams" if tab == "videos" else "videos"
    alternate_url = parsed._replace(path=f"{base}/{alternate_tab}").geturl()
    status, count, detail = _probe(alternate_url)
    if status == "ALIVE":
        report.update(status="WRONG_TAB", entry_count=count, suggested_url=alternate_url)
    elif status == "EMPTY_TAB":
        report.update(status="DEAD_CONFIRMED", detail="Both videos and streams tabs are empty or unavailable")
    elif status == "DEAD_CONFIRMED":
        report.update(
            status="TRANSIENT_ERROR",
            detail=detail or "Alternate tab unavailable; cannot confirm channel is dead",
        )
    else:
        report.update(status=status, detail=detail)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources-file", type=pathlib.Path, default=DEFAULT_SOURCES_FILE)
    parser.add_argument("--json", action="store_true", help="Print the audit as JSON")
    parser.add_argument("--fail-on-dead", action="store_true", help="Fail for dead channels or wrong tabs")
    args = parser.parse_args(argv)

    try:
        sources = load_sharded_sources(args.sources_file)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    results = [verify_channel(source) for source in sources if source.get("kind") == "channel"]
    counts = dict.fromkeys(STATES, 0)
    for result in results:
        counts[result["status"]] += 1

    if args.json:
        print(json.dumps({"counts": counts, "sources": results}, indent=2))
    else:
        for result in results:
            suffix = result.get("suggested_url") or result.get("detail")
            print(f"{result['status']} {result['id']} {result['url']}" + (f" ({suffix})" if suffix else ""))
        print(" ".join(f"{status}={count}" for status, count in counts.items()))

    return int(args.fail_on_dead and (counts["DEAD_CONFIRMED"] > 0 or counts["WRONG_TAB"] > 0))


if __name__ == "__main__":
    raise SystemExit(main())
