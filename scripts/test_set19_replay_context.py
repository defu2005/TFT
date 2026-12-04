"""Independent visual evidence and fail-closed classification for replay."""
from dataclasses import dataclass
import unittest
from unittest.mock import Mock

from PIL import Image

from set19_replay_context import ReplayContext


# Distinct patterns in four disjoint parts of a tiny synthetic frame.
DARK, LIGHT = 32, 185
HORIZONTAL = bytes([DARK] * 32 + [LIGHT] * 32)
VERTICAL = bytes(([DARK] * 4 + [LIGHT] * 4) * 8)
CHECKER = bytes(LIGHT if (x + y) % 2 else DARK for y in range(8) for x in range(8))
REVERSED = HORIZONTAL[::-1]
LEFT, MIDDLE, RIGHT, BOTTOM = (0, 0, 8, 8), (8, 0, 16, 8), (16, 0, 24, 8), (0, 8, 8, 16)


def anchor(box, *patterns):
    return {
        "box": [coordinate / limit for coordinate, limit in zip(box, (24, 16, 24, 16))],
        "signatures": [pattern.hex() for pattern in patterns],
        "max_error": 15,
        "min_correlation": .95,
    }


def frame(*tiles):
    image = Image.new("L", (24, 16), 90)
    for box, pattern in tiles:
        image.paste(Image.frombytes("L", (8, 8), pattern), box[:2])
    return image


@dataclass(frozen=True)
class SyntheticFrame:
    image: Image.Image
    frame: int
    pts: int
    capture_started_ns: int
    captured_ns: int
    stream_id: str = "context-fixture"
    source: str = "synthetic"
    time_base: tuple = (1, 1000)


class ReplayContextTest(unittest.TestCase):
    def setUp(self):
        self.profile = {
            "aspect_ratio": [3, 2],
            "capacity": [anchor(LEFT, HORIZONTAL, REVERSED)],
            "arena": [anchor(MIDDLE, VERTICAL)],
            "controls": [anchor(RIGHT, CHECKER)],
            "scouting": [anchor(BOTTOM, VERTICAL)],
            "combat": [anchor(LEFT, VERTICAL)],
            "transition": [anchor(BOTTOM, HORIZONTAL)],
        }
        self.reader = ReplayContext(self.profile, (24, 16))
        self.own_view = ((MIDDLE, VERTICAL), (RIGHT, CHECKER))

    def test_open_requires_current_phase_and_view_for_two_source_frames(self):
        own_planning = frame((LEFT, HORIZONTAL), *self.own_view)
        self.assertFalse(self.reader.observe(own_planning.crop)["eligible"])
        result = self.reader.observe(own_planning.crop)
        self.assertEqual((result["phase"], result["view"], result["eligible"]), ("planning", "self", True))
        self.assertEqual(set(result["evidence"]), {"capacity", "arena", "controls"})

    def test_a_single_occluded_frame_closes_and_resets_confirmation(self):
        own_planning = frame((LEFT, HORIZONTAL), *self.own_view)
        for _ in range(2):
            self.reader.observe(own_planning.crop)
        overlay = frame((LEFT, HORIZONTAL), (MIDDLE, VERTICAL))
        result = self.reader.observe(overlay.crop)
        self.assertEqual((result["view"], result["eligible"], result["reason"]), ("unknown", False, "controls_missing"))
        self.assertFalse(self.reader.observe(own_planning.crop)["eligible"])

    def test_scouting_overrides_a_matching_arena_and_unchanged_shop(self):
        scouted = frame((LEFT, HORIZONTAL), *self.own_view, (BOTTOM, VERTICAL))
        self.reader.observe(scouted.crop)
        result = self.reader.observe(scouted.crop)
        self.assertEqual((result["phase"], result["view"], result["eligible"]), ("planning", "scouting", False))

    def test_combat_on_own_arena_cannot_open(self):
        combat = frame((LEFT, VERTICAL), *self.own_view)
        result = self.reader.observe(combat.crop)
        self.assertEqual((result["phase"], result["view"], result["eligible"]), ("combat", "self", False))

    def test_transition_overrides_a_visible_team_size_marker(self):
        transition = frame((LEFT, REVERSED), *self.own_view, (BOTTOM, HORIZONTAL))
        result = self.reader.observe(transition.crop)
        self.assertEqual((result["phase"], result["eligible"]), ("transition", False))

    def test_profile_absence_and_misaligned_arena_fail_closed(self):
        missing = ReplayContext(None, (24, 16))
        own_planning = frame((LEFT, HORIZONTAL), *self.own_view)
        for _ in range(2):
            result = missing.observe(own_planning.crop)
            self.assertFalse(result["eligible"])
            self.assertEqual(result["reason"], "profile_missing")
        wrong_arena = frame((LEFT, HORIZONTAL), (MIDDLE, CHECKER), (RIGHT, CHECKER))
        self.reader.observe(wrong_arena.crop)
        result = self.reader.observe(wrong_arena.crop)
        self.assertEqual((result["view"], result["eligible"]), ("unknown", False))

    def test_profile_rejects_wrong_aspect_or_missing_positive_group(self):
        with self.assertRaisesRegex(ValueError, "aspect ratio"):
            ReplayContext(self.profile, (32, 16))
        bad = dict(self.profile)
        del bad["controls"]
        with self.assertRaisesRegex(ValueError, "capacity, arena and controls"):
            ReplayContext(bad, (24, 16))

    def test_same_ratio_at_another_scale_uses_normalized_anchors(self):
        own_planning = frame((LEFT, HORIZONTAL), *self.own_view).resize((48, 32), Image.Resampling.NEAREST)
        scaled = ReplayContext(self.profile, own_planning.size)
        self.assertFalse(scaled.observe(own_planning.crop)["eligible"])
        self.assertTrue(scaled.observe(own_planning.copy().crop)["eligible"])

    def test_ocr_stub_and_detector_share_each_frame_envelope_and_clock(self):
        ocr = Mock(side_effect=lambda item: (item.image.getpixel((9, 1)), item.captured_ns))
        detect = Mock(side_effect=lambda item: self.reader.observe(item.image.crop))
        verdicts = []
        for index, capture_started_ns in enumerate((8_000_000, 58_000_000)):
            item = SyntheticFrame(frame((LEFT, HORIZONTAL), *self.own_view), index, 2100 + index * 50,
                                  capture_started_ns, capture_started_ns + 1_000_000)
            self.assertEqual(ocr(item), (DARK, item.captured_ns))
            verdicts.append(detect(item))

        envelopes = [call.args[0] for call in detect.call_args_list]
        self.assertEqual([item.pts for item in envelopes], [2100, 2150])
        self.assertEqual([item.captured_ns for item in envelopes], [9_000_000, 59_000_000])
        self.assertIsNot(envelopes[0].image, envelopes[1].image)
        for ocr_call, context_frame in zip(ocr.call_args_list, envelopes, strict=True):
            self.assertIs(ocr_call.args[0], context_frame)
            self.assertEqual((context_frame.stream_id, context_frame.source, context_frame.time_base),
                             ("context-fixture", "synthetic", (1, 1000)))
        self.assertEqual([result["eligible"] for result in verdicts], [False, True])
        self.assertEqual(set(verdicts[-1]["evidence"]), {"capacity", "arena", "controls"})


if __name__ == "__main__":
    unittest.main()
