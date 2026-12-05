"""Tests for Persistent-Tab + Session-Rotation Watcher in chat_worker.py."""

from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
