import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from export_scorer import export
from recorder import capture_pts

from run import BuyCase, Clock, StopCase, Stream, load_config, renderer_evidence, synthetic_event_stream
from window_adapter import InputUncertain, WindowLost

HERE = Path(__file__).resolve().parent
CONFIG = load_config(HERE / "synthetic-buy.json", synthetic=True)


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
        return (0, 0, *CONFIG["clientSize"])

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


class ControlledTime:
    def __init__(self):
        self.elapsed_ns = 100_000_000

    def advance_ms(self, ms):
        self.elapsed_ns += ms * 1_000_000

    def monotonic_ns(self):
        return self.elapsed_ns

    def time_ns(self):
        return 1_000_000_000_000 + self.elapsed_ns


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.log = []
        # Patch only the runner's clock so the host and subprocess tests keep real time.
        self.time = ControlledTime()
        clock_patch = patch("run.time", self.time)
        clock_patch.start()
        self.addCleanup(clock_patch.stop)

    def case(self, execute=True):
        clock = Clock()
        self.time.advance_ms(30)
        source = self.directory / "events.jsonl"
        source.unlink(missing_ok=True)
        synthetic_event_stream(source, CONFIG, clock)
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
        self.assertFalse(case.feedback)
        self.time.advance_ms(5)
        now = self.time.time_ns() // 1_000_000
        hud = copy.deepcopy(events[0])
        observation = hud["observation"]
        observation["at"].update(frame=8, pts=2050, captureStartedAtMs=now - 1, capturedAtMs=now)
        observation["shop"][1] = {"status": "observed", "value": {"kind": "empty"}}
        observation["gold"]["value"] = 8
        foreign = {**hud, "streamId": "different-stream"}
        case.read([foreign])
        self.assertFalse(case.feedback)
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

    def test_dry_run_rejects_wrong_window_and_mixed_provenance_before_card(self):
        for change, reason in (
            ("hud_wrong_hwnd", "hud_capture_binding_mismatch"),
            ("card_wrong_hwnd", "suggestion_capture_binding_mismatch"),
            ("hud_wrong_pid", "hud_capture_binding_mismatch"),
            ("card_wrong_title", "suggestion_capture_binding_mismatch"),
            ("card_wrong_size", "suggestion_capture_binding_mismatch"),
            ("wrong_stream", "suggestion_capture_binding_mismatch"),
            ("wrong_time_base", "suggestion_capture_binding_mismatch"),
            ("missing_geometry", "suggestion_capture_binding_mismatch"),
            ("replay_card", "suggestion_screen_source_required"),
            ("replay_hud", "matching_screen_hud_required"),
        ):
            with self.subTest(change=change):
                case, (hud, card) = self.case(execute=False)
                window = FakeWindow()
                geometry = {"window": {"hwnd": 17, "pid": 25, "title": "TFT"},
                            "size": [320, 180], "origin": [0, 0]}
                case.config = {**case.config, **geometry["window"], "clientSize": geometry["size"]}
                for row in (hud, card):
                    row.update(source="screen", streamId="producer-fixture", geometry=copy.deepcopy(geometry))
                if change == "hud_wrong_hwnd":
                    hud["geometry"]["window"]["hwnd"] = 18
                elif change == "card_wrong_hwnd":
                    card["geometry"]["window"]["hwnd"] = 18
                elif change == "hud_wrong_pid":
                    hud["geometry"]["window"]["pid"] += 1
                elif change == "card_wrong_title":
                    card["geometry"]["window"]["title"] = "TFT other"
                elif change == "card_wrong_size":
                    card["geometry"]["size"] = [24, 16]
                elif change == "wrong_stream":
                    card["streamId"] = "different-stream"
                elif change == "wrong_time_base":
                    card["at"]["timeBase"] = [1, 90000]
                elif change == "missing_geometry":
                    del card["geometry"]
                elif change == "replay_card":
                    card["source"] = "replay"
                else:
                    hud["source"] = "replay"
                with self.assertRaisesRegex(StopCase, reason):
                    case.read([hud, card])
                    case.dispatch(window, Batch(), ReadyClip())
                self.assertIsNone(case.card)
                self.assertFalse((self.directory / "card.json").exists())
                self.assertEqual(window.count, 0)
                self.assertEqual(self.log, [])

    def test_pending_hud_binding_and_actual_client_origin_are_rechecked(self):
        for change in ("new_binding", "wrong_origin"):
            with self.subTest(change=change):
                case, (hud, card) = self.case(execute=False)
                window = FakeWindow()
                pending = []
                if change == "new_binding":
                    pending.append({**hud, "streamId": "different-stream"})
                    reason = "hud_changed_before_input"
                else:
                    for event in (hud, card):
                        event["geometry"]["origin"] = [10, 20]
                    reason = "window_capture_origin_mismatch"
                case.read([hud, card])
                with self.assertRaisesRegex(StopCase, reason):
                    case.dispatch(window, Batch(*pending), ReadyClip())
                self.assertEqual(window.count, 0)
                self.assertEqual([kind for kind, _ in self.log], ["suggestion"])
                self.log.clear()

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
        for kind, reason in (
            ("invalidate", "invalidated_before_input"),
            ("wrong_invalidate", "invalidate_identity_mismatch"),
            ("suggestion", "duplicate_or_replacement_suggestion"),
            ("replacement", "duplicate_or_replacement_suggestion"),
        ):
            with self.subTest(kind=kind):
                case, events = self.case()
                window = FakeWindow()
                case.read(events)
                if kind in ("invalidate", "wrong_invalidate"):
                    pending = {"type": "invalidate", "suggestionFrame": 7 if kind == "invalidate" else 8}
                else:
                    pending = dict(events[1])
                    if kind == "replacement":
                        pending["stateRevision"] += 1
                with self.assertRaisesRegex(StopCase, reason):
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
                self.log.clear()
                case, events = self.case()
                case.read(events)
                self.time.advance_ms(5)
                window = FakeWindow(failure)
                with self.assertRaises(exception):
                    case.dispatch(window, Batch(), ReadyClip())
                self.assertEqual(window.count, attempts)
                expected = ["suggestion", "input_attempt"] if attempts else ["suggestion"]
                self.assertEqual([kind for kind, _ in self.log], expected)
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

    def test_capture_pts_floors_elapsed_ns_including_half_tick(self):
        # The first capture is off the global millisecond boundary.
        first = 12_345_678_901_234_567
        for elapsed, expected in ((0, 0), (500_000, 0), (999_999, 0), (1_000_000, 1),
                                  (1_500_000, 1), (1_999_999, 1), (2_000_000, 2)):
            with self.subTest(elapsed=elapsed):
                self.assertEqual(capture_pts(first + elapsed, first), expected)

    def test_review_brackets_dispatch_in_nanoseconds_and_exported_microseconds(self):
        first = 1_000_000
        captured = [first, first + 1_000_500, first + 2_000_000]
        frames = [{"clipPtsMs": capture_pts(ns, first)} for ns in captured]
        rows = [
            {"type": "run", "monotonicNs": 0, "mode": "synthetic_controlled", "commitSha": "synthetic"},
            {"type": "clip_frame", "monotonicNs": first},
            {"type": "suggestion", "monotonicNs": first + 100, "suggestionId": "s", "action": "buy",
             "slot": 2, "unitId": "SyntheticUnit", "stateRevision": 3, "expiresMonotonicNs": 5_000_000},
            {"type": "input_attempt", "monotonicNs": 2_000_100, "suggestionId": "s", "attemptId": "buy-1"},
            {"type": "input_sent", "monotonicNs": 2_000_100, "suggestionId": "s", "attemptId": "buy-1"},
            {"type": "outcome", "monotonicNs": 4_000_000},
        ]
        review = {"attemptId": "buy-1", "clipSha256": "hash", "evidence": "simulator_event",
                  "action": {"kind": "buy", "unitId": "SyntheticUnit", "slot": 2}}
        with patch("export_scorer.load_timeline", return_value=rows), \
             patch("export_scorer.clip_frames", return_value=("hash", frames, captured)):
            for before, after, expected in ((0, 2, "confirmed"), (1, 2, "unknown"), (0, 1, "unknown")):
                with self.subTest(before=before, after=after):
                    result = export(self.directory, {**review, "beforeFrame": before, "afterFrame": after})
                    self.assertEqual(result[-1]["status"], expected)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools unavailable")
    def test_synthetic_cli_clip_timeline(self):
        out = self.directory / "proof"
        result = subprocess.run([sys.executable, str(HERE / "run.py"), "--config", str(HERE / "synthetic-buy.json"),
                                 "--synthetic", "--out", str(out)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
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
