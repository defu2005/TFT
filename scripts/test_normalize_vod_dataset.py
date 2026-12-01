import importlib.util
from pathlib import Path
import unittest


SPEC = importlib.util.spec_from_file_location(
    "normalize_vod_dataset", Path(__file__).with_name("normalize-vod-dataset.py")
)
NORMALIZER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(NORMALIZER)


class EconomyFieldsTests(unittest.TestCase):
    def test_missing_occluded_and_zero_are_distinct(self):
        fields = NORMALIZER.normalize_fields({
            "status": "observed",
            "evidence_ids": ["frame"],
            "data": {"gold": 0, "stage": "2-6", "level": None, "hidden": ["level"], "reason": "collapsed"},
        })
        self.assertEqual(fields["gold"]["value"], 0)
        self.assertEqual(fields["level"]["status"], "obscured")
        self.assertIsNone(fields["level"]["value"])
        self.assertEqual(fields["hp"]["status"], "untested")
        self.assertEqual(fields["stage"]["value"], 2)
        self.assertEqual(fields["round"]["value"], 6)
        self.assertEqual(fields["round"]["evidence_ids"], ["frame"])

    def test_shop_slots_preserve_empty_cost_and_unknown_price(self):
        fields = NORMALIZER.normalize_fields({
            "evidence_ids": ["frame"],
            "observations": [{
                "field": "self.shop",
                "status": "observed",
                "value": [
                    {"kind": "empty"}, {"name": "Qiyana", "cost": 2},
                    {"kind": "non_champion_card", "name": "Offer", "price": 0},
                    None, {"kind": "unknown"},
                ],
            }],
        })
        self.assertEqual(fields["shop_slot_1"]["value"], {"kind": "empty"})
        self.assertEqual(fields["shop_slot_2"]["value"]["cost"], 2)
        self.assertIsNone(fields["shop_slot_2"]["value"]["price"])
        self.assertEqual(fields["shop_slot_3"]["value"]["kind"], "offer")
        self.assertEqual(fields["shop_slot_3"]["value"]["price"], 0)
        self.assertEqual(fields["shop_slot_4"]["status"], "untested")
        self.assertEqual(fields["shop_slot_5"]["status"], "ambiguous")

    def test_values_without_evidence_or_with_unknown_status_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "needs evidence"):
            NORMALIZER.observation({"status": "observed", "value": 0})
        with self.assertRaisesRegex(ValueError, "inconsistent value"):
            NORMALIZER.observation({"status": "obscured", "value": 0}, ["frame"])


if __name__ == "__main__":
    unittest.main()
