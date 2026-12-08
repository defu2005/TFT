import unittest
import sys
from pathlib import Path

# Support the repository-root invocation documented in the task.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tft_sim.opponent_tracker import OpponentTracker, predict_next_opponents


class OpponentTrackerTests(unittest.TestCase):
    def test_lobby_hp_preserves_unknown_and_marks_zero_eliminated(self):
        tracker = OpponentTracker()
        tracker.ingest_lobby_hp(
            [
                {"player": "Unknown HP", "hp": None},
                {"player": "Missing HP"},
                {"player": "Eliminated", "hp": 0},
            ],
            t_sec=10,
        )

        self.assertIsNone(tracker.players["unknown hp"]["hp"])
        self.assertFalse(tracker.players["unknown hp"]["eliminated"])
        self.assertIsNone(tracker.players["missing hp"]["hp"])
        self.assertFalse(tracker.players["missing hp"]["eliminated"])
        self.assertEqual(tracker.players["eliminated"]["hp"], 0)
        self.assertTrue(tracker.players["eliminated"]["eliminated"])

    def test_contested_counts_stars_unknown_and_staleness(self):
        tracker = OpponentTracker()
        for player, star in [("One", 1), ("Two", 2), ("Three", 3), ("Unknown", None)]:
            tracker.ingest_scout_observation(
                player,
                t_sec=90,
                units=[{"champion": "  Ahri ", "star": star, "items": []}],
            )
        tracker.ingest_scout_observation(
            "Stale", t_sec=1, units=[{"champion": "Ahri", "star": 3}]
        )

        result = tracker.get_contested_counts("ahri", now_s=100, max_staleness_s=20)
        self.assertEqual(result["known_copies"], 13)
        self.assertEqual(result["min_total_copies"], 14)
        self.assertEqual(result["star_unknown_count"], 1)
        self.assertFalse(result["exact_known"])
        self.assertEqual(result["stale_excluded"], 1)
        self.assertEqual(result["stale_players"], ["Stale"])
        self.assertEqual(result["unknown_policy"], "unknown != 0")
        unknown_holder = next(h for h in result["holders"] if h["player"] == "Unknown")
        self.assertEqual(unknown_holder["copies"], 1)
        self.assertFalse(unknown_holder["exact_known"])

    def test_contested_counts_can_include_self_without_losing_unknown_star(self):
        tracker = OpponentTracker()
        tracker.ingest_lobby_hp([{"player": "Me", "hp": 80, "is_self": True}], t_sec=0)
        tracker.ingest_scout_observation(
            "Me", t_sec=10, units=[{"champion": "Lux", "star": None}]
        )
        self.assertEqual(tracker.get_contested_counts("Lux", now_s=10)["min_total_copies"], 0)
        included = tracker.get_contested_counts("Lux", now_s=10, include_self=True)
        self.assertEqual(included["min_total_copies"], 1)
        self.assertEqual(included["star_unknown_count"], 1)

    def test_predict_next_opponents_expected_alive_counts(self):
        scenarios = [(8, 3), (4, 1), (3, 1), (2, 0)]
        for n_alive, expected_exclusions in scenarios:
            with self.subTest(n_alive=n_alive):
                alive = [f"P{i}" for i in range(n_alive)]
                history = [f"P{i}" for i in range(1, n_alive)]
                result = predict_next_opponents("P0", history, alive)
                self.assertEqual(len(result), n_alive - 1 - expected_exclusions)
                self.assertTrue(all(p >= 0 for p in result.values()))
                self.assertAlmostEqual(sum(result.values()), 1.0)

    def test_predict_next_opponents_duplicate_history_never_empties_pool(self):
        alive = [f"P{i}" for i in range(8)]
        for history in (["P1"] * 20, ["P1", "p1", " P1 "] * 10, [f"P{i}" for i in range(1, 8)] * 3):
            result = predict_next_opponents("P0", history, alive)
            self.assertTrue(result)
            self.assertTrue(all(p >= 0 for p in result.values()))
            self.assertAlmostEqual(sum(result.values()), 1.0)

        self.assertEqual(predict_next_opponents("P0", ["P1"], ["p0"]), {})

    def test_method_predictor_and_combat_history(self):
        tracker = OpponentTracker()
        tracker.record_combat("P1", t_sec=12, stage="3-2", outcome="loss")
        self.assertEqual(tracker.recent_opponents, ["P1"])
        self.assertEqual(
            tracker.predict_next_opponents("P0", tracker.recent_opponents, ["P0", "P1", "P2"]),
            {"P2": 1.0},
        )

    def test_pressure_ranks_unscouted_and_stale_likely_opponents(self):
        tracker = OpponentTracker()
        tracker.ingest_lobby_hp(
            [
                {"player": "Me", "hp": 90, "is_self": True},
                {"player": "Fresh", "hp": 80},
                {"player": "Stale", "hp": 70},
                {"player": "Unscouted", "hp": 60},
                {"player": "Other", "hp": 50},
            ],
            t_sec=90,
        )
        tracker.ingest_scout_observation(
            "Fresh", t_sec=95, units=[{"champion": "Ashe", "star": 1}], traits=[{"name": "Frost"}]
        )
        tracker.ingest_scout_observation(
            "Stale", t_sec=1, units=[{"champion": "Ashe", "star": 2}], traits=[{"name": "Frost"}]
        )
        tracker.ingest_scout_observation(
            "Other", t_sec=95, units=[{"champion": "Ashe", "star": 3}], traits=[{"name": "Hunter"}]
        )
        tracker.record_combat("Fresh", t_sec=98)
        tracker.record_combat("Other", t_sec=99)

        summary = tracker.summarize_lobby_pressure(
            "Me", ["Frost"], ["Ashe"], now_s=100, max_staleness_s=20
        )
        self.assertEqual(summary["contested_risk"], "high")
        self.assertEqual(summary["next_opponent_probs"]["Unscouted"], 0.5)
        self.assertEqual(summary["next_opponent_probs"]["Stale"], 0.5)
        self.assertEqual(
            summary["recommended_scout_targets"],
            ["Unscouted", "Stale", "Fresh", "Other"],
        )
        self.assertEqual(summary["trait_overlap"], [{"player": "Fresh", "traits": ["frost"]}])

    def test_audit_edge_cases_dedup_negative_hp_and_self_player_without_flag(self):
        # Duplicate alive_players still normalize probabilities to 1.0.
        probs = predict_next_opponents("Me", ["A"], ["Me", "A", " a ", "B", "B", "C", "D"])
        self.assertAlmostEqual(sum(probs.values()), 1.0)
        self.assertNotIn("A", probs)

        # Boolean/negative HP and transient None keep elimination monotonic once <= 0.
        tracker = OpponentTracker()
        tracker.ingest_lobby_hp([{"player": "Opp1", "hp": -3}, {"player": "Opp2", "hp": False}], t_sec=10)
        self.assertTrue(tracker.players["opp1"]["eliminated"])
        self.assertIsNone(tracker.players["opp2"]["hp"])
        self.assertFalse(tracker.players["opp2"]["eliminated"])
        tracker.ingest_lobby_hp([{"player": "Opp1", "hp": None}], t_sec=15)
        self.assertTrue(tracker.players["opp1"]["eliminated"])

        # Self is excluded from lobby pressure contested counts even if is_self wasn't supplied.
        tracker.ingest_scout_observation("Me", t_sec=20, units=[{"champion": "Jinx", "star": True}])
        pressure = tracker.summarize_lobby_pressure("Me", [], ["Jinx"], now_s=21)
        self.assertEqual(pressure["contested_risk"], "low")
        self.assertEqual(pressure["contested_counts"][0]["min_total_copies"], 0)


if __name__ == "__main__":
    unittest.main()
