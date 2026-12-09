import unittest
from tft_sim.teacher_context import teacher_prompt


class TeacherContextTests(unittest.TestCase):
    def event(self, seq, observation, match="a", seat=1):
        return dict(match_id=match, seat=seat, seq=seq, observation=observation)

    def prompt(self, events):
        return teacher_prompt("a", 1, events, 2, ["hold", "roll"])

    def test_same_cutoff_excludes_other_seats_matches_and_future(self):
        history = [self.event(0, "opening"), self.event(2, "current")]
        extra = [self.event(3, "outcome"), self.event(0, "other seat", seat=4),
                 self.event(1, "other match", match="b")]
        self.assertEqual(self.prompt(history), self.prompt(extra + history[::-1]))
        self.assertNotEqual(self.prompt(history), self.prompt(history[1:]))

    def test_missing_or_ambiguous_decision_fails(self):
        for events in ([self.event(0, "opening")], [self.event(2, "a"), self.event(2, "b")]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                self.prompt(events)
