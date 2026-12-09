import unittest

from client_gesture import plan_gesture


class ClientGestureTests(unittest.TestCase):
    layout = {"size": [100, 60], "targets": {"shop:1": [10, 50], "bench:2": [12, 40],
                                            "hex:2,1": [40, 20], "opponent:3": [90, 15]}}

    def test_click_and_scout_release_on_selected_target(self):
        for action, target in [("click", "shop:1"), ("scout", "opponent:3")]:
            result = plan_gesture(self.layout, action, target)
            self.assertFalse(result["executed"])
            self.assertEqual(result["events"], [{"event": event, "at": self.layout["targets"][target]}
                                                for event in ("down", "up")])

    def test_drag_transfers_to_selected_hex(self):
        events = plan_gesture(self.layout, "drag", "bench:2", "hex:2,1")["events"]
        self.assertEqual(events, [{"event": "down", "at": [12, 40]}, {"event": "move", "at": [40, 20]},
                                  {"event": "up", "at": [40, 20]}])

    def test_unseen_or_invalid_targets(self):
        for args in [("scout", "opponent:7"), ("scout", "shop:1"), ("drag", "bench:2"),
                     ("drag", "shop:1", "shop:1"), ("click", "shop:1", "bench:2")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                plan_gesture(self.layout, *args)
        with self.assertRaises(ValueError):
            plan_gesture({"size": [10, 10], "targets": {"shop:1": [10, 0]}}, "click", "shop:1")
