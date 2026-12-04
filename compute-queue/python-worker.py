"""Run the pinned TFT economy simulations in Python Data Analysis with NumPy."""

import hashlib
import json
from pathlib import Path

import numpy as np


ARMS = ("hold", "roll", "level_then_roll")
METRICS = ("hit", "copies", "gold", "interest", "level", "refreshes")
PAIRS = (("roll_vs_hold", 1, 0), ("level_vs_roll", 2, 1))
SUPPORTED = {
    "a62e53cb574501b6b219d3787916ca7fb7f972f8b37c7f42284760e33117bcf5",
    "761a31bdde097e771d8c736874c36d8310a61ef3fe3be800eb0d12a0923b51ea",
}


def rng_state(seed, scenario, trial):
    return (np.uint32(seed) ^ ((scenario.astype(np.uint32) + np.uint32(1)) * np.uint32(0x9e3779b1))
            ^ ((trial.astype(np.uint32) + np.uint32(2)) * np.uint32(0x85ebca77)))


def draw(state):
    state += np.uint32(0x6d2b79f5)
    value = (state ^ (state >> np.uint32(15))) * (state | np.uint32(1))
    value ^= value + (value ^ (value >> np.uint32(7))) * (value | np.uint32(61))
    return (value ^ (value >> np.uint32(14))).astype(np.float64) / 4294967296


def count_targets(available, others, state, odds, shop_size):
    hits = np.zeros_like(available)
    remaining = available.copy()
    other = others.copy()
    lower = odds[:, 0]
    upper = odds[:, 1]
    for _ in range(shop_size):
        roll = draw(state)
        copy = draw(state)
        pick = (roll >= lower) & (roll < upper) & (remaining > 0)
        found = pick & (copy * (remaining + other) < remaining)
        remaining -= found
        hits += found
        other -= pick & ~found
    return hits


def intervals(odds):
    result = np.zeros((len(odds), 6, 2))
    for level, row in enumerate(odds):
        if row is not None:
            edges = np.cumsum([0., *row])
            last = max(i for i, chance in enumerate(row) if chance > 0)
            edges[last + 1:] = 1.
            result[level, 1:] = np.column_stack((edges[:-1], edges[1:]))
    return result


