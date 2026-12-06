#!/usr/bin/env python3
"""Run independent TFT VOD drafts in ChatGPT Web and gate canonical labels."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from contextlib import redirect_stdout
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
from typing import Any
import zipfile

import chat_worker

SKILL_ROOT = Path(__file__).resolve().parents[2] / "skills" / "tft-vod-vision"
SCRIPTS = str(SKILL_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import canonicalize_vod_output
import check_consistency
import sanity_check_vod_output
from pack_skill_bundle import pack_skill_bundle, read_bundle_version

BUNDLE_VERSION = read_bundle_version(SKILL_ROOT)
DEFAULT_BUNDLE = SKILL_ROOT / "dist" / f"tft-vod-vision-{BUNDLE_VERSION}.zip"
DEFAULT_LEXICON = canonicalize_vod_output.DEFAULT_LEXICON
PASS_NAMES = ("pass_1", "pass_2")
PROMOTE = "PROMOTE_CANONICAL"
CONVERSATION_URL = re.compile(r"https://chatgpt\.com/(?:[^/?#]+/)*c/([^/?#]+)/?")


def _json_bytes(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")


def _file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _inspect_draft(
    path: Path, raw: bytes, lexicon_path: Path,
) -> tuple[dict[str, Any], tuple[bytes, bytes] | None]:
    details: dict[str, Any] = {"path": str(path)}
    try:
        details["sha256"] = _file_hash(raw)
        document = json.loads(raw.decode("utf-8"))
        if not isinstance(document, dict):
            raise ValueError("draft must be a JSON object")
        document.pop("_canonicalization_audit", None)
        _json_bytes(document)
        details["empty"] = document.get("timeline") == [] and document.get("events") == []
        canonical, audit = canonicalize_vod_output.canonicalize_document(
            document, lexicon_path=lexicon_path, require_complete=True,
        )
        details["audit"] = audit
        if audit["valid"]:
            # Consistency aligns these fields. A bare timestamp carries no state to compare.
            for index, row in enumerate(canonical["timeline"]):
                if not isinstance(row, dict):
                    audit["invariant_errors"].append(f"timeline[{index}]: expected object")
                elif not check_consistency._timeline_fields(row):
                    audit["invariant_errors"].append(f"timeline[{index}]: missing comparable state")
            for index, row in enumerate(canonical["boundary_candidates"]):
                if not isinstance(row, dict):
                    audit["invariant_errors"].append(f"boundary_candidates[{index}]: expected object")
            audit["valid"] = not audit["invariant_errors"]
        if audit["valid"]:
            sanity = sanity_check_vod_output.validate_document(canonical, lexicon_path=lexicon_path)
            details["sanity_check"] = sanity
            audit["valid"] = bool(sanity["valid"])
        if audit["valid"]:
            return details, (raw, _json_bytes(canonical))
        return details, None
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        details["error"] = str(error)
        return details, None


def _publish(out_dir: Path, canonical: bytes, receipt: bytes) -> tuple[Path, Path]:
    """Expose the label and its receipt together, preserving any earlier publication."""
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = out_dir / "labels"
    canonical_path = labels / "canonical.json"
    receipt_path = labels / "promotion_receipt.json"
    with tempfile.TemporaryDirectory(prefix=".promotion-", dir=out_dir) as temporary:
        staging = Path(temporary) / "labels"
        staging.mkdir()
        (staging / canonical_path.name).write_bytes(canonical)
        (staging / receipt_path.name).write_bytes(receipt)
        try:
            staging.rename(labels)
        except OSError:
            if not (canonical_path.is_file() and receipt_path.is_file()
                    and canonical_path.read_bytes() == canonical and receipt_path.read_bytes() == receipt):
                raise
    return canonical_path, receipt_path


def promote_dual_pass(
    pass1_path: Path,
    pass2_path: Path,
    *,
    vod_id: str,
    out_dir: Path,
    lexicon_path: Path = DEFAULT_LEXICON,
    tolerance_ms: int = 100,
) -> dict[str, Any]:
    """Evaluate two JSON drafts. Return the verdict, audits and any conflicts."""
    if tolerance_ms < 0:
        raise ValueError("PTS tolerance must be nonnegative")

    paths = [pass1_path, pass2_path]
    runs = [{"name": name, "path": str(path)} for name, path in zip(PASS_NAMES, paths)]
    report: dict[str, Any] = {"vod_id": vod_id, "pts_tolerance_ms": tolerance_ms, "runs": runs}
    try:
        with pass1_path.open("rb") as first, pass2_path.open("rb") as second:
            stat1 = os.fstat(first.fileno())
            stat2 = os.fstat(second.fileno())
            if os.path.samestat(stat1, stat2):
                return {**report, "verdict": "REJECT_INCOMPLETE", "error": "two distinct draft files are required"}
            raw_drafts = [first.read(), second.read()]
    except OSError as error:
        return {**report, "verdict": "REJECT_INCOMPLETE", "error": str(error)}

    snapshots = []
    for run, path, raw in zip(runs, paths, raw_drafts):
        details, snapshot = _inspect_draft(path, raw, lexicon_path)
        run.update(details)
        if snapshot is not None:
            snapshots.append(snapshot)

    if any(run.get("empty") for run in runs):
        return {**report, "verdict": "REJECT_EMPTY"}
    if len(snapshots) != len(paths):
        return {**report, "verdict": "REJECT_INCOMPLETE"}

    try:
        with tempfile.TemporaryDirectory(prefix="dual-pass-check-") as temporary:
            snapshot_paths = [Path(temporary) / f"{name}.json" for name in PASS_NAMES]
            for snapshot_path, (raw, _) in zip(snapshot_paths, snapshots):
                snapshot_path.write_bytes(raw)
            consistency = check_consistency.check_consistency(
                snapshot_paths, tolerance_ms * 1_000_000, lexicon_path,
            )
        original_paths = {str(snapshot): str(path) for snapshot, path in zip(snapshot_paths, paths)}
        for pair in consistency["pairs"]:
            pair["run_a"] = original_paths[pair["run_a"]]
            pair["run_b"] = original_paths[pair["run_b"]]
        for error in consistency["errors"]:
            error["run"] = original_paths[error["run"]]
        report["consistency"] = consistency
        if consistency["errors"]:
            return {**report, "verdict": "REJECT_INCOMPLETE"}
        if consistency["verdict"] != PROMOTE:
            return {**report, "verdict": "HOLD_FOR_REVIEW"}

        _, canonical = snapshots[0]
        receipt = {
            **report,
            "verdict": PROMOTE,
            "canonical_file": "canonical.json",
            "canonical_sha256": _file_hash(canonical),
            "canonical_from": PASS_NAMES[0],
        }
        canonical_path, receipt_path = _publish(out_dir, canonical, _json_bytes(receipt))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        return {**report, "verdict": "HOLD_FOR_REVIEW", "error": str(error)}
    return {**receipt, "canonical_path": str(canonical_path), "receipt_path": str(receipt_path)}


@dataclass(frozen=True)
class ChatPass:
    name: str
    slot: chat_worker.SessionSlot
    vod_id: str
    bundle: Path
    clip: Path
    job: Path | None
    draft_path: Path


ChatCallback = Callable[[ChatPass], Awaitable[dict[str, Any] | None]]


def _packet(bundle: Path, clip: Path, job: Path | None, target: Path) -> None:
    """Extend the packed skill with the input files understood by the bundle worker."""
    shutil.copyfile(bundle, target)
    with zipfile.ZipFile(target, "a") as packet:
        packet.write(clip, "input/vod.mp4")
        if job is not None:
            packet.write(job, "input/job.json")


async def _run_web_passes(pool: chat_worker.SessionPool, requests: list[ChatPass]) -> None:
    from playwright.async_api import Error as BrowserError, async_playwright

    root = requests[0].draft_path.parent
    packet_path = root / DEFAULT_BUNDLE.name
    _packet(requests[0].bundle, requests[0].clip, requests[0].job, packet_path)
    packet_job = (packet_path, None, None, chat_worker.digest(packet_path))
    args = argparse.Namespace(
        out=root, persistent_tabs=True, bundle=packet_path, upload_timeout=300, timeout=1800,
    )
    pages: dict[str, Any] = {}
    conversations: set[str] = set()
    reserved = {match[1] for request in requests if (match := CONVERSATION_URL.fullmatch(request.slot.url))}
    chat_worker.PROFILE.mkdir(parents=True, exist_ok=True)
    try:
        async with async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                str(chat_worker.PROFILE.resolve()), headless=False, channel="chrome",
            )
            try:
                for request in requests:
                    # The pool rotates to a different slot after each submitted turn.
                    if pool.pick_session() is not request.slot:
                        raise RuntimeError("a separate ChatGPT Web session is unavailable")
                    page = await context.new_page()
                    pages[request.slot.slot_id] = page
                    await page.goto(request.slot.url, wait_until="domcontentloaded", timeout=60_000)
                    await page.locator(chat_worker.COMPOSER).wait_for(state="visible", timeout=30_000)
                    assistant = page.locator(chat_worker.ASSISTANT)
                    previous_replies = await assistant.count()
                    root_prompt = (
                        f"VOD ID: {json.dumps(request.vod_id)}. Independent draft: {request.name}.\n"
                        "Unpack the attached ZIP and apply the TFT VOD Vision SKILL.md and "
                        "references/long-vod-determinism.md to input/vod.mp4. Use input/job.json "
                        "for the source PTS and core boundaries when supplied. Otherwise use "
                        "verified media PTS relative to the attached video. Use integer pts_ns or "
                        "vod_ns for timeline and event rows. Never invent timestamps or observations. "
                        "Return one complete JSON object in your reply with coverage, timeline, events, "
                        "and boundary_candidates. Use the bundled Set 19 lexicon and canonicalizer."
                    )
                    await chat_worker.run_job(
                        context, packet_job, args, root_prompt, asyncio.Event(), pool, pages,
                    )
                    directory = chat_worker.output_dir(root, packet_job, root_prompt)
                    state = chat_worker.read(directory / "state.json")
                    conversation = CONVERSATION_URL.fullmatch(state["url"])
                    intended = CONVERSATION_URL.fullmatch(str(request.slot.extra["base_url"]))
                    if (conversation is None or conversation[1] in conversations
                            or (conversation[1] in reserved and (intended is None or conversation[1] != intended[1]))):
                        raise RuntimeError("ChatGPT Web did not provide two independent conversations")
                    conversations.add(conversation[1])
                    saved_reply = (directory / "response.txt").read_text(encoding="utf-8")
                    if (await assistant.count() <= previous_replies
                            or (await assistant.last.inner_text(timeout=3000)).strip() != saved_reply.strip()):
                        raise RuntimeError("ChatGPT Web response could not be tied to a new assistant turn")
                    response = directory / "response.json"
                    if response.is_file():
                        shutil.copyfile(response, request.draft_path)
            finally:
                await context.close()
    except BrowserError as error:
        raise RuntimeError(str(error)) from error


async def label_with_chat_worker(
    *,
    vod_id: str,
    out_dir: Path,
    clip: Path | None = None,
    job: Path | None = None,
    bundle: Path | None = None,
    session_urls: list[str] | None = None,
    lexicon_path: Path = DEFAULT_LEXICON,
    tolerance_ms: int = 100,
    run_chat_pass: ChatCallback | None = None,
) -> dict[str, Any]:
    """Run the Web worker or inject an async callback returning a JSON draft per slot."""
    if tolerance_ms < 0:
        raise ValueError("PTS tolerance must be nonnegative")
    staging = None
    try:
        if clip is None and job is not None:
            clip = job.with_suffix(".mp4")
        if clip is None or clip.suffix.lower() != ".mp4" or not clip.is_file():
            raise ValueError("provide an MP4 via --clip or a --job manifest beside its MP4")
        staging = tempfile.TemporaryDirectory(prefix="dual-pass-worker-")
        root = Path(staging.name)
        staged_clip = root / "vod.mp4"
        shutil.copyfile(clip, staged_clip)
        staged_job = None
        if job is not None:
            staged_job = root / "job.json"
            shutil.copyfile(job, staged_job)

        media_sha256 = chat_worker.digest(staged_clip)
        if staged_job is not None:
            manifest = chat_worker.read(staged_job)
            if not isinstance(manifest, dict) or manifest.get("media_sha256") != media_sha256:
                raise ValueError("job manifest media_sha256 does not match the MP4")
            if manifest.get("source_id", vod_id) != vod_id:
                raise ValueError("job manifest source_id does not match --vod-id")

        urls = [url.strip() for url in session_urls or [] if url.strip()]
        conversation_ids: set[str] = set()
        for url in urls:
            if url.rstrip("/") == chat_worker.HOME_URL.rstrip("/"):
                continue
            match = CONVERSATION_URL.fullmatch(url)
            if match is None or match[1] in conversation_ids:
                raise ValueError("session URLs must be distinct ChatGPT Web conversations or the home page")
            conversation_ids.add(match[1])
        urls.extend([chat_worker.HOME_URL] * max(0, 2 - len(urls)))
        pool = chat_worker.SessionPool(urls, max_turns_per_session=1)

        out_dir.mkdir(parents=True, exist_ok=True)
        if bundle is None:
            bundle = DEFAULT_BUNDLE
            if not bundle.is_file():
                bundle, _ = pack_skill_bundle(out_zip=root / "skill" / DEFAULT_BUNDLE.name)
        with zipfile.ZipFile(bundle) as packed:
            version = json.loads(packed.read("version.json"))
            if (not isinstance(version, dict) or version.get("version") != BUNDLE_VERSION
                    or "SKILL.md" not in packed.namelist()):
                raise ValueError(f"expected a packed tft-vod-vision {BUNDLE_VERSION} skill bundle")
            if any(PurePosixPath(name).parts[:1] == ("input",) for name in packed.namelist()):
                raise ValueError("skill bundle already contains input/ entries")

        requests = [
            ChatPass(name, slot, vod_id, bundle, staged_clip, staged_job, root / f"{name}.json")
            for name, slot in zip(PASS_NAMES, pool.slots)
        ]
        if run_chat_pass is None:
            await _run_web_passes(pool, requests)
        else:
            for request in requests:
                document = await run_chat_pass(request)
                if document is not None:
                    request.draft_path.write_bytes(_json_bytes(document))
        return promote_dual_pass(
            requests[0].draft_path, requests[1].draft_path,
            vod_id=vod_id, out_dir=out_dir, lexicon_path=lexicon_path, tolerance_ms=tolerance_ms,
        )
    except (ImportError, OSError, KeyError, ValueError, RuntimeError, zipfile.BadZipFile) as error:
        return {"vod_id": vod_id, "verdict": "HOLD_FOR_REVIEW", "error": str(error)}
    finally:
        if staging is not None:
            staging.cleanup()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vod-id", required=True)
    parser.add_argument("--pass1", type=Path, help="Path to the first existing draft JSON")
    parser.add_argument("--pass2", type=Path, help="Path to the second existing draft JSON")
    parser.add_argument("--bundle", type=Path, help=f"Packed skill ZIP (default: {DEFAULT_BUNDLE.name})")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for one VOD or clip")
    parser.add_argument("--lexicon", type=Path, default=DEFAULT_LEXICON, help="Set 19 lexicon for the local gate")
    parser.add_argument("--pts-tolerance-ms", type=int, default=100)
    parser.add_argument("--strict", action="store_true", help="Exit nonzero unless labels were promoted")
    parser.add_argument("--run-chat-worker", action="store_true", help="Generate both drafts in ChatGPT Web")
    parser.add_argument("--session-urls", help="Comma-separated ChatGPT Web conversation URLs")
    parser.add_argument("--clip", type=Path, help="VOD or clip as an MP4")
    parser.add_argument("--job", type=Path, help="Optional clip job manifest, with adjacent MP4 by default")
    args = parser.parse_args(argv)
    if args.pts_tolerance_ms < 0:
        parser.error("--pts-tolerance-ms must be nonnegative")

    options = dict(
        vod_id=args.vod_id, out_dir=args.out_dir.resolve(), lexicon_path=args.lexicon,
        tolerance_ms=args.pts_tolerance_ms,
    )
    if args.run_chat_worker:
        if args.pass1 or args.pass2 or not (args.clip or args.job):
            parser.error("--run-chat-worker requires --clip or --job and excludes --pass1/--pass2")
        with redirect_stdout(sys.stderr):
            report = asyncio.run(label_with_chat_worker(
                **options, clip=args.clip, job=args.job, bundle=args.bundle,
                session_urls=args.session_urls.split(",") if args.session_urls else None,
            ))
    else:
        if not (args.pass1 and args.pass2) or any((args.clip, args.job, args.bundle, args.session_urls)):
            parser.error("provide --pass1 and --pass2 or use --run-chat-worker for Web inputs")
        report = promote_dual_pass(args.pass1, args.pass2, **options)
    print(_json_bytes(report).decode("utf-8"), end="")
    return int(args.strict and report["verdict"] != PROMOTE)


if __name__ == "__main__":
    raise SystemExit(main())
