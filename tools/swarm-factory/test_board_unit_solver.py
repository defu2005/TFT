import copy
import unittest

from board_unit_solver import solve_board_champions


class BoardUnitSolverTests(unittest.TestCase):
    def test_temporal_hex_and_bench_propagation_preserves_input_and_names(self):
        frames = [
            {
                "global_idx": 1,
                "t_sec": 1,
                "combat_phase": "planning",
                "board_units": [
                    {"owner": "self", "champion": "Astra", "hex": {"row": 1, "col": 2}},
                    {"owner": "opponent", "champion": "Briar", "hex": {"row": 0, "col": 0}},
                ],
                "bench_units": [{"slot": 2, "champion": "Cinder"}],
            },
            {
                "global_idx": 2,
                "t_sec": 2,
                "combat_phase": "planning",
                "board_units": [
                    {"owner": "self", "champion": None, "hex": {"row": 1, "col": 2}},
                    {"owner": "opponent", "champion": "Briar-renamed", "hex": {"row": 0, "col": 0}},
                ],
                "bench_units": [{"slot": 2, "champion": None}],
            },
        ]
        original = copy.deepcopy(frames)

        result = solve_board_champions(frames)

        self.assertEqual(frames, original)
        self.assertEqual(result["frames"][1]["board_units"][0]["champion"], "Astra")
        self.assertEqual(result["frames"][1]["board_units"][0]["provenance"], "temporal_track")
        self.assertEqual(result["frames"][1]["bench_units"][0]["champion"], "Cinder")
        self.assertEqual(result["frames"][1]["bench_units"][0]["provenance"], "temporal_track")
        self.assertEqual(result["frames"][1]["board_units"][1]["champion"], "Briar-renamed")

    def test_single_shop_purchase_assigns_only_one_new_unnamed_unit(self):
        frames = [
            {"global_idx": 1, "shop_slots": [{"slot": 1, "champion": "Dawn", "purchased": False}], "bench_units": [], "board_units": []},
            {"global_idx": 2, "shop_slots": [{"slot": 1, "champion": "Dawn", "purchased": True}], "bench_units": [{"slot": 3, "champion": None}], "board_units": []},
        ]
        result = solve_board_champions(frames)
        unit = result["frames"][1]["bench_units"][0]
        self.assertEqual(unit["champion"], "Dawn")
        self.assertEqual(unit["provenance"], "shop_purchase_track")

    def test_ambiguous_double_purchase_keeps_new_units_unknown(self):
        frames = [
            {"global_idx": 1, "shop_slots": [{"slot": 1, "champion": "Dawn", "purchased": False}, {"slot": 2, "champion": "Ember", "purchased": False}], "bench_units": [], "board_units": []},
            {"global_idx": 2, "shop_slots": [{"slot": 1, "champion": "Dawn", "purchased": True}, {"slot": 2, "champion": "Ember", "purchased": True}], "bench_units": [{"slot": 3, "champion": None}, {"slot": 4, "champion": None}], "board_units": []},
        ]
        result = solve_board_champions(frames)
        self.assertEqual([u["champion"] for u in result["frames"][1]["bench_units"]], [None, None])

    def test_trait_csp_unique_missing_unit(self):
        frames = [{
            "board_units": [
                {"owner": "self", "champion": "Known", "hex": {"row": 0, "col": 0}},
                {"owner": "self", "champion": None, "hex": {"row": 0, "col": 1}},
            ],
            "traits": [{"name": "Arcane", "count": 2}, {"name": "Warden", "count": 1}],
        }]
        result = solve_board_champions(frames, champion_traits={"Known": ["Arcane"], "Missing": ["Arcane", "Warden"], "Other": ["Arcane"]})
        unit = result["frames"][0]["board_units"][1]
        self.assertEqual(unit["champion"], "Missing")
        self.assertEqual(unit["provenance"], "trait_csp")
        self.assertEqual(unit["confidence"], 0.92)

    def test_trait_csp_ambiguity_retains_candidates(self):
        frames = [{
            "board_units": [{"owner": "self", "champion": None, "hex": {"row": 0, "col": 0}}],
            "traits": [{"name": "Arcane", "count": 1}],
        }]
        result = solve_board_champions(frames, champion_traits={"A": ["Arcane"], "B": ["Arcane"], "C": ["Warden"]})
        unit = result["frames"][0]["board_units"][0]
        self.assertIsNone(unit["champion"])
        self.assertEqual(unit["candidate_champions"], ["A", "B"])

    def test_invalid_evidence_kind_and_empty_rates(self):
        with self.assertRaises(ValueError):
            solve_board_champions([], evidence_kind="imagined")
        result = solve_board_champions([], evidence_kind="real")
        self.assertEqual(result["stats"]["total_units"], 0)
        self.assertIsNone(result["stats"]["named_rate_before"])
        self.assertIsNone(result["stats"]["named_rate_after"])


if __name__ == "__main__":
    unittest.main()
