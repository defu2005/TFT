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

class ExplainedTeacherTests(unittest.TestCase):
    def test_grounding_and_required_explanation(self):
        from tft_sim.teacher_context import validate_explanation
        obs = {1: {"hp": 90}, 2: {"hp": 7, "gold": 16}}
        good = dict(action="roll", alternative="hold", rationale="One loss can eliminate us",
                    risk="Lose income", switch_if="Hold if stable", plan="Stop after an upgrade",
                    unknowns=["pairs"], confidence="medium", evidence_seq=[2],
                    facts=[dict(seq=2, field="hp", value=7)])
        validate_explanation(good, obs, 2, ["roll", "hold"])
        for changes in [dict(rationale=" "), dict(risk=None), dict(confidence=1), dict(plan=""),
                        dict(unknowns="pairs"), dict(action="buy_1"), dict(evidence_seq=[1]),
                        dict(facts=[dict(seq=2, field="hp", value=8)]),
                        dict(facts=[dict(seq=3, field="hp", value=7)])]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_explanation({**good, **changes}, obs, 2, ["roll", "hold"])

    def test_visible_choices(self):
        from tft_sim.teacher_context import available_choices
        obs = dict(gold=1, xp="2/10", board_unit_count=3, board_capacity=4,
                   bench_count=1, shop=[["A", 1], None, ["B", 2]])
        self.assertEqual(set(available_choices(obs)), {"hold", "scout", "abstain", "field_unit", "buy_1"})
        self.assertNotIn("field_unit", available_choices(dict(obs, board_unit_count=4)))
        self.assertNotIn("buy_1", available_choices(dict(obs, bench_count=9)))
