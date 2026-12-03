import io
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest

from PIL import Image

from capture_set19_screen import capture_frame, screen_outputs, stream_frames


class Set19ScreenTests(unittest.TestCase):
    def test_capture_records_start_and_finish_and_retains_an_exact_size_frame(self):
        frame = Image.new("RGB", (16, 12))
        ticks = iter((900, 907))
        observed, timing, reason = capture_frame(lambda: frame, (16, 12), lambda: next(ticks))
        self.assertIs(observed, frame)
        self.assertEqual(timing, {"captureStartedAtMs": 900, "capturedAtMs": 907})
        self.assertIsNone(reason)

    def test_capture_ends_with_a_closed_observation_at_the_next_source_slot(self):
        class Detector:
            def lose_frame(self, reason):
                return {"type": "shopProgress", "context": {"eligible": False, "reason": reason}}

        events = io.StringIO()
        args = SimpleNamespace(width=16, height=12, fps=1, seconds=1, stride=1)
        stream_frames(args, None, Detector(), screen_outputs(events), grab=lambda: self.fail("the slot was late"),
                      clock=lambda: 1000, start=0)
        rows = [json.loads(line) for line in events.getvalue().splitlines()]
        self.assertEqual([(row["record"]["frame"], row["record"]["nextMediaTimeMs"],
                            row["record"]["context"]["reason"]) for row in rows],
                         [(0, 1000, "capture_late"), (1, None, "capture_ended")])
        self.assertTrue(all(row["channel"] == "detector" for row in rows))

    def test_capture_scorer_rejects_missing_slots_or_terminal_observation(self):
        script = Path(__file__).resolve().parents[1] / "docs/validation/set19-replay-readiness/score-screen.py"
        score = runpy.run_path(str(script))["score"]
        with self.assertRaises(ValueError):
            score([], stride=1, expected_frames=1)
        edge = {"type": "contextObservation", "frame": 1, "reason": "capture_ended"}
        with self.assertRaises(ValueError):
            score([edge, edge], stride=1, expected_frames=1)

    def test_terminal_timings_are_unique_and_match_the_issued_suggestion(self):
        script = Path(__file__).resolve().parents[1] / "docs/validation/set19-replay-readiness/score-screen.py"
        score = runpy.run_path(str(script))["score_terminal"]
        rows = [{"type": "hud", "frame": 5, "captureStartedAtMs": 1000},
                {"type": "suggestion", "at": {"frame": 5, "pts": 5}, "stateRevision": 8,
                 "action": "roll", "emittedAtMs": 1080}]
        completion = {"type": "suggestionWritten", "frame": 5, "pts": 5, "stateRevision": 8,
                      "action": "roll", "emittedAtMs": 1080, "receivedAtMs": 1082,
                      "writtenAtMs": 1085, "output": "tty"}
        result = score(rows, [completion])
        self.assertEqual(result["emit_to_written_ms"], {"samples": 1, "p50": 5, "p95": 5})
        self.assertEqual(result["capture_start_to_written_ms"]["p50"], 85)
        with self.assertRaises(ValueError):
            score(rows, [completion, completion])
        with self.assertRaises(ValueError):
            score(rows, [{**completion, "emittedAtMs": 1079}])

    def test_lost_display_or_changed_size_is_closed(self):
        def disconnected():
            raise OSError("display lost")
        for grab, reason in ((disconnected, "capture_unavailable"),
                             (lambda: Image.new("RGB", (17, 12)), "capture_size_changed")):
            with self.subTest(reason=reason):
                observed, _, failure = capture_frame(grab, (16, 12), lambda: 900)
                self.assertIsNone(observed)
                self.assertEqual(failure, reason)


if __name__ == "__main__":
    unittest.main()
