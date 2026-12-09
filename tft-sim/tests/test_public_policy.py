from types import SimpleNamespace as NS
from dataclasses import FrozenInstanceError
import unittest

from tft_sim.public_policy import observe, candidates, bridge


class Boundary(unittest.TestCase):
    def setUp(self):
        self.p = NS(gold=3, level=4, xp=2, hp=82, streak=-1, shop=["A", None, None, None, None],
                    bench=[], board=[], passed=False, components=[], augment_offer=[], god_offer=[],
                    chosen_augments=[])
        self.state = NS(players={"me": self.p, "them": object()}, round_index=3,
                        set_content=NS(champions={"A": NS(cost=3)}))

    def test_hidden_and_future_invariance(self):
        first = observe(self.state, "me")
        self.state.players["them"] = NS(shop=["A"])
        self.state.pool = NS(remaining=lambda _: 0)
        self.state.rng = object()
        self.assertEqual(first, observe(self.state, "me"))
        self.assertIn(3, candidates(first))
        self.p.shop.clear()
        self.assertEqual(first.shop[0], ("A", 3))
        with self.assertRaises(FrozenInstanceError):
            first.gold = 999

    def test_forced_and_unsupported(self):
        self.p.god_offer = ["A", "B"]
        self.assertEqual(candidates(observe(self.state, "me")), (39, 40))
        self.p.god_offer.clear()
        self.p.shop[0] = "unknown"
        self.assertNotIn(3, candidates(observe(self.state, "me")))

    def test_mask_only_checked_after_decision(self):
        seen = []
        def policy(obs, legal, memory, rng):
            seen.append((obs, legal, memory.get("n", 0), rng.random()))
            memory["n"] = 1
            return 3
        rejected = []
        run = bridge(policy, 123, rejected)
        env = NS(_state=self.state)
        self.assertEqual(run(env, "me", None, [True, True, False, False], None), 0)
        self.assertEqual(run(env, "me", None, [True, True, False, True], None), 3)
        self.assertEqual(len(rejected), 1)
        self.assertEqual(seen[0][:2], seen[1][:2])
        self.assertEqual(seen[1][2], 1)
        bridge(policy, 123, [])(env, "me", None, [True]*43, None)
        self.assertEqual(seen[0], seen[2])
        self.state.players["other"] = self.p
        run(env, "other", None, [True]*43, None)
        self.assertEqual(seen[-1][2], 0)
        with self.assertRaises(ValueError):
            bridge(lambda *_: -1, 123, [])(env, "me", None, [True]*43, None)
