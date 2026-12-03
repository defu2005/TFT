from copy import deepcopy
from pathlib import Path
import json
import unittest

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "src/data/fixtures/set19-holdout-k3soju-augments/input.json"


class Set19AugmentOfferTests(unittest.TestCase):
    def setUp(self):
        schema = json.loads((ROOT / "schemas/tft.vod.input.v1.schema.json").read_text())
        self.validator = Draft202012Validator(schema)
        self.record = json.loads(FIXTURE.read_text())

    def test_panel_visibility_and_per_slot_rerolls(self):
        self.validator.validate(self.record)
        snapshots = {s["id"]: s for s in self.record["snapshots"]}
        rerolls = [e for e in self.record["events"] if e["type"] == "augment_reroll"]
        self.assertEqual([e["details"]["augment_slot"]["value"] for e in rerolls], [2, 1, 3])
        for event in rerolls:
            slot = event["details"]["augment_slot"]["value"] - 1
            before = snapshots[event["before_snapshot_id"]]["self"]["augment_offer"]["value"]
            after = snapshots[event["after_snapshot_id"]]["self"]["augment_offer"]["value"]
            self.assertEqual([i for i in range(3) if before[i]["identity"]["value"] != after[i]["identity"]["value"]], [slot])
            self.assertIs(before[slot]["reroll_available"]["value"], True)
            self.assertIs(after[slot]["reroll_available"]["value"], False)
        hidden = snapshots["offer-1320"]["self"]["augment_offer"]
        self.assertEqual((hidden["status"], hidden["value"]), ("obscured", None))
        selection = self.record["events"][-1]
        self.assertEqual(selection["details"]["identity"]["value"]["display_name"], "Sword Overflow")

    def test_offer_representation_rejects_missing_slot_and_non_boolean_reroll(self):
        for damage in (lambda slots: slots.pop(), lambda slots: slots[0]["reroll_available"].update(value=1)):
            invalid = deepcopy(self.record)
            damage(invalid["snapshots"][0]["self"]["augment_offer"]["value"])
            self.assertFalse(self.validator.is_valid(invalid))
