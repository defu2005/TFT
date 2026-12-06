"""Tests for Persistent-Tab + Session-Rotation Watcher in chat_worker.py."""

from __future__ import annotations

import asyncio
import itertools
import pathlib
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

WORKER_DIR = pathlib.Path(__file__).resolve().parent
if str(WORKER_DIR) not in sys.path:
    sys.path.insert(0, str(WORKER_DIR))

import chat_worker  # noqa: E402


class SessionPoolTests(unittest.TestCase):
    def test_persistent_reuse_and_rotation_after_max_turns(self) -> None:
        pool = chat_worker.SessionPool(
            ["https://chatgpt.com/c/s1", "https://chatgpt.com/c/s2"],
            max_turns_per_session=2,
            cooldown_sec=60,
        )
        s1 = pool.pick_session(now=0.0)
        self.assertIsNotNone(s1)
        self.assertEqual(s1.slot_id, "session-1")
        pool.mark_turn("session-1")
        # Persistent reuse on turn 2
        self.assertEqual(pool.pick_session(now=1.0).slot_id, "session-1")
        pool.mark_turn("session-1")
        self.assertEqual(pool.rotate_reason("session-1", now=2.0), "max_turns_reached")
        # Rotates to session-2 once max turns hit
        self.assertEqual(pool.pick_session(now=2.0).slot_id, "session-2")

    def test_rotation_on_limit_and_cooldown_recovery(self) -> None:
        pool = chat_worker.SessionPool(
            ["https://chatgpt.com/c/s1", "https://chatgpt.com/c/s2"],
            max_turns_per_session=4,
            cooldown_sec=100,
        )
        first = pool.pick_session(now=10.0)
        self.assertEqual(first.slot_id, "session-1")
        pool.mark_limited("session-1", reason="tool_read_limit", now=10.0)
        self.assertEqual(pool.rotate_reason("session-1", now=20.0), "tool_read_limit")

        second = pool.pick_session(now=20.0)
        self.assertEqual(second.slot_id, "session-2")

        pool.mark_limited("session-2", reason="rate_limit", now=20.0)
        self.assertIsNone(pool.pick_session(now=50.0))

        # session-1 recovers after 10.0 + 100.0 = 110.0
        recovered = pool.pick_session(now=115.0)
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered.slot_id, "session-1")

    def test_limit_regex_en_and_vi(self) -> None:
        for msg in (
            "You've reached your limit for tool usage",
            "Too many requests, please slow down",
            "Bạn đã đạt đến giới hạn tải tệp lên",
            "Quá nhiều yêu cầu trong một phiên",
        ):
            self.assertRegex(msg, chat_worker.LIMIT)

    def test_bundle_zip_loading_and_deterministic_output_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            bundle = root / "stage2-pack.zip"
            with zipfile.ZipFile(bundle, "w") as zf:
                zf.writestr("meta.json", '{"patch":"19.x"}\n')
            args = chat_worker.parser().parse_args(
                ["run", "--bundle", str(bundle), "--out", str(root / "out")]
            )
            jobs = chat_worker.load_jobs(args)
            self.assertEqual(len(jobs), 1)
            out1 = chat_worker.output_dir(root / "out", jobs[0], "prompt-a")
            out2 = chat_worker.output_dir(root / "out", jobs[0], "prompt-a")
            self.assertEqual(out1, out2)

    def test_concurrent_acquire_release_and_cooldown_delay(self) -> None:
        pool = chat_worker.SessionPool(
            ["https://chatgpt.com/c/s1", "https://chatgpt.com/c/s2"],
            max_turns_per_session=4,
            cooldown_sec=50.0,
        )
        s1 = pool.acquire_session(now=0.0)
        self.assertIsNotNone(s1)
        s2 = pool.acquire_session(now=0.0)
        self.assertIsNotNone(s2)
        self.assertNotEqual(s1.slot_id, s2.slot_id)
        self.assertIsNone(pool.acquire_session(now=0.0))
        self.assertIsNone(pool.next_available_delay(now=0.0))

        pool.release_session(s1.slot_id)
        pool.release_session(s2.slot_id)
        pool.mark_limited(s1.slot_id, "too many requests", now=10.0)
        pool.mark_limited(s2.slot_id, "too many requests", now=15.0)
        delay = pool.next_available_delay(now=20.0)
        self.assertAlmostEqual(delay, 40.0)

    def test_response_json_prefers_last_prose_or_fenced_dict(self) -> None:
        prose_reply = (
            'Step 1 intermediate snippet {"step": 1}\n'
            'Final verified output: {"timeline": [], "events": [], "coverage": {"frames": 10}}'
        )
        self.assertEqual(
            chat_worker.response_json(prose_reply),
            {"timeline": [], "events": [], "coverage": {"frames": 10}},
        )
        fenced_reply = (
            "```json\n{\"intermediate\": true}\n```\n"
            "Done:\n```json\n{\"final\": true}\n```\n"
        )
        self.assertEqual(chat_worker.response_json(fenced_reply), {"final": True})

    def test_run_batch_retries_across_cooldown_and_releases_slot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            prompt_file = root / "prompt.txt"
            prompt_file.write_text("inspect\n", encoding="utf-8")
            args = types.SimpleNamespace(
                out=root / "out",
                parallel=2,
                session_urls="https://chatgpt.com/c/s1",
                max_turns_per_session=4,
                cooldown_sec=0.05,
                persistent_tabs=False,
                text_only=True,
                bundle=None,
                vod_input_v1=False,
                upload_timeout=5,
                timeout=10,
            )
            jobs = [(prompt_file, None, None, "a" * 64)]
            calls = []

            async def flaky_run_job(context, job, run_args, prompt, halt, pool, pages_by_slot):
                slot = await chat_worker._acquire_slot(pool, halt)
                self.assertIsNotNone(slot)
                try:
                    calls.append(slot.slot_id)
                    if len(calls) == 1:
                        pool.mark_limited(slot.slot_id, "Too many requests")
                        raise RuntimeError("Too many requests")
                finally:
                    pool.release_session(slot.slot_id)

            with patch.object(chat_worker, "run_job", side_effect=flaky_run_job):
                rc = asyncio.run(chat_worker.run_batch(None, args, jobs, "prompt"))
            self.assertEqual(rc, 0)
            self.assertEqual(len(calls), 2)

    def test_run_job_releases_slot_on_new_page_error_and_cleans_limit_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            prompt_file = root / "prompt.txt"
            prompt_file.write_text("inspect\n", encoding="utf-8")
            args = types.SimpleNamespace(
                out=root / "out",
                persistent_tabs=True,
                text_only=True,
                bundle=None,
                vod_input_v1=False,
                upload_timeout=5,
                timeout=10,
            )
            job = (prompt_file, None, None, "b" * 64)
            pool = chat_worker.SessionPool(["https://chatgpt.com/c/s1"], cooldown_sec=60.0)
            halt = asyncio.Event()
            pages: dict[str, object] = {}

            class BrokenContext:
                async def new_page(self):
                    raise RuntimeError("page create failed")

            with self.assertRaisesRegex(RuntimeError, "page create failed"):
                asyncio.run(chat_worker.run_job(BrokenContext(), job, args, "p", halt, pool, pages))
            self.assertFalse(pool.slots[0].busy)
            self.assertTrue(pool.slots[0].extra.get("dirty"))

            job_dir = chat_worker.output_dir(args.out, job, "p")
            job_dir.mkdir(parents=True, exist_ok=True)
            state_path = job_dir / "state.json"
            state_path.write_text('{"status": "sent", "url": "https://chatgpt.com/c/s1"}', encoding="utf-8")

            class FakePage:
                url = "https://chatgpt.com/c/s1"
                def is_closed(self) -> bool: return False
                async def goto(self, *a, **kw) -> None: pass

            class HealthyContext:
                async def new_page(self):
                    return FakePage()

            with patch.object(chat_worker, "wait_for_reply", side_effect=chat_worker.QuotaLimitError("custom quota")):
                with self.assertRaises(chat_worker.QuotaLimitError):
                    asyncio.run(chat_worker.run_job(HealthyContext(), job, args, "p", halt, pool, {}))
            self.assertFalse(state_path.exists())
            self.assertFalse(pool.slots[0].busy)
            self.assertGreater(pool.slots[0].cooldown_until, 0.0)

    def test_wait_for_reply_skips_prior_turns_and_add_files_checks_multiple(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            p1, p2 = root / "a.zip", root / "b.mp4"
            p1.write_bytes(b"a")
            p2.write_bytes(b"b")
            chosen: list[list[pathlib.Path]] = []

            class FakeInput:
                def __init__(self, multiple: str | None) -> None:
                    self._mult = multiple
                async def count(self) -> int: return 1
                async def get_attribute(self, name: str): return self._mult
                async def set_input_files(self, paths, timeout=0) -> None: raise AssertionError("single-only")

            class FakeMenuItem:
                async def click(self, timeout=0) -> None: pass

            class FakeAttach:
                async def click(self, timeout=0) -> None: pass

            class FakeChooserCtx:
                def __init__(self, chooser) -> None:
                    self._chooser = chooser
                async def __aenter__(self):
                    fut = asyncio.get_running_loop().create_future()
                    fut.set_result(self._chooser)
                    return types.SimpleNamespace(value=fut)
                async def __aexit__(self, *a): return False

            class FakeLabel:
                @property
                def first(self): return self
                def or_(self, other): return self
                async def wait_for(self, **kw) -> None: pass

            class FakePageForUpload:
                def locator(self, sel: str):
                    if sel == 'input[type="file"]':
                        return FakeInput(multiple=None)
                    if "composer-plus-btn" in sel:
                        return FakeAttach()
                    return FakeLabel()
                def get_by_role(self, role, name=None): return FakeMenuItem()
                def get_by_text(self, *a, **kw): return FakeLabel()
                def expect_file_chooser(self, timeout=0):
                    chooser = types.SimpleNamespace(set_files=lambda paths, timeout=0: asyncio.sleep(0, result=chosen.append(paths)))
                    return FakeChooserCtx(chooser)

            asyncio.run(chat_worker.add_files(FakePageForUpload(), [p1, p2], 1000))
            self.assertEqual(chosen, [[p1, p2]])

            class FakeLoc:
                @property
                def first(self): return self
                def locator(self, sel: str): return self
                async def count(self) -> int: return 1
                async def all_text_contents(self): return []

            class FakeAssistantLoc(FakeLoc):
                async def is_visible(self) -> bool: return True
                async def inner_text(self, timeout=0) -> str: return '{"fresh": true}'

            class FakeTurns:
                def __init__(self) -> None:
                    self.calls = 0
                async def count(self) -> int:
                    self.calls += 1
                    return 1 if self.calls == 1 else 2
                @property
                def last(self):
                    return FakeAssistantLoc()

            turns = FakeTurns()
            fake_stop = types.SimpleNamespace(first=types.SimpleNamespace(is_visible=lambda: asyncio.sleep(0, result=False)))

            class FakeReplyPage:
                url = "https://chatgpt.com/c/s1"
                def locator(self, sel: str):
                    if sel == chat_worker.ASSISTANT:
                        return turns
                    return fake_stop

            with (
                patch.object(chat_worker, "quota_message", return_value=None),
                patch.object(
                    chat_worker.time,
                    "monotonic",
                    side_effect=itertools.count(0.0, 1.5),
                ),
            ):
                reply, parsed = asyncio.run(chat_worker.wait_for_reply(FakeReplyPage(), root, {"url": FakeReplyPage.url}, 60, prior_turns=1))
            self.assertEqual(parsed, {"fresh": True})
            self.assertGreaterEqual(turns.calls, 2)


if __name__ == "__main__":
    unittest.main()
