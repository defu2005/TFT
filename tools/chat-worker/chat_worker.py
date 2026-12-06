#!/usr/bin/env python3
"""Persistent-Tab + Session-Rotation ChatGPT Web Watcher for TFT VOD labeling and coding."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, field
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

HOME_URL = "https://chatgpt.com/"
PROFILE = Path.home() / ".tft-chat-worker" / "chrome"
COMPOSER = "#prompt-textarea"
SEND = '[data-testid="send-button"], #composer-submit-button[aria-label="Send prompt"]'
STOP = '[data-testid="stop-button"], button[aria-label="Stop generating"]'
ASSISTANT = '[data-message-author-role="assistant"]'
COPY = '[data-testid="copy-turn-action-button"], button[aria-label="Copy"]'
LIMIT = re.compile(
    r"you.ve reached.*limit|too many requests|upload limit reached|"
    r"you.ve hit.*limit|try again after|tool.*limit|file.*limit|"
    r"đã đạt.*giới hạn|quá nhiều yêu cầu|hết lượt đọc",
    re.I,
)
DEFAULT_PROMPT = """Phân tích trực tiếp clip/gói dữ liệu TFT đính kèm. Đọc vàng, cấp, stage và
5 ô shop theo thời gian. Ghi từng roll, mua, bán và mua XP có thể xác minh,
kèm trạng thái trước/sau và căn cứ. Xem diễn biến nhanh ở FPS nguồn nếu có thể.
Trả một đối tượng JSON gồm timeline, events, boundary_candidates (các mảng)
và coverage (một đối tượng). Mỗi dòng trong ba mảng có frame (0-based của MP4)
và status (observed, inferred, obscured, ambiguous hoặc untested).
Ghi null nếu không xác định được frame hoặc giá trị và giải thích. Không lấy
FPS danh nghĩa để đoán frame. Nếu không đọc được video, ghi rõ trong coverage
và để các mảng trống. Báo phạm vi thực sự đã xem, không tự nhận đã xem mọi frame."""


class QuotaLimitError(RuntimeError):
    """Raised when a ChatGPT Web tab reports a session/tool/upload rate limit."""


@dataclass
class SessionSlot:
    slot_id: str
    url: str = HOME_URL
    turns_used: int = 0
    cooldown_until: float = 0.0
    last_reason: str | None = None
    busy: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


class SessionPool:
    """Manage persistent ChatGPT Web tabs and rotate smoothly on tool-read or rate limits."""

    def __init__(
        self,
        session_urls: list[str] | None = None,
        *,
        slot_count: int = 3,
        max_turns_per_session: int = 4,
        cooldown_sec: float = 1800.0,
    ) -> None:
        if max_turns_per_session < 1:
            raise ValueError("max_turns_per_session must be >= 1")
        if cooldown_sec < 0:
            raise ValueError("cooldown_sec must be >= 0")
        urls = [u.strip() for u in (session_urls or []) if u and u.strip()]
        if not urls:
            urls = [HOME_URL for _ in range(max(1, slot_count))]
        self.slots: list[SessionSlot] = [
            SessionSlot(slot_id=f"session-{i + 1}", url=url, extra={"base_url": url}) for i, url in enumerate(urls)
        ]
        self.max_turns_per_session = max_turns_per_session
        self.cooldown_sec = cooldown_sec
        self._active_idx = 0

    def has_available_session(self, now: float | None = None) -> bool:
        cur = time.monotonic() if now is None else now
        return any(s.cooldown_until <= cur and not s.busy for s in self.slots)

    def next_available_delay(self, now: float | None = None) -> float | None:
        cur = time.monotonic() if now is None else now
        idle = [s for s in self.slots if not s.busy]
        if not idle:
            return None
        ready = [s for s in idle if s.cooldown_until <= cur]
        if ready:
            return 0.0
        return max(0.0, min(s.cooldown_until for s in idle) - cur)

    def _get(self, slot_id: str) -> SessionSlot:
        for slot in self.slots:
            if slot.slot_id == slot_id:
                return slot
        raise KeyError(f"Unknown session slot: {slot_id}")

    def rotate_reason(self, slot_id: str, now: float | None = None) -> str | None:
        cur = time.monotonic() if now is None else now
        slot = self._get(slot_id)
        if slot.cooldown_until > cur:
            return slot.last_reason or "cooldown"
        if slot.turns_used >= self.max_turns_per_session:
            return "max_turns_reached"
        return None

    def pick_session(self, now: float | None = None) -> SessionSlot | None:
        """Reuse the active persistent session until it hits turn cap or cooldown, else rotate."""
        cur = time.monotonic() if now is None else now
        for offset in range(len(self.slots)):
            idx = (self._active_idx + offset) % len(self.slots)
            slot = self.slots[idx]
            if slot.cooldown_until <= cur and not slot.busy and slot.turns_used < self.max_turns_per_session:
                self._active_idx = idx
                return slot
        # If all active sessions hit soft max_turns_per_session (not cooldown), reset turn counters on non-cooled slots
        available = [i for i, s in enumerate(self.slots) if s.cooldown_until <= cur and not s.busy]
        if available:
            for i in available:
                self.slots[i].turns_used = 0
                self.slots[i].url = str(self.slots[i].extra.get("base_url") or HOME_URL)
                self.slots[i].last_reason = "rotated_fresh_context"
            self._active_idx = available[0]
            return self.slots[self._active_idx]
        return None

    def acquire_session(self, now: float | None = None) -> SessionSlot | None:
        slot = self.pick_session(now=now)
        if slot is not None:
            slot.busy = True
        return slot

    def release_session(self, slot_id: str) -> None:
        self._get(slot_id).busy = False

    def mark_turn(self, slot_id: str) -> SessionSlot:
        slot = self._get(slot_id)
        slot.turns_used += 1
        return slot

    def mark_limited(self, slot_id: str, reason: str = "rate_or_tool_limit", now: float | None = None) -> SessionSlot:
        cur = time.monotonic() if now is None else now
        slot = self._get(slot_id)
        slot.cooldown_until = cur + self.cooldown_sec
        slot.last_reason = reason
        # Advance pointer to sibling session immediately
        idx = self.slots.index(slot)
        self._active_idx = (idx + 1) % len(self.slots)
        return slot


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def save_json(path: Path, value: Any) -> None:
    save(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def load_jobs(args: argparse.Namespace) -> list[tuple[Path, Path | None, dict[str, Any] | None, str]]:
    if getattr(args, "text_only", False):
        path = args.prompt.resolve()
        return [(path, None, None, digest(path))]
    if getattr(args, "bundle", None):
        bundle = args.bundle
        if not bundle.is_file() or bundle.suffix.lower() != ".zip":
            raise ValueError("Chọn --bundle với một file .zip tự đóng gói.")
        return [(bundle.resolve(), None, None, digest(bundle))]
    if args.cuts:
        paths = sorted(args.cuts.glob("*.json"))
        if not paths:
            raise ValueError(f"Không tìm thấy manifest trong {args.cuts}")
    else:
        if not args.clip or not args.clip.is_file() or args.clip.suffix.lower() != ".mp4":
            raise ValueError("Chọn --clip với một file MP4, --bundle với file .zip, hoặc --cuts với thư mục của clip.py.")
        return [(args.clip.resolve(), None, None, digest(args.clip))]

    jobs = []
    seen = set()
    for path in paths:
        manifest = read(path)
        key = manifest["job_id"]
        if key != path.stem or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}", key) or key in seen:
            raise ValueError(f"Job ID không hợp lệ hoặc trùng trong {path}")
        seen.add(key)
        clip = path.with_suffix(".mp4")
        sha = digest(clip)
        if manifest["media_sha256"] != sha:
            raise ValueError(f"SHA-256 của clip không khớp manifest: {clip}")
        lo, start, end, hi = (manifest[k] for k in (
            "clip_start_ns", "core_start_ns", "core_end_ns", "clip_end_ns"
        ))
        ticks = manifest["source_pts_ticks"]
        if not 0 <= lo <= start < end <= hi or not ticks or len(ticks) != manifest["frames"]:
            raise ValueError(f"Biên clip hoặc bảng PTS không hợp lệ: {path}")
        if any(left >= right for left, right in zip(ticks, ticks[1:])):
            raise ValueError(f"PTS không tăng: {path}")
        jobs.append((clip.resolve(), path.resolve(), manifest, sha))
    jobs.sort(key=lambda job: job[2]["core_start_ns"])
    sources = {(job[2]["source_id"], job[2]["source_media_sha256"]) for job in jobs}
    if len(sources) != 1:
        raise ValueError("Một batch chỉ nhận các đoạn từ cùng một bản ghi nguồn.")
    for left, right in zip(jobs, jobs[1:]):
        if left[2]["core_end_ns"] != right[2]["core_start_ns"]:
            raise ValueError(f"Core có lỗ hổng hoặc bị trùng giữa {left[0].stem} và {right[0].stem}.")
    return jobs


def response_json(text: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        for block in reversed(re.findall(r"```(?:json)?[ \t]*\n(.*?)```", text, re.S | re.I)):
            try:
                parsed = json.loads(block)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
        decoder = json.JSONDecoder()
        pos, last = 0, None
        while (idx := text.find("{", pos)) != -1:
            try:
                obj, pos = decoder.raw_decode(text, idx)
                if isinstance(obj, dict):
                    last = obj
            except json.JSONDecodeError:
                pos = idx + 1
        return last


def output_dir(out: Path, job: tuple[Path, Path | None, dict[str, Any] | None, str], prompt: str) -> Path:
    clip, _, manifest, sha = job
    key = manifest["job_id"] if manifest else re.sub(r"[^\w-]+", "-", clip.stem)[:60]
    digest_input = json.dumps([sha, manifest, prompt], sort_keys=True, ensure_ascii=False)
    fingerprint = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()
    return out / f"{key}-{fingerprint}"


def job_prompt(prompt: str, manifest: dict[str, Any] | None, vod_input_v1: bool = False) -> str:
    if not manifest:
        return prompt
    text = (
        f"{prompt}\n\nJob {manifest['job_id']}. Đọc cả MP4 và manifest đi kèm. "
        f"Chỉ ghi timeline và events trong core VOD ns "
        f"[{manifest['core_start_ns']}, {manifest['core_end_ns']}). "
        "Phần ngoài core chỉ dùng làm ngữ cảnh. Nếu thứ tự hoặc onset cắt ngang "
        "ranh giới và chưa phân được core, đừng đoán. "
        "Dùng chỉ số frame cục bộ của MP4, giữ trạng thái camera và chủ sân. "
    )
    if vod_input_v1:
        return text + "Chỉ ghi snapshots và events theo hợp đồng tft.vod.input.v1."
    return text + (
        "Đưa ứng viên sự kiện chưa phân được core vào boundary_candidates. "
        "Mô tả các điểm chưa chắc ở đầu và cuối core trong coverage. "
        "Trả đúng một đối tượng JSON có ba mảng timeline, events, boundary_candidates và coverage."
    )


async def quota_message(page: Any) -> str | None:
    for alert in await page.get_by_role("alert").all():
        if await alert.is_visible():
            message = await alert.inner_text()
            if LIMIT.search(message):
                return message.strip()
    for notice in await page.get_by_text(LIMIT).all():
        in_message = notice.locator("xpath=ancestor-or-self::*[@data-message-author-role]")
        if await notice.is_visible() and not await in_message.count():
            return (await notice.inner_text()).strip()
    return None


async def add_files(page: Any, paths: list[Path], timeout_ms: int) -> None:
    inputs = page.locator('input[type="file"]')
    if await inputs.count() == 1 and (len(paths) == 1 or await inputs.get_attribute("multiple") is not None):
        await inputs.set_input_files(paths, timeout=timeout_ms)
    else:
        attach = page.locator('[data-testid="composer-plus-btn"], #composer-plus-btn')
        await attach.click(timeout=timeout_ms)
        async with page.expect_file_chooser(timeout=timeout_ms) as event:
            await page.get_by_role("menuitem", name=re.compile(
                r"add photos|upload files|thêm ảnh|tải tệp", re.I
            )).click(timeout=timeout_ms)
        await (await event.value).set_files(paths, timeout=timeout_ms)
    for path in paths:
        label = page.get_by_text(path.name, exact=True).or_(
            page.locator(f"[title={json.dumps(path.name, ensure_ascii=False)}]")
        )
        await label.first.wait_for(state="visible", timeout=timeout_ms)


async def wait_for_reply(
    page: Any, directory: Path, state: dict[str, Any], timeout: int, *, prior_turns: int = 0,
) -> tuple[str, dict[str, Any] | None]:
    end = time.monotonic() + timeout
    previous_text = ""
    stable_since = time.monotonic()
    while time.monotonic() < end:
        if page.url != state.get("url"):
            state["url"] = page.url
            save_json(directory / "state.json", state)
        if message := await quota_message(page):
            raise QuotaLimitError(message)
        turns = page.locator(ASSISTANT)
        if await turns.count() <= prior_turns:
            await asyncio.sleep(0.75)
            continue
        assistant = turns.last
        if await assistant.is_visible():
            reply = (await assistant.inner_text(timeout=3000)).strip()
            if reply != previous_text:
                save(directory / "response.partial.txt", reply)
                previous_text = reply
                stable_since = time.monotonic()
            turn = assistant.locator(
                "xpath=ancestor::*[starts-with(@data-testid, 'conversation-turn-') or self::article][1]"
            )
            copy = turn.locator(COPY).first
            if reply and await copy.count() and not await page.locator(STOP).first.is_visible():
                if time.monotonic() - stable_since >= 2:
                    parsed = response_json(reply)
                    if not isinstance(parsed, dict):
                        for block in reversed(await assistant.locator("pre code").all_text_contents()):
                            parsed = response_json(block)
                            if isinstance(parsed, dict):
                                break
                    return reply, parsed
            else:
                stable_since = time.monotonic()
        await asyncio.sleep(0.75)
    raise RuntimeError("Hết thời gian chờ. Xem URL và bản phản hồi đang nhận trong thư mục job.")


async def _acquire_slot(pool: SessionPool, halt: asyncio.Event) -> SessionSlot | None:
    while not halt.is_set():
        slot = pool.acquire_session()
        if slot is not None:
            return slot
        delay = pool.next_available_delay()
        await asyncio.sleep(0.25 if delay is None else min(max(delay, 0.05), 5.0))
    return None


async def run_job(
    context: Any,
    job: tuple[Path, Path | None, dict[str, Any] | None, str],
    args: argparse.Namespace,
    prompt: str,
    halt: asyncio.Event,
    pool: SessionPool,
    pages_by_slot: dict[str, Any],
) -> None:
    clip, manifest_path, manifest, sha = job
    directory = output_dir(args.out, job, prompt)
    directory.mkdir(parents=True, exist_ok=True)
    state_path = directory / "state.json"
    state = read(state_path) if state_path.exists() else None
    if state and state["status"] == "complete" and (directory / "response.txt").is_file():
        print(f"Đã có kết quả, bỏ qua {clip.name}", flush=True)
        return

    slot = await _acquire_slot(pool, halt)
    if slot is None:
        return

    persistent = bool(getattr(args, "persistent_tabs", False))
    page: Any = None
    prior_turns = 0
    try:
        page = pages_by_slot.get(slot.slot_id) if persistent else None
        created_new = page is None or page.is_closed()
        if created_new:
            page = await context.new_page()
            if persistent:
                pages_by_slot[slot.slot_id] = page

        if state:
            url = state.get("url", "")
            if not re.fullmatch(r"https://chatgpt\.com/(?:[^/?#]+/)*c/[^/?#]+/?", url):
                raise RuntimeError("Lần gửi trước chưa rõ kết quả và chưa lưu được URL chat. Kiểm tra lịch sử ChatGPT trước khi chạy lại vào thư mục khác.")
            if page.url.rstrip("/") != url.rstrip("/"):
                await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        else:
            dirty = bool(slot.extra.pop("dirty", False))
            reset_context = (slot.last_reason == "rotated_fresh_context") or dirty
            target_url = str(slot.extra.get("base_url") or HOME_URL) if reset_context else slot.url
            if reset_context:
                slot.last_reason = None
            if created_new or not persistent or reset_context or not page.url.startswith(HOME_URL):
                await page.goto(target_url, wait_until="domcontentloaded", timeout=60_000)
            if message := await quota_message(page):
                pool.mark_limited(slot.slot_id, reason=message)
                raise QuotaLimitError(message)
            composer = page.locator(COMPOSER)
            await composer.wait_for(state="visible", timeout=30_000)
            if await page.locator('[data-testid="login-button"]').first.is_visible():
                raise RuntimeError("Chưa đăng nhập. Chạy lệnh login trước.")
            full_prompt = job_prompt(prompt, manifest, getattr(args, "vod_input_v1", False))
            await composer.fill(full_prompt, timeout=30_000)
            text_only = getattr(args, "text_only", False)
            if not text_only:
                paths = [clip, manifest_path] if manifest_path else [clip]
                await add_files(page, paths, args.upload_timeout * 1000)
            send = page.locator(SEND).first
            await send.wait_for(state="visible", timeout=30_000)
            upload_deadline = time.monotonic() + args.upload_timeout
            while True:
                if halt.is_set():
                    return
                if message := await quota_message(page):
                    pool.mark_limited(slot.slot_id, reason=message)
                    raise QuotaLimitError(message)
                if await send.is_enabled():
                    break
                if time.monotonic() >= upload_deadline:
                    raise RuntimeError("Hết thời gian chờ nút gửi sau khi đính kèm tệp.")
                await asyncio.sleep(1.0)
            if halt.is_set():
                return
            state = {
                "status": "sending",
                "job_id": manifest["job_id"] if manifest else None,
                "url": page.url,
                "session_slot": slot.slot_id,
            }
            if text_only:
                state.update(prompt_file=clip.name, prompt_file_sha256=sha)
            elif getattr(args, "bundle", None):
                state.update(bundle=clip.name, bundle_sha256=sha)
            else:
                state.update(clip=clip.name, media_sha256=sha)
            save(directory / "prompt.txt", full_prompt)
            save_json(state_path, state)
            prior_turns = await page.locator(ASSISTANT).count()
            await send.click(timeout=10_000)
            pool.mark_turn(slot.slot_id)
            state.update(status="sent", url=page.url)
            save_json(state_path, state)
            print(f"Đã gửi {clip.name} qua {slot.slot_id}", flush=True)

        reply, parsed = await wait_for_reply(page, directory, state, args.timeout, prior_turns=prior_turns)
        slot.url = page.url or slot.url
        save(directory / "response.txt", reply)
        if isinstance(parsed, dict):
            save_json(directory / "response.json", parsed)
        (directory / "response.partial.txt").unlink(missing_ok=True)
        state.update(status="complete", url=page.url, parsed_json=isinstance(parsed, dict))
        save_json(state_path, state)
        print(f"Đã lưu {directory}", flush=True)
    except Exception as error:
        slot.extra["dirty"] = True
        if isinstance(error, QuotaLimitError) or LIMIT.search(str(error)):
            pool.mark_limited(slot.slot_id, reason=str(error))
            state_path.unlink(missing_ok=True)
        raise
    finally:
        pool.release_session(slot.slot_id)
        if not persistent and page is not None:
            await page.close()


async def run_batch(
    context: Any,
    args: argparse.Namespace,
    jobs: list[tuple[Path, Path | None, dict[str, Any] | None, str]],
    prompt: str,
) -> int:
    queue: asyncio.Queue[tuple[Path, Path | None, dict[str, Any] | None, str]] = asyncio.Queue()
    for job in jobs:
        queue.put_nowait(job)
    halt = asyncio.Event()
    failures: list[str] = []
    urls = [u.strip() for u in (getattr(args, "session_urls", "") or "").split(",") if u.strip()]
    pool = SessionPool(
        urls,
        slot_count=max(1, args.parallel),
        max_turns_per_session=getattr(args, "max_turns_per_session", 4),
        cooldown_sec=getattr(args, "cooldown_sec", 1800),
    )
    pages_by_slot: dict[str, Any] = {}
    retry_counts: dict[str, int] = {}

    async def worker() -> None:
        while not halt.is_set():
            try:
                job = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            try:
                await run_job(context, job, args, prompt, halt, pool, pages_by_slot)
            except Exception as error:
                job_key = job[3]
                attempts = retry_counts.get(job_key, 0)
                if (
                    (isinstance(error, QuotaLimitError) or LIMIT.search(str(error)))
                    and attempts < len(pool.slots) * 2
                    and (pool.has_available_session() or pool.next_available_delay() is not None)
                ):
                    retry_counts[job_key] = attempts + 1
                    print(f"{job[0].name}: chuyển sang phiên ChatGPT khác do giới hạn ({error})", file=sys.stderr, flush=True)
                    queue.put_nowait(job)
                    continue
                failures.append(job[0].name)
                halt.set()
                print(f"{job[0].name}: {error}", file=sys.stderr, flush=True)

    await asyncio.gather(*(worker() for _ in range(min(args.parallel, len(jobs)))))
    for page in pages_by_slot.values():
        if page and not page.is_closed():
            await page.close()
    if failures:
        print("Đã dừng giao job mới. Các job đã gửi có thể tiếp tục trả lời.", file=sys.stderr)
    return int(bool(failures))


def stitch(
    args: argparse.Namespace,
    jobs: list[tuple[Path, Path | None, dict[str, Any] | None, str]],
    prompt: str,
) -> int:
    summary: dict[str, Any] = {"timeline": [], "events": [], "jobs": [], "seams": [], "unplaced": []}
    for clip, _, manifest, sha in jobs:
        assert manifest is not None
        key = manifest["job_id"]
        start, end = manifest["core_start_ns"], manifest["core_end_ns"]
        if summary["jobs"]:
            summary["seams"].append({
                "vod_ns": start, "left": summary["jobs"][-1]["job_id"],
                "right": key, "status": "needs_review",
            })
        row: dict[str, Any] = {"job_id": key, "core_start_ns": start, "core_end_ns": end, "status": "missing"}
        summary["jobs"].append(row)
        directory = output_dir(args.out, (clip, None, manifest, sha), prompt)
        state_path = directory / "state.json"
        result_path = directory / "response.json"
        if not state_path.exists() or read(state_path)["status"] != "complete":
            continue
        if not result_path.exists():
            row["status"] = "unparsed"
            continue
        response = read(result_path)
        kinds = ("timeline", "events", "boundary_candidates")
        if not all(isinstance(response.get(kind), list) for kind in kinds) or not isinstance(response.get("coverage"), dict):
            row["status"] = "invalid_output"
            continue
        row.update(status="draft", coverage=response["coverage"])
        ticks = manifest["source_pts_ticks"]
        time_base = Fraction(*manifest["source_time_base"])
        for kind in kinds:
            for item in response[kind]:
                frame = item.get("frame") if isinstance(item, dict) else None
                if type(frame) is int and 0 <= frame < len(ticks):
                    timestamp = manifest["source_origin_ns"] + round(ticks[frame] * time_base * 10**9)
                    item = dict(item, vod_ns=timestamp, job_id=key)
                    if kind != "boundary_candidates" and start <= timestamp < end:
                        summary[kind].append(item)
                        continue
                    reason = "boundary_candidate" if kind == "boundary_candidates" else "out_of_core"
                else:
                    reason = "unresolved_frame"
                summary["unplaced"].append({"job_id": key, "kind": kind, "reason": reason, "row": item})
    for kind in ("timeline", "events"):
        summary[kind].sort(key=lambda row: row["vod_ns"])
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "stitched-draft.json"
    save_json(path, summary)
    print(f"Đã lưu bản ghép chờ đối soát tại {path}")
    return int(any(row["status"] != "draft" for row in summary["jobs"]))


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--profile", type=Path, default=PROFILE)
    cli.add_argument("--browser", type=Path, help="Đường dẫn Chrome/Chromium nếu không dùng Chrome cài sẵn")
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("login", help="Mở Chrome để tự đăng nhập")
    run = commands.add_parser("run", help="Gửi clip, gói zip hoặc prompt vào ChatGPT Web")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--clip", type=Path)
    source.add_argument("--cuts", type=Path)
    source.add_argument("--bundle", type=Path, help="Gói .zip tự chứa dữ liệu + spec để giới hạn tool-read")
    source.add_argument("--text-only", action="store_true", help="Chỉ gửi nội dung --prompt, không đính kèm file")
    run.add_argument("--parallel", type=int, default=3)
    run.add_argument("--persistent-tabs", action="store_true", help="Giữ tab ChatGPT mở bền giữa các lượt thay vì reload/đóng liên tục")
    run.add_argument("--session-urls", default="", help="Danh sách URL các phiên ChatGPT thường ngăn cách bằng dấu phẩy để tự xoay khi chạm giới hạn")
    run.add_argument("--max-turns-per-session", type=int, default=4, help="Số lượt tối đa trên 1 phiên trước khi xoay sang phiên kế tiếp")
    run.add_argument("--cooldown-sec", type=int, default=1800, help="Thời gian chờ (giây) khi một phiên chạm giới hạn tool-read/rate limit")
    run.add_argument("--vod-input-v1", action="store_true", help="Yêu cầu đầu ra tft.vod.input.v1")
    run.add_argument("--output-schema", type=Path, help="JSON Schema chính thức để đưa vào prompt VOD")
    run.add_argument("--timeout", type=int, default=1800, help="Giây chờ mỗi câu trả lời")
    run.add_argument("--upload-timeout", type=int, default=300, help="Giây chờ file tải lên")
    merge = commands.add_parser("stitch", help="Ghép kết quả nháp theo PTS gốc")
    merge.add_argument("--cuts", type=Path, required=True)
    for action in (run, merge):
        action.add_argument("--prompt", type=Path)
        action.add_argument("--out", type=Path, required=True)
    return cli


async def browse(
    args: argparse.Namespace,
    jobs: list[tuple[Path, Path | None, dict[str, Any] | None, str]],
    prompt: str,
) -> int:
    from playwright.async_api import Error as BrowserError, async_playwright

    args.profile.mkdir(parents=True, exist_ok=True)
    try:
        async with async_playwright() as playwright:
            executable = {"executable_path": str(args.browser.resolve())} if args.browser else {"channel": "chrome"}
            context = await playwright.chromium.launch_persistent_context(
                str(args.profile.resolve()), headless=False, **executable
            )
            try:
                if args.action == "login":
                    page = context.pages[0] if context.pages else await context.new_page()
                    await page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60_000)
                    await asyncio.to_thread(input, "Đăng nhập trong Chrome. Xong thì bấm Enter tại đây: ")
                    return 0
                return await run_batch(context, args, jobs, prompt)
            finally:
                await context.close()
    except BrowserError as error:
        raise RuntimeError(str(error)) from error


def main() -> int:
    cli = parser()
    args = cli.parse_args()
    try:
        if args.action == "login":
            return asyncio.run(browse(args, [], ""))
        if args.action == "run" and min(args.parallel, args.timeout, args.upload_timeout) < 1:
            cli.error("--parallel, --timeout và --upload-timeout phải lớn hơn 0")
        if getattr(args, "text_only", False) and not args.prompt:
            cli.error("--text-only cần đường dẫn --prompt")
        output_schema = getattr(args, "output_schema", None)
        if output_schema and not args.vod_input_v1:
            cli.error("--output-schema cần --vod-input-v1")
        custom_prompt = args.prompt.read_text(encoding="utf-8").strip() if args.prompt else None
        if getattr(args, "vod_input_v1", False):
            prompt = Path(__file__).with_name("vod-input-v1.prompt.txt").read_text(encoding="utf-8").strip()
            if output_schema:
                schema = read(output_schema)
                prompt += "\n\nJSON Schema chính thức. Dùng file này để chốt kiểu và enum:\n" + json.dumps(schema, ensure_ascii=False)
            if custom_prompt:
                prompt += "\n\nYêu cầu bổ sung, giữ nguyên hợp đồng đầu ra:\n" + custom_prompt
        else:
            prompt = custom_prompt if custom_prompt is not None else DEFAULT_PROMPT
        if not prompt:
            cli.error("File prompt trống")
        jobs = load_jobs(args)
        if args.action == "stitch":
            return stitch(args, jobs, prompt)
        return asyncio.run(browse(args, jobs, prompt))
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
