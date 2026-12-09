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

class RuntimeAdapterTests(unittest.TestCase):
    def test_unreadable_shop_is_distinct_from_confirmed_empty(self):
        from purchase_replay import runtime_purchase_frame
        at = dict(frame=1, pts=40, timeBase="1/1000")
        known = lambda v: {"status":"observed","value":v}
        unknown = {"status":"unknown","value":None}
        obs = dict(schemaVersion="tft.runtime.observation.v1", at=at, gold=known(52),
                   context=dict(at=at, view="self", phase="planning", eligible=True),
                   shop=[unknown, known({"kind":"empty"}),
                         known(dict(kind="champion",id="kayn",price=known(1))),unknown,unknown])
        inv = dict(at=at, window="match/seat/6-1", copies={"kayn":2}, can_buy=True)
        frame = runtime_purchase_frame(obs, inv)
        self.assertEqual(frame["shop"], {"shop:2":None, "shop:3":["kayn",1]})
        self.assertTrue(frame["planning"])
        self.assertIsNone(runtime_purchase_frame(obs,dict(inv,at=dict(at,pts=41)))["window"])
        self.assertEqual(runtime_purchase_frame(obs)["copies"], {})

    def test_counts_merge_and_partial_evidence(self):
        from purchase_replay import roster_copies
        bench = {"complete":True,"units":[{"slot":0,"id":"kayn","stars":1}]}
        board = {"complete":True,"units":[{"slot":0,"id":"kayn","stars":1}]}
        roster = dict(view="self",bench=bench,board=board)
        self.assertEqual(roster_copies(roster, ["kayn","ziggs"]), {"kayn":2,"ziggs":0})
        board["units"][0]["stars"] = 2
        bench["units"].clear()
        self.assertEqual(roster_copies(roster, ["kayn"]), {"kayn":3})
        board["units"][0]["stars"] = None
        self.assertEqual(roster_copies(roster, ["kayn","ziggs"]), {"ziggs":0})
        bench["complete"] = False
        self.assertEqual(roster_copies(roster, ["ziggs"]), {})
