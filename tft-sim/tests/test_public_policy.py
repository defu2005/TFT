from types import SimpleNamespace as NS
from dataclasses import FrozenInstanceError
from functools import partial
import unittest

from tft_sim.public_policy import observe, candidates, bridge, factory_bridge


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
        run = factory_bridge(lambda: partial(policy), 123, rejected)
        env = NS(_state=self.state)
        self.assertEqual(run(env, "me", None, [True, True, False, False], None), 0)
        self.assertEqual(run(env, "me", None, [True, True, False, True], None), 3)
        self.assertEqual(len(rejected), 1)
        self.assertEqual(seen[0][:2], seen[1][:2])
        self.assertEqual(seen[1][2], 1)
        factory_bridge(lambda: partial(policy), 123, [])(env, "me", None, [True]*43, None)
        self.assertEqual(seen[0], seen[2])
        self.state.players["other"] = self.p
        run(env, "other", None, [True]*43, None)
        self.assertEqual(seen[-1][2], 0)
        with self.assertRaises(ValueError):
            factory_bridge(lambda: lambda *_: -1, 123, [])(env, "me", None, [True]*43, None)

    def test_recurrent_callable_isolated_across_seats_and_lobbies(self):
        class CountingPolicy:
            def __init__(self):
                self.calls = 0

            def __call__(self, obs, legal, memory, rng):
                self.calls += 1
                return 0 if self.calls == 1 else 3

        self.state.players["other"] = self.p
        env = NS(_state=self.state)
        for _lobby in range(2):
            run = factory_bridge(CountingPolicy, 12, [])
            picks = [run(env, seat, None, [True]*43, None)
                     for seat in ("me", "other", "other", "me")]
            self.assertEqual(picks, [0, 0, 3, 3])

    def test_factory_cannot_reuse_callable_across_groups(self):
        self.state.players["other"] = self.p
        env = NS(_state=self.state)
        instances = {}
        shared = lambda *_: 0
        for seat in ("me", "other"):
            run = factory_bridge(lambda: shared, 12, [], policy_instances=instances)
            if seat == "me":
                self.assertEqual(run(env, seat, None, [True]*43, None), 0)
            else:
                with self.assertRaisesRegex(ValueError, "fresh callable"):
                    run(env, seat, None, [True]*43, None)

    def test_existing_stateless_bridge(self):
        callback = lambda obs, legal, memory, rng: legal[0]
        self.assertEqual(bridge(callback, 1, [])(NS(_state=self.state), "me", None, [True]*43, None), 0)
