"""Independent visual evidence and fail-closed classification for replay."""
from dataclasses import dataclass, replace
import unittest
from unittest.mock import Mock

from PIL import Image

from set19_replay_context import FrameIdentity, ReplayContext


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
        self.next_frame = 0

    def observe(self, image, detector=None):
        index = self.next_frame
        self.next_frame += 1
        identity = FrameIdentity("fixture", index, 2100 + index * 50, (1, 1000), image.size)
        return (detector or self.reader).observe(image.crop, identity)

    def test_open_requires_current_phase_and_view_for_two_source_frames(self):
        own_planning = frame((LEFT, HORIZONTAL), *self.own_view)
        self.assertFalse(self.observe(own_planning)["eligible"])
        result = self.observe(own_planning)
        self.assertEqual((result["phase"], result["view"], result["eligible"]), ("planning", "self", True))
        self.assertEqual(set(result["evidence"]), {"capacity", "arena", "controls"})

    def test_a_single_occluded_frame_closes_and_resets_confirmation(self):
        own_planning = frame((LEFT, HORIZONTAL), *self.own_view)
        for _ in range(2):
            self.observe(own_planning)
        overlay = frame((LEFT, HORIZONTAL), (MIDDLE, VERTICAL))
        result = self.observe(overlay)
        self.assertEqual((result["view"], result["eligible"], result["reason"]), ("unknown", False, "controls_missing"))
        self.assertFalse(self.observe(own_planning)["eligible"])

    def test_scouting_overrides_a_matching_arena_and_unchanged_shop(self):
        scouted = frame((LEFT, HORIZONTAL), *self.own_view, (BOTTOM, VERTICAL))
        self.observe(scouted)
        result = self.observe(scouted)
        self.assertEqual((result["phase"], result["view"], result["eligible"]), ("planning", "scouting", False))

    def test_combat_on_own_arena_cannot_open(self):
        combat = frame((LEFT, VERTICAL), *self.own_view)
        result = self.observe(combat)
        self.assertEqual((result["phase"], result["view"], result["eligible"]), ("combat", "self", False))

    def test_transition_overrides_a_visible_team_size_marker(self):
        transition = frame((LEFT, REVERSED), *self.own_view, (BOTTOM, HORIZONTAL))
        result = self.observe(transition)
        self.assertEqual((result["phase"], result["eligible"]), ("transition", False))

    def test_profile_absence_and_misaligned_arena_fail_closed(self):
        missing = ReplayContext(None, (24, 16))
        own_planning = frame((LEFT, HORIZONTAL), *self.own_view)
        for _ in range(2):
            result = self.observe(own_planning, missing)
            self.assertFalse(result["eligible"])
            self.assertEqual(result["reason"], "profile_missing")
        wrong_arena = frame((LEFT, HORIZONTAL), (MIDDLE, CHECKER), (RIGHT, CHECKER))
        self.observe(wrong_arena)
        result = self.observe(wrong_arena)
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
        self.assertFalse(self.observe(own_planning, scaled)["eligible"])
        self.assertTrue(self.observe(own_planning.copy(), scaled)["eligible"])

    def test_ocr_stub_and_detector_share_each_frame_envelope_and_clock(self):
        ocr = Mock(side_effect=lambda item: (item.image.getpixel((9, 1)), item.captured_ns))
        detect = Mock(side_effect=lambda item: self.reader.observe(item.image.crop,
            FrameIdentity(item.stream_id, item.frame, item.pts, item.time_base, item.image.size)))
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

    def test_duplicate_envelope_resets_pending_confirmation(self):
        image = frame((LEFT, HORIZONTAL), *self.own_view)
        identity = FrameIdentity("fixture", 4, 2100, (1, 1000), image.size)
        self.assertEqual(self.reader.observe(image.crop, identity)["reason"], "confirming")
        unused_crop = Mock(side_effect=AssertionError("duplicate must not be cropped"))
        result = self.reader.observe(unused_crop, identity)
        self.assertEqual((result["eligible"], result["reason"]), (False, "duplicate_frame"))
        unused_crop.assert_not_called()
        next_identity = replace(identity, frame=5, pts=2150)
        result = self.reader.observe(image.crop, next_identity)
        self.assertEqual((result["eligible"], result["reason"]), (False, "confirming"))
        # A separate frame can have exactly the same pixels.
        result = self.reader.observe(image.copy().crop, replace(identity, frame=6, pts=2200))
        self.assertEqual((result["eligible"], result["reason"]), (True, "confirmed"))

    def test_duplicate_after_confirmation_requires_two_new_frames(self):
        image = frame((LEFT, HORIZONTAL), *self.own_view)
        for frame_number, pts, eligible, reason in (
            (7, 2100, False, "confirming"),
            (8, 2150, True, "confirmed"),
            (8, 2150, False, "duplicate_frame"),
            (9, 2200, False, "confirming"),
            (10, 2250, True, "confirmed"),
        ):
            identity = FrameIdentity("fixture", frame_number, pts, (1, 1000), image.size)
            result = self.reader.observe(image.copy().crop, identity)
            self.assertEqual((result["eligible"], result["reason"]), (eligible, reason), identity)

    def test_partial_advance_or_reversal_resets_confirmation(self):
        image = frame((LEFT, HORIZONTAL), *self.own_view)
        first = FrameIdentity("fixture", 4, 2100, (1, 1000), image.size)
        last = replace(first, frame=5, pts=2150)
        for bad_frame, bad_pts in ((6, 2150), (5, 2200), (4, 2100), (4, 2200), (6, 2100)):
            with self.subTest(frame=bad_frame, pts=bad_pts):
                reader = ReplayContext(self.profile, image.size)
                reader.observe(image.crop, first)
                self.assertTrue(reader.observe(image.crop, last)["eligible"])
                bad = replace(last, frame=bad_frame, pts=bad_pts)
                unused_crop = Mock(side_effect=AssertionError("invalid order must not be cropped"))
                result = reader.observe(unused_crop, bad)
                self.assertEqual((result["eligible"], result["reason"]), (False, "frame_order_invalid"))
                unused_crop.assert_not_called()
                self.assertEqual(reader.observe(image.crop, last)["reason"], "duplicate_frame")
                self.assertEqual(reader.observe(image.crop, first)["reason"], "frame_order_invalid")
                self.assertFalse(reader.observe(image.crop, replace(last, frame=6, pts=2200))["eligible"])
                self.assertTrue(reader.observe(image.crop, replace(last, frame=7, pts=2250))["eligible"])

    def test_stream_time_base_or_geometry_change_requires_two_fresh_frames(self):
        image = frame((LEFT, HORIZONTAL), *self.own_view)
        first = FrameIdentity("fixture", 4, 2100, (1, 1000), image.size)
        last = replace(first, frame=5, pts=2150)
        for changed in (replace(first, stream_id="new-stream"), replace(first, time_base=(1, 90000)),
                        replace(first, frame_size=(48, 32))):
            with self.subTest(identity=changed):
                reader = ReplayContext(self.profile, image.size)
                self.assertFalse(reader.observe(image.crop, first)["eligible"])
                unused_crop = Mock(side_effect=AssertionError("source boundary must not be cropped"))
                result = reader.observe(unused_crop, changed)
                self.assertEqual((result["eligible"], result["reason"]), (False, "frame_source_changed"))
                unused_crop.assert_not_called()
                new_image = image.resize(changed.frame_size, Image.Resampling.NEAREST)
                self.assertFalse(reader.observe(new_image.crop,
                    replace(changed, frame=5, pts=2150))["eligible"])
                self.assertTrue(reader.observe(new_image.copy().crop,
                    replace(changed, frame=6, pts=2200))["eligible"])

    def test_missing_identity_or_incompatible_geometry_revokes_confirmation(self):
        image = frame((LEFT, HORIZONTAL), *self.own_view)
        first = FrameIdentity("fixture", 4, 2100, (1, 1000), image.size)
        last = replace(first, frame=5, pts=2150)
        for bad, reason in ((None, "frame_identity_missing"),
                            (replace(last, stream_id=""), "frame_identity_missing"),
                            (replace(last, frame_size=(32, 16)), "frame_geometry_invalid")):
            with self.subTest(identity=bad):
                reader = ReplayContext(self.profile, image.size)
                reader.observe(image.crop, first)
                self.assertTrue(reader.observe(image.crop, last)["eligible"])
                result = reader.observe(image.crop, bad)
                self.assertEqual((result["eligible"], result["reason"]), (False, reason))
                self.assertFalse(reader.observe(image.crop, replace(last, frame=6, pts=2200))["eligible"])
                self.assertTrue(reader.observe(image.crop, replace(last, frame=7, pts=2250))["eligible"])


if __name__ == "__main__":
    unittest.main()
