"""A21: isolated synthetic eight-seat recurrent policy experiment (not TFT)."""
import hashlib
import json
import math
import random
from dataclasses import dataclass
from typing import Protocol

VERSION = 'a21.mock.v1'
TRAIN_SEEDS = tuple(range(10000, 14096))
EVAL_SEEDS = tuple(range(100000, 101024))


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def rng(seed, domain, seat=0):
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError('invalid uint64 seed')
    return random.Random(int(digest([VERSION, seed, domain, seat]), 16))


def masked_softmax(logits, mask):
    if len(logits) != 3 or len(mask) != 3 or any(type(m) is not bool for m in mask):
        raise ValueError('invalid shape or mask')
    if not all(math.isfinite(x) for x in logits) or not any(mask):
        raise ValueError('nonfinite logits or empty mask')
    top = max(x for x, m in zip(logits, mask) if m)
    exps = [math.exp(x - top) if m else 0.0 for x, m in zip(logits, mask)]
    total = sum(exps)
    return tuple(x / total for x in exps)


@dataclass(frozen=True)
class Observation:
    phase: int
    cue: int | None
    mask: tuple[bool, bool, bool]

    def __post_init__(self):
        if (self.phase, self.cue, self.mask) not in (
            (0, 0, (False, False, True)), (0, 1, (False, False, True)),
            (1, None, (True, True, False))):
            raise ValueError('invalid observation')


class PolicyInterface(Protocol):
    def distribution(self, obs: Observation, memory: int | None): ...
    def remember(self, obs: Observation, memory: int | None): ...


class Policy:
    """Finite recurrent memory (last visible cue), trainable softmax head."""
    def __init__(self, weights=None):
        self.weights = [[0.0, 0.0], [0.0, 0.0]] if weights is None else [list(row) for row in weights]
        if len(self.weights) != 2 or any(len(r) != 2 or any(
                type(x) not in (float, int) or not math.isfinite(x) or abs(x) > 100 for x in r)
                for r in self.weights):
            raise ValueError('invalid weights')

    @staticmethod
    def remember(obs, memory):
        return obs.cue if obs.phase == 0 else memory

    def distribution(self, obs, memory):
        if obs.phase == 0:
            return masked_softmax((0, 0, 0), obs.mask)
        if type(memory) is not int or memory not in (0, 1):
            raise ValueError('missing recurrent memory')
        return masked_softmax((*self.weights[memory], 0), obs.mask)


@dataclass(frozen=True)
class Rule:
    name: str

    def __post_init__(self):
        if self.name not in ('uniform', 'teacher', 'anti', 'fixed0', 'fixed1', 'weak_teacher', 'weak_anti'):
            raise ValueError('unknown baseline')

    remember = staticmethod(Policy.remember)

    def distribution(self, obs, memory):
        if obs.phase == 0:
            return (0.0, 0.0, 1.0)
        if type(memory) is not int or memory not in (0, 1):
            raise ValueError('missing memory')
        p = {'uniform': .5, 'teacher': float(memory == 0), 'anti': float(memory == 1),
             'fixed0': 1., 'fixed1': 0., 'weak_teacher': .7 if memory == 0 else .3,
             'weak_anti': .3 if memory == 0 else .7}[self.name]
        return (p, 1 - p, 0.)


class Toy:
    """Only original synthetic data. Each seat sees only its own past cue."""
    def __init__(self, seed, secret=0, perturb=False):
        self.cues = tuple(rng(seed, 'cue', i).randrange(2) for i in range(8))
        self.secret = secret  # intentionally irrelevant hidden sentinel
        self.targets = tuple(c ^ int(perturb and rng(seed, 'shift', i).random() < .25)
                             for i, c in enumerate(self.cues))

    def observe(self, seat, phase):
        if type(seat) is not int or not 0 <= seat < 8 or phase not in (0, 1):
            raise ValueError('invalid seat or phase')
        return Observation(phase, self.cues[seat] if phase == 0 else None,
                           (False, False, True) if phase == 0 else (True, True, False))


def reward(scores, seat):
    if len(scores) != 8 or type(seat) is not int or not 0 <= seat < 8 or any(
            type(s) is not int or s not in (0, 1) for s in scores):
        raise ValueError('invalid toy scores')
    return sum((scores[seat] > s) + .5 * (scores[seat] == s)
               for i, s in enumerate(scores) if i != seat) / 7


def sample(probs, mask, generator):
    if len(probs) != 3 or any(not math.isfinite(p) or p < 0 or (not m and p != 0)
                             for p, m in zip(probs, mask)) or not math.isclose(sum(probs), 1, abs_tol=1e-12):
        raise ValueError('invalid policy distribution')
    u = generator.random()
    acc = 0.
    for i, p in enumerate(probs):
        acc += p
        if p > 0 and u < acc:
            return i
    return max(i for i, p in enumerate(probs) if p > 0)


