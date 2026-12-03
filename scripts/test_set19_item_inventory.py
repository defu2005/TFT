from copy import deepcopy
from pathlib import Path
import json
import unittest

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "src/data/fixtures/set19-holdout-k3soju-items/input.json"


class Set19ItemInventoryTests(unittest.TestCase):
    def setUp(self):
        schema = json.loads((ROOT / "schemas/tft.vod.input.v1.schema.json").read_text())
        self.validator = Draft202012Validator(schema)
        self.record = json.loads(FIXTURE.read_text())

    def test_real_inventory_evidence_records_an_occupied_slot_and_unknown_combat(self):
        self.validator.validate(self.record)
        planning, combat = self.record["snapshots"]
        pool = planning["self"]["item_inventory"]["value"]
        self.assertEqual(pool["enumeration"], "partial")
        self.assertEqual(pool["occupied_slots"]["2"]["value"]["display_name"], "Chain Vest")
        self.assertEqual(combat["phase"]["value"], "combat")
        self.assertIsNone(combat["self"]["item_inventory"]["value"])
        self.assertEqual(self.record["events"], [])

    def test_complete_empty_is_valid_and_partial_empty_is_invalid(self):
        pool = self.record["snapshots"][0]["self"]["item_inventory"]["value"]
        pool["occupied_slots"].clear()
        self.assertFalse(self.validator.is_valid(self.record))
        pool["enumeration"] = "complete"
        self.validator.validate(self.record)

    def test_invalid_slot_key_and_item_identity_are_rejected(self):
        for bad_key, bad_value in (
            ("-1", None),
            ("01", None),
            ("2", {"id": None, "display_name": None}),
        ):
            record = deepcopy(self.record)
            pool = record["snapshots"][0]["self"]["item_inventory"]["value"]["occupied_slots"]
            reading = pool.pop("2")
            if bad_value is not None:
                reading["value"] = bad_value
            pool[bad_key] = reading
            self.assertFalse(self.validator.is_valid(record))
