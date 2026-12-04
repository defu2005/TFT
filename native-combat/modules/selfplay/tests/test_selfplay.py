import json
import math
import unittest

from selfplay import (Policy, Rule, League, Toy, TRAIN_SEEDS, EVAL_SEEDS,
                      episode, evaluate, train, checkpoint, restore, masked_softmax,
                      reward, EVAL_OPPONENTS, Experiment)


class SelfplayTests(unittest.TestCase):
    def test_illegal_action_zero_probability(self):
        self.assertEqual(masked_softmax((0, 1, 1e300), (True, True, False))[2], 0)
        self.assertEqual(masked_softmax((0, 1, 3), (False, False, True)), (0, 0, 1))
        with self.assertRaises(ValueError):
            masked_softmax((0, 1, 2), (False, False, False))
        with self.assertRaises(ValueError):
            masked_softmax((math.nan, 0, 0), (True, True, False))
        for seed in range(20):
            t = episode(Policy(), EVAL_OPPONENTS, seed)
            self.assertTrue(all(s['mask'][s['action']] for s in t['steps']))

    def test_training_eval_seed_disjoint(self):
        self.assertFalse(set(TRAIN_SEEDS) & set(EVAL_SEEDS))
        with self.assertRaises(ValueError):
            train(Policy(), League(), [EVAL_SEEDS[0]])
        with self.assertRaises(ValueError):
            evaluate(Policy(), Rule('uniform'), [TRAIN_SEEDS[0]])
        with self.assertRaises(ValueError):
            evaluate(Policy(), Rule('uniform'), [EVAL_SEEDS[0]] * 2)
        self.assertTrue(set(League().opponents(0)).isdisjoint(EVAL_OPPONENTS))

    def test_frozen_opponent_unchanged(self):
        p = Policy()
        league = League()
        frozen = league.freeze(p)
        before = checkpoint(restore(frozen))
        train(p, league, TRAIN_SEEDS[:128])
        self.assertEqual(checkpoint(restore(frozen)), before)
        self.assertNotEqual(checkpoint(p), before)
        self.assertEqual(league.history[0], frozen)

    def test_checkpoint_replay(self):
        p = Policy()
        train(p, League(), TRAIN_SEEDS[:128])
        blob = checkpoint(p)
        self.assertEqual(checkpoint(restore(blob)), blob)
        self.assertEqual(episode(p, EVAL_OPPONENTS, EVAL_SEEDS[0]),
                         episode(restore(blob), EVAL_OPPONENTS, EVAL_SEEDS[0]))
        altered = json.loads(blob)
        altered['payload']['weights'][0][0] += 1
        with self.assertRaises(ValueError):
            restore(json.dumps(altered))

    def test_equal_policy_null_check(self):
        p = Policy()
        r = evaluate(p, restore(checkpoint(p)), EVAL_SEEDS[:64])
        self.assertEqual(r['mean_delta'], 0)
        self.assertLessEqual(r['ci95'][0], 0)
        self.assertGreaterEqual(r['ci95'][1], 0)
        self.assertEqual(r['n'], 64)

    def test_no_policy_hidden_state(self):
        a, b = Toy(42, secret=1), Toy(42, secret=999)
        self.assertEqual(a.observe(0, 0), b.observe(0, 0))
        self.assertEqual(a.observe(0, 1), b.observe(0, 1))
        self.assertEqual(set(vars(a.observe(0, 0))), {'phase', 'cue', 'mask'})
        self.assertIsNone(a.observe(0, 1).cue)
        p = Policy()
        self.assertEqual(episode(p, EVAL_OPPONENTS, 42, secret=1),
                         episode(p, EVAL_OPPONENTS, 42, secret=999))
        for seed in range(20):
            normal = episode(p, EVAL_OPPONENTS, seed)
            shifted = episode(p, EVAL_OPPONENTS, seed, perturb=True)
            for x, y in zip(normal['steps'], shifted['steps']):
                self.assertEqual({k: v for k, v in x.items() if k != 'reward'},
                                 {k: v for k, v in y.items() if k != 'reward'})
        with self.assertRaises(ValueError):
            p.distribution(a.observe(0, 1), None)

    def test_toy_deterministic_learning_smoke(self):
        a, b = Experiment(), Experiment()
        r1, r2 = a.run(), b.run()
        self.assertEqual(r1, r2)
        self.assertEqual(checkpoint(a.policy), checkpoint(b.policy))
        self.assertGreater(r1['old']['mean_delta'], 0.10)
        self.assertGreater(r1['old']['ci95'][0], 0)
        self.assertGreater(r1['cue_accuracy'], 0.85)
        self.assertEqual(r1['null']['mean_delta'], 0)
        self.assertEqual(r1['data_kind'], 'synthetic')

    def test_rank_and_invalid_inputs(self):
        self.assertEqual(reward([1] * 8, 0), .5)
        self.assertEqual(reward([1] + [0] * 7, 0), 1)
        self.assertEqual(reward([0] + [1] * 7, 0), 0)
        self.assertAlmostEqual(sum(reward([1, 1, 0, 0, 1, 0, 1, 0], i)
                                   for i in range(8)), 4)
        for s in (-1, 2**64, True):
            with self.assertRaises(ValueError):
                Toy(s)
        with self.assertRaises(ValueError):
            reward([0] * 7, 0)
        with self.assertRaises(ValueError):
            episode(Policy(), EVAL_OPPONENTS[:6], 42)


if __name__ == '__main__':
    unittest.main()
