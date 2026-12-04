import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from run import BuyCase, Clock, StopCase, Stream, renderer_evidence, synthetic_event_stream
from window_adapter import InputUncertain, WindowLost

HERE = Path(__file__).resolve().parent
CONFIG = json.loads(HERE.joinpath("synthetic-buy.json").read_text())


class ReadyClip:
    def has_preroll(self):
        return True


class FakeWindow:
    def __init__(self, failure=None):
        self.failure = failure
        self.count = 0

    def check(self):
        if self.failure == "focus":
            raise WindowLost("focus_lost")

    def buy(self, pending, deadline):
        pending()
        deadline()
        self.count += 1
        if self.failure == "partial":
            raise InputUncertain("partial")


class Batch:
    def __init__(self, *events):
        self.events = events

    def poll(self):
        events, self.events = self.events, ()
        return events


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.log = []

    def case(self, execute=True):
        clock = Clock()
        clock.wall_ms -= 30
        clock.origin_ns -= 30_000_000
        source = self.directory / "events.jsonl"
        source.unlink(missing_ok=True)
        synthetic_event_stream(source, CONFIG)
        events = [json.loads(line) for line in source.read_text().splitlines()]
        return BuyCase(CONFIG, clock, execute, self.record, self.directory), events

    def record(self, kind, **fields):
        self.log.append((kind, fields))

    def test_one_buy_and_correlated_feedback(self):
        case, events = self.case()
        window = FakeWindow()
        case.read(events)
        case.dispatch(window, Batch(), ReadyClip())
        with self.assertRaisesRegex(StopCase, "input_already_attempted"):
            case.dispatch(window, Batch(), ReadyClip())
        self.assertEqual(window.count, 1)
        time.sleep(0.005)
        now = time.time_ns() // 1_000_000
        hud = copy.deepcopy(events[0])
        observation = hud["observation"]
        observation["at"].update(frame=8, pts=2050, captureStartedAtMs=now - 1, capturedAtMs=now)
        observation["shop"][1] = {"status": "observed", "value": {"kind": "empty"}}
        observation["gold"]["value"] = 8
        case.read([hud, {"type": "invalidate", "suggestionFrame": 7, "reason": "shop_changed", "emittedAtMs": now}])
        self.assertTrue(case.feedback)
        self.assertTrue(case.invalidated)
        self.assertEqual([entry[0] for entry in self.log],
                         ["suggestion", "input_attempt", "input_sent", "feedback_observed", "invalidate"])

    def test_dry_run_never_sends(self):
        case, events = self.case(execute=False)
        window = FakeWindow()
        case.read(events)
        case.dispatch(window, Batch(), ReadyClip())
        self.assertEqual(window.count, 0)
        self.assertEqual(self.log[-1][0], "input_skipped")

    def test_action_slot_and_revision_must_match(self):
        for field, value in (("action", "roll"), ("action", "xp"), ("slot", 1), ("stateRevision", 2),
                             ("unitId", "WrongUnit"), ("shopVersion", 2)):
            with self.subTest(field=field, value=value):
                case, events = self.case()
                events[1][field] = value
                with self.assertRaisesRegex(StopCase, "does_not_match"):
                    case.read(events)

    def test_untrusted_context_fails_closed(self):
        for field, value in (("source", "replay"), ("context", {"eligible": True, "phase": "combat", "view": "self"})):
            with self.subTest(field=field):
                case, events = self.case()
                events[0]["observation"][field] = value
                with self.assertRaisesRegex(StopCase, "matching_screen_hud_required|hud_does_not_match_card"):
                    case.read(events)

    def test_old_frames_and_expired_card(self):
        case, events = self.case()
        events[0]["observation"]["at"]["captureStartedAtMs"] -= 500
        with self.assertRaisesRegex(StopCase, "stale_suggestion"):
            case.read(events)

    def test_invalidate_and_duplicate_at_input_boundary(self):
        for kind in ("invalidate", "suggestion"):
            with self.subTest(kind=kind):
                case, events = self.case()
                window = FakeWindow()
                case.read(events)
                pending = events[1] if kind == "suggestion" else {"type": kind, "suggestionFrame": 7}
                with self.assertRaisesRegex(StopCase, "invalidated_before_input|duplicate_or_replacement"):
                    case.dispatch(window, Batch(pending), ReadyClip())
                self.assertEqual(window.count, 0)

    def test_old_shop_or_withdrawn_frame_cannot_authorize_buy(self):
        for change in ({"type": "shopChange", "shopVersion": 2},
                       {"type": "invalidate", "suggestionFrame": 7}):
            with self.subTest(change=change):
                case, events = self.case()
                with self.assertRaisesRegex(StopCase, "withdrawn_or_old_shop_suggestion"):
                    case.read([change, *events])

    def test_focus_loss_and_partial_input_never_retry(self):
        for failure, exception, attempts in (("focus", WindowLost, 0), ("partial", InputUncertain, 1)):
            with self.subTest(failure=failure):
                case, events = self.case()
                case.read(events)
                window = FakeWindow(failure)
                with self.assertRaises(exception):
                    case.dispatch(window, Batch(), ReadyClip())
                self.assertEqual(window.count, attempts)
                self.assertFalse(any(kind == "input_sent" for kind, _ in self.log))
                if attempts:
                    with self.assertRaisesRegex(StopCase, "input_already_attempted"):
                        case.dispatch(window, Batch(), ReadyClip())
                    self.assertEqual(window.count, attempts)

    def test_partial_line_waits_and_invalid_json_stops(self):
        path = self.directory / "input"
        path.write_bytes(b'{"type":')
        with path.open("rb") as reader:
            stream = Stream(reader)
            self.assertEqual(stream.poll(), [])
            with path.open("ab") as writer:
                writer.write(b'"hud"}\n')
            self.assertEqual(stream.poll(), [{"type": "hud"}])
            with path.open("ab") as writer:
                writer.write(b"malformed\n")
            with self.assertRaisesRegex(StopCase, "invalid_event_json"):
                stream.poll()

    def test_renderer_evidence_matches_revision_and_filters_fields(self):
        case, events = self.case()
        case.read(events)
        file = self.directory / "renderer"
        now = case.card["emittedAtMs"]
        file.write_text(json.dumps({
            "type": "suggestionWritten", "action": "buy", "frame": 7, "pts": 2000,
            "stateRevision": CONFIG["stateRevision"], "emittedAtMs": now,
            "receivedAtMs": now + 1, "writtenAtMs": now + 2, "private": "filtered",
        }))
        renderer_evidence(file, case.card, self.record)
        self.assertEqual(self.log[-1][0], "renderer_written")
        self.assertNotIn("private", self.log[-1][1])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools unavailable")
    def test_synthetic_cli_clip_timeline(self):
        out = self.directory / "proof"
        subprocess.run([sys.executable, str(HERE / "run.py"), "--config", str(HERE / "synthetic-buy.json"),
                        "--synthetic", "--out", str(out)], check=True, capture_output=True, timeout=15)
        events = [json.loads(line) for line in out.joinpath("timeline.jsonl").read_text().splitlines()]
        self.assertEqual(events[0]["live"], "NOT_RUN")
        self.assertEqual(events[-1]["outcome"], "dry_run")
        self.assertNotIn("input_sent", [event["type"] for event in events])
        frames = [event for event in events if event["type"] == "clip_frame"]
        probe = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=time_base:frame=best_effort_timestamp", "-of", "json", str(out / "game.mkv"),
        ])
        metadata = json.loads(probe)
        self.assertEqual(metadata["streams"][0]["time_base"], "1/1000")
        self.assertEqual([frame["clipPtsMs"] for frame in frames],
                         [frame["best_effort_timestamp"] for frame in metadata["frames"]])
        dispatch = next(event["monotonicNs"] for event in events if event["type"] == "input_skipped")
        self.assertLess(frames[0]["capturedNs"], dispatch)
        self.assertGreater(frames[-1]["capturedNs"], dispatch)


if __name__ == "__main__":
    unittest.main()