def episode(policy, opponents, seed, *, secret=0, perturb=False):
    if len(opponents) != 7:
        raise ValueError('seven opponents required')
    env = Toy(seed, secret, perturb)
    scores, steps = [], []
    for seat, p in enumerate((policy, *opponents)):
        memory = None
        generator = rng(seed, 'action', seat)
        for phase in (0, 1):
            obs = env.observe(seat, phase)
            probs = p.distribution(obs, memory)
            action = sample(probs, obs.mask, generator)
            if seat == 0:
                steps.append(dict(phase=phase, cue=obs.cue, mask=list(obs.mask),
                                  action=action, probability=probs[action], reward=0., done=False))
            memory = p.remember(obs, memory)
        scores.append(int(action == env.targets[seat]))
    r = reward(scores, 0)
    steps[-1].update(reward=r, done=True)
    return dict(schema=VERSION, data_kind='synthetic', seed=seed, steps=steps, rank_reward=r,
                cue_correct=int(steps[0]['cue'] == steps[1]['action']), perturb=perturb)


def checkpoint(policy):
    payload = dict(version=VERSION, architecture='finite-recurrent-softmax', weights=policy.weights)
    return canonical(dict(payload=payload, sha256=digest(payload)))


def restore(blob):
    doc = json.loads(blob)
    p = doc['payload']
    if set(doc) != {'payload', 'sha256'} or set(p) != {'version', 'architecture', 'weights'} or (
            p['version'], p['architecture'], digest(p)) != (VERSION, 'finite-recurrent-softmax', doc['sha256']):
        raise ValueError('checkpoint incompatible or corrupted')
    return Policy(p['weights'])


class League:
    def __init__(self):
        self._history = []

    @property
    def history(self):
        return tuple(self._history)

    def freeze(self, policy):
        blob = checkpoint(policy)
        self._history.append(blob)
        return blob

    def opponents(self, seed):
        gen = rng(seed, 'league')
        pool = [Rule('uniform'), Rule('teacher'), Rule('anti'), *self._history]
        picked = [gen.choice(pool) for _ in range(7)]
        if self._history:
            picked[0] = gen.choice(self._history)
        return tuple(restore(x) if isinstance(x, str) else x for x in picked)


EVAL_OPPONENTS = tuple(Rule(x) for x in (
    'fixed0', 'fixed1', 'weak_teacher', 'weak_anti', 'fixed0', 'fixed1', 'weak_teacher'))


def validate_seeds(seeds, allowed):
    seeds = tuple(seeds)
    if not seeds or any(type(x) is not int or x not in allowed for x in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError('invalid, repeated, or wrong partition seeds')
    return seeds


def train(policy, league, seeds):
    seeds = validate_seeds(seeds, TRAIN_SEEDS)
    total = 0.
    for seed in seeds:
        t = episode(policy, league.opponents(seed), seed)
        cue, action = t['steps'][0]['cue'], t['steps'][1]['action']
        probs = policy.distribution(Observation(1, None, (True, True, False)), cue)
        advantage = t['rank_reward'] - .5  # fixed baseline, independent of action
        for i in range(2):
            w = policy.weights[cue][i] + .15 * advantage * ((action == i) - probs[i])
            policy.weights[cue][i] = max(-100., min(100., w))
        total += t['rank_reward']
    return total / len(seeds)


def evaluate(candidate, comparator, seeds, *, perturb=False):
    seeds = validate_seeds(seeds, EVAL_SEEDS)
    a = [episode(candidate, EVAL_OPPONENTS, s, perturb=perturb) for s in seeds]
    b = [episode(comparator, EVAL_OPPONENTS, s, perturb=perturb) for s in seeds]
    n = len(seeds)
    ma = sum(t['rank_reward'] for t in a) / n
    mb = sum(t['rank_reward'] for t in b) / n
    delta = sum(x['rank_reward'] - y['rank_reward'] for x, y in zip(a, b)) / n
    radius = math.sqrt(2 * math.log(40) / n)  # Hoeffding, paired delta in [-1,1]
    return dict(n=n, candidate=ma, comparator=mb, mean_delta=delta,
                ci95=[max(-1., delta-radius), min(1., delta+radius)],
                cue_accuracy=sum(t['cue_correct'] for t in a) / n,
                seed_sha256=digest(seeds), opponent_sha256=digest([p.name for p in EVAL_OPPONENTS]),
                trajectory_sha256=digest([a, b]), perturb=perturb)


class Experiment:
    def __init__(self):
        self.policy = Policy()
        self.league = League()
        self.started = False

    def run(self):
        if self.started:
            raise ValueError('experiment already used')
        self.started = True
        old = self.league.freeze(self.policy)
        means = []
        for i in range(0, len(TRAIN_SEEDS), 1024):
            means.append(train(self.policy, self.league, TRAIN_SEEDS[i:i+1024]))
            self.league.freeze(self.policy)
        p = self.policy
        results = dict(old=evaluate(p, restore(old), EVAL_SEEDS),
                       historical=evaluate(p, restore(self.league.history[1]), EVAL_SEEDS),
                       teacher=evaluate(p, Rule('teacher'), EVAL_SEEDS),
                       null=evaluate(p, restore(checkpoint(p)), EVAL_SEEDS),
                       shifted=evaluate(p, restore(old), EVAL_SEEDS, perturb=True))
        return dict(data_kind='synthetic', patch=None, schema=VERSION, training_means=means,
                    train_seed_sha256=digest(TRAIN_SEEDS), checkpoint_sha256=digest(json.loads(checkpoint(p))),
                    frozen_sha256=[digest(json.loads(x)) for x in self.league.history],
                    cue_accuracy=results['old']['cue_accuracy'], **results)


if __name__ == '__main__':
    print(json.dumps(Experiment().run(), indent=2, sort_keys=True))