def simulate(manifest, ids, draws):
    seed, profile = manifest["seed"], manifest["profile"]
    level = 5 + ids % 4
    tier = 1 + ids // 4 % 4
    need = 1 + ids // 16 % 3
    pressure = ids // 48 % 3
    xp_per_buy, xp_cost = profile["xpPerBuy"], profile["xpCost"]
    reserve, refresh, shop = profile["reserve"], profile["refreshCost"], profile["shopSize"]
    start_reserve = profile.get("scenarioReserve", reserve)
    odds = intervals(profile["odds"])
    state = rng_state(seed, ids, np.full(len(ids), -1, dtype=np.int64))
    xp = 1 + (draw(state) * 12).astype(np.int64)
    spend = ((xp + xp_per_buy - 1) // xp_per_buy) * xp_cost
    gold = np.maximum(30 + (draw(state) * 31).astype(np.int64), start_reserve + spend + need * tier)
    pool = np.asarray(profile["poolCopies"])[tier]
    available = pool - need
    contested = pressure == 1
    depleted = pressure == 2
    for mask, offset, scale in ((contested, need, 4), (depleted, np.zeros_like(need), need)):
        subset = state[mask]
        factor = scale if isinstance(scale, int) else scale[mask]
        available[mask] = offset[mask] + (draw(subset) * factor).astype(np.int64)
        state[mask] = subset
    others = ((np.asarray(profile["championsPerTier"])[tier] - 1) * pool *
              (0.7 + draw(state) * 0.3)).astype(np.int64)
    opening = count_targets(available, others, state, odds[level, tier], shop)
    opening = np.minimum(np.minimum(opening, need), (gold - reserve) // tier)

    n_trials = len(draws)
    states = rng_state(seed, np.repeat(ids, n_trials), np.tile(draws, len(ids)))
    target, remaining, other, price = (np.repeat(x, n_trials) for x in (need, available, others, tier))
    outcomes = []
    for arm in ARMS:
        bought = np.repeat(opening, n_trials)
        balance = np.repeat(gold - opening * tier, n_trials)
        player_level = np.repeat(level, n_trials)
        refreshes = np.zeros_like(bought)
        if arm == "level_then_roll":
            balance -= np.repeat(spend, n_trials)
            player_level += 1
        if arm != "hold":
            rng = states.copy()
            thresholds = odds[player_level, price]
            while True:
                indices = np.flatnonzero((bought < target) & (remaining > bought) &
                                         (balance >= reserve + refresh + price))
                if indices.size == 0:
                    break
                balance[indices] -= refresh
                refreshes[indices] += 1
                state = rng[indices]
                offers = count_targets(remaining[indices] - bought[indices], other[indices],
                                       state, thresholds[indices], shop)
                rng[indices] = state
                purchases = np.minimum(np.minimum(offers, target[indices] - bought[indices]),
                                       (balance[indices] - reserve) // price[indices])
                bought[indices] += purchases
                balance[indices] -= purchases * price[indices]
        outcomes.append((bought == target, bought, balance, np.minimum(balance // 10, 5), player_level, refreshes))

    labels = {"all": np.ones(len(ids), dtype=bool)}
    for prefix, numbers, names in (("pool", pressure, ("open", "contested", "depleted")),
                                   ("tier", tier - 1, range(1, 5)),
                                   ("level", level - 5, range(5, 9)), ("need", need - 1, range(1, 4))):
        for index, name in enumerate(names):
            labels[f"{prefix}:{name}"] = numbers == index
    groups = {}
    for key, mask in labels.items():
        if not mask.any():
            continue
        samples = np.repeat(mask, n_trials)
        groups[key] = {
            "scenarios": int(mask.sum()),
            "arms": {arm: {metric: int(value[samples].sum()) for metric, value in zip(METRICS, fields)}
                     for arm, fields in zip(ARMS, outcomes)},
            "pairedHit": {name: {"gain": int((outcomes[a][0] & ~outcomes[b][0] & samples).sum()),
                                 "loss": int((~outcomes[a][0] & outcomes[b][0] & samples).sum())}
                          for name, a, b in PAIRS},
        }
    return groups


def add_groups(totals, more):
    for key, group in more.items():
        if key not in totals:
            totals[key] = group
            continue
        target = totals[key]
        target["scenarios"] += group["scenarios"]
        for dimension in ("arms", "pairedHit"):
            for name, metrics in group[dimension].items():
                for metric, value in metrics.items():
                    target[dimension][name][metric] += value


def compute(manifest_path, start_shard, end_shard, output_path, block=500):
    """Return the exact integer summary for a shard range and write it to JSON."""
    raw = Path(manifest_path).read_bytes().rstrip(b"\n")
    manifest = json.loads(raw)
    if manifest["schema"] != "tft.economy-pilot.v1" or manifest["implementation"]["./run.js"] not in SUPPORTED:
        raise ValueError("manifest runner has not been checked against this worker")
    size = manifest["shardSize"]
    count = manifest["scenarios"]
    if not 0 <= start_shard < end_shard <= (count + size - 1) // size or block < 1:
        raise ValueError("invalid shard range or block")
    stop = min(end_shard * size, count)
    draws = np.arange(manifest["trials"], dtype=np.int64)
    totals = {}
    for begin in range(start_shard * size, stop, block):
        ids = np.arange(begin, min(begin + block, stop), dtype=np.int64)
        add_groups(totals, simulate(manifest, ids, draws))
    summary = {
        "schema": "tft.economy-shard-summary.v1", "fingerprint": hashlib.sha256(raw).hexdigest(),
        "from": start_shard, "to": end_shard, "groups": totals,
    }
    Path(output_path).write_text(json.dumps(summary, separators=(",", ":")) + "\n", encoding="utf8")
    return summary
