from decimal import Decimal
import unittest

from audit_collector_freshness import collector, score


def event(seconds, value):
    return {"schemaVersion": 2, "src": "ocr", "field": "gold", "t_file_s": Decimal(seconds),
            "value": value, "source": "sample.mp4", "reader_commit": "abcdef1"}


def label(seconds, visibility, gold=None):
    return {"t_file_s": Decimal(seconds), "hud_visible": visibility, "gold": gold}


class CollectorFreshnessTests(unittest.TestCase):
    def test_distinguishes_future_stale_withdrawn_and_hidden(self):
        _, _, streams = collector([event("1.0", 1), event("3.0", None), event("4.0", 2)])
        labels = [
            label("0.75", True, 1), label("1.50", True, 1), label("1.75", False), label("2.50", True, 1),
            label("3.00", True, 2), label("3.50", "partial"), label("4.00", "partial", 3),
        ]
        result = score(streams, labels, 750)
        gold = result["fields"]["gold"]
        for name, expected in dict(absent=1, stale=1, withdrawn=1, correct=1, wrong=1, visible=5,
                                   hidden=1, emitted_on_hidden=1, unlabeled=1).items():
            self.assertEqual(gold[name], expected, name)
        self.assertEqual(result["partial_frames"], 2)
        self.assertEqual(result["hidden_emission_frames"], 1)
        self.assertEqual(gold["false_confident_rate"], 2 / 6)

    def test_rejects_repeated_event_timestamps_and_hidden_values(self):
        with self.assertRaisesRegex(ValueError, "Repeated"):
            collector([event("1", 5), event("1", 7)])
        _, _, streams = collector([event("1", 5)])
        with self.assertRaisesRegex(ValueError, "Hidden"):
            score(streams, [label("1", False, 7)], 0)


if __name__ == "__main__":
    unittest.main()
