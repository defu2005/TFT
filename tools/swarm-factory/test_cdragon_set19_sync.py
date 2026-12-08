"""Tests for the Set 19 CommunityDragon catalog normalizer."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
MODULE_PATH = HERE / "cdragon_set19_sync.py"
SPEC = importlib.util.spec_from_file_location("cdragon_set19_sync", MODULE_PATH)
sync = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(sync)

SOLVER_PATH = HERE / "board_unit_solver.py"
SOLVER_SPEC = importlib.util.spec_from_file_location("board_unit_solver", SOLVER_PATH)
solver = importlib.util.module_from_spec(SOLVER_SPEC)
assert SOLVER_SPEC.loader is not None
SOLVER_SPEC.loader.exec_module(solver)


def champion(api_name, name, cost, traits, stats=None):
    return {
        "apiName": api_name,
        "name": name,
        "cost": cost,
        "traits": traits,
        "stats": stats or {"hp": 500},
    }


def trait(api_name, name, breakpoints):
    return {"apiName": api_name, "name": name, "effects": [{"minUnits": n} for n in breakpoints]}


def sample_payload(layout="dict"):
    set_obj = {
        "number": 19,
        "mutator": "TFTSet19",
        "champions": [
            champion("TFT19_Ahri", "Ahri", 2, ["Mage", "Spirit", "Mage"]),
            champion("TFT19_Braum", "Braum", 3, ["Guardian"]),
            champion("TFT19_Prop", "Prop", 0, []),
            champion("TFT19_Summon", "Summon", None, ["Summoned"]),
        ],
        "traits": [
            trait("TFT19_Mage", "Mage", [3, 2, 5]),
            trait("TFT19_Spirit", "Spirit", [2]),
            trait("TFT19_Guardian", "Guardian", [2]),
        ],
    }
    if layout == "dict":
        sets = {"18": {"number": 18, "mutator": "TFTSet18"}, "19": set_obj}
        set_data = None
    elif layout == "list":
        sets = [{"number": 18, "mutator": "TFTSet18"}, set_obj]
        set_data = None
    else:
        sets = []
        set_data = [set_obj]
    return {
        "sets": sets,
        "setData": set_data,
        "items": [
            {"apiName": "TFT_Item_Sword", "name": "Sword", "composition": ["A", "B"]},
            {"apiName": "TFTSet19_Item_Orb", "name": "Orb", "composition": []},
            {"apiName": "TFTSet18_Item_Old", "name": "Old", "composition": []},
            {"apiName": "TFTSet19_Augment_Trial", "name": "Trial", "desc": "Test augment"},
            {"apiName": "TFT_Augment_Generic", "name": "Generic", "desc": "Generic augment"},
            {"apiName": "TFTSet18_Augment_Old", "name": "Old augment", "desc": "Old"},
            {"apiName": "TFT18_Unrelated", "name": "Unrelated", "composition": []},
            {"apiName": "TFT17_Augment_OtherSet", "name": "Other", "desc": "Wrong set"},
        ],
    }


class ParseCdragonSetTests(unittest.TestCase):
    def test_selects_dict_keyed_set_and_normalizes_catalog(self):
        catalog = sync.parse_cdragon_set(sample_payload("dict"))
        self.assertEqual(catalog["schema"], "tft.cdragon.set_catalog.v1")
        self.assertEqual(catalog["mutator"], "TFTSet19")
        self.assertEqual(catalog["champion_traits"], {"Ahri": ["Mage", "Spirit"], "Braum": ["Guardian"]})
        self.assertEqual([c["name"] for c in catalog["champions"]], ["Ahri", "Braum"])
        self.assertEqual(catalog["traits"]["Mage"]["breakpoints"], [2, 3, 5])

    def test_selects_list_sets_and_setdata_fallback(self):
        self.assertEqual(sync.parse_cdragon_set(sample_payload("list"))["set_number"], 19)
        self.assertEqual(sync.parse_cdragon_set(sample_payload("setData"))["mutator"], "TFTSet19")

    def test_filters_props_and_separates_items_from_augments(self):
        catalog = sync.parse_cdragon_set(sample_payload())
        self.assertNotIn("Prop", catalog["champion_traits"])
        self.assertNotIn("Summon", catalog["champion_traits"])
        self.assertEqual(set(catalog["items"]), {"Sword", "Orb"})
        self.assertEqual(set(catalog["augments"]), {"Trial", "Generic"})
        self.assertEqual(catalog["counts"], {"champions": 2, "traits": 3, "items": 2, "augments": 2})

    def test_includes_non_traits_when_requested(self):
        catalog = sync.parse_cdragon_set(sample_payload(), include_non_trait=True)
        self.assertIn("Prop", catalog["champion_traits"])
        self.assertIn("Summon", catalog["champion_traits"])

    def test_missing_set_raises_clear_value_error(self):
        with self.assertRaisesRegex(ValueError, "set 19"):
            sync.parse_cdragon_set({"sets": {"18": {"number": 18, "mutator": "TFTSet18"}}})

    def test_trait_mapping_works_with_board_solver(self):
        catalog = sync.parse_cdragon_set(sample_payload())
        frame = {
            "phase": "planning",
            "board_units": [{"owner": "self", "hex": {"row": 0, "col": 0}, "champion": None}],
            "traits": [{"name": "Guardian", "count": 1}],
        }
        solved = solver.solve_board_champions([frame], champion_traits=catalog["champion_traits"])
        self.assertEqual(solved["stats"]["solved_by_trait_csp"], 1)
        self.assertEqual(solved["frames"][0]["board_units"][0]["champion"], "Braum")

    def test_cli_input_output_round_trip_and_load_champion_traits(self):
        with tempfile.TemporaryDirectory() as temp:
            source, output = Path(temp) / "input.json", Path(temp) / "catalog.json"
            source.write_text(json.dumps(sample_payload()), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(MODULE_PATH), "--input", str(source), "--output", str(output)],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(sync.load_champion_traits(output), saved["champion_traits"])
            self.assertEqual(saved["counts"]["champions"], 2)


if __name__ == "__main__":
    unittest.main()
