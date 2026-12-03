"""Independent visual evidence and fail-closed classification for replay."""
import unittest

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


class ReplayContextTest(unittest.TestCase):
    def setUp(self):
        self.profile = {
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

    def test_longer_confirmation_waits_through_positive_frames_at_the_end_of_a_fade(self):
        reader = ReplayContext(self.profile, (24, 16), confirmation_frames=4)
        clear = frame((LEFT, HORIZONTAL), *self.own_view)
        obscured = frame(*self.own_view)
        self.assertEqual([reader.observe(clear.crop)["eligible"] for _ in range(4)],
                         [False, False, False, True])
        self.assertFalse(reader.observe(obscured.crop)["eligible"])
        self.assertEqual([reader.observe(clear.crop)["eligible"] for _ in range(4)],
                         [False, False, False, True])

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

    def test_small_blue_portal_blocks_even_when_the_capacity_marker_still_matches(self):
        profile = {
            "capacity": [anchor(LEFT, HORIZONTAL)],
            "arena": [anchor(MIDDLE, VERTICAL)],
            "controls": [anchor(RIGHT, CHECKER)],
            "transition": [{"box": [0, .5, 8 / 24, 1], "blue_portal": True}],
        }
        reader = ReplayContext(profile, (24, 16))
        own_planning = frame((LEFT, HORIZONTAL), *self.own_view).convert("RGB")
        reader.observe(own_planning.crop)
        self.assertTrue(reader.observe(own_planning.crop)["eligible"])
        own_planning.putpixel((3, 11), (25, 75, 250))
        result = reader.observe(own_planning.crop)
        self.assertEqual((result["phase"], result["eligible"]), ("transition", False))

    def test_profile_absence_and_misaligned_arena_fail_closed(self):
        self.assertFalse(ReplayContext(None, (24, 16)).observe(frame().crop)["eligible"])
        wrong_arena = frame((LEFT, HORIZONTAL), (MIDDLE, CHECKER), (RIGHT, CHECKER))
        self.reader.observe(wrong_arena.crop)
        result = self.reader.observe(wrong_arena.crop)
        self.assertEqual((result["view"], result["eligible"]), ("unknown", False))


if __name__ == "__main__":
    unittest.main()
