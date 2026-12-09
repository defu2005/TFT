import unittest

from purchase_replay import check_purchase


class PurchaseReplayTests(unittest.TestCase):
    def setUp(self):
        self.start = dict(frame=10, window="match1/seat1/2-1", planning=True, gold=5,
                          shop={"shop:3":["Senna", 3]}, copies={"Senna":2}, can_buy=True,
                          layout={"size":[90,60], "targets":{"shop:3":[23,50]}})
        self.latest = dict(self.start, frame=11)
        self.after = dict(self.latest, frame=13, shop={"shop:3":None}, gold=2, copies={"Senna":3})

    def test_changed_shop_replans_without_a_gesture(self):
        changed = dict(self.latest, shop={"shop:3":["Other",3]})
        self.assertEqual(check_purchase(3, self.start, changed, []), {"status":"replan"})

    def test_slow_hud_emits_one_gesture_and_accepts_star_up(self):
        r = check_purchase(3, self.start, self.latest, [dict(self.latest, frame=12), self.after])
        self.assertEqual((r["status"], r["frame"]), ("confirmed",13))
        self.assertEqual(len(r["gesture"]["events"]), 2)

    def test_partial_stale_or_next_round_evidence_is_insufficient(self):
        for frame in [dict(self.after, copies={}), dict(self.after, frame=10),
                      dict(self.after, window="other"), dict(self.after, shop={})]:
            self.assertEqual(check_purchase(3, self.start, self.latest, [frame])["status"],"unconfirmed")
