"""Bound the frozen checkpoint's choices on full-board, partially labeled VOD frames."""
import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np


def possible_actions(o, model):
    if (o.get("view_mode") != "self" or o.get("combat_phase") != "planning"
            or o.get("board_unit_count") != o["level"] or o.get("board_capacity") != o["level"]
            or o.get("reroll_price") != 2 or not 0 <= o.get("bench_count", 9) < 9
            or len(o.get("shop", [])) != 5 or not all(o["shop"])):
        return None
    gold, level, hp, bench = (o[k] for k in ("gold", "level", "hp", "bench_count"))
    xp = int(o["xp"].split("/")[0])
    low = [1, gold/50, hp/100, level/10, 0, bench/9]
    high = low.copy()
    for _, price in o["shop"]:
        low.extend([price/5, 0])
        high.extend([price/5, (level+bench)/9])
    for slot in range(9):
        low.extend([1/3 if slot < bench else 0, 0])
        high.extend([4/3 if slot < bench else 0, 1 if slot < bench else 0])
    econ = [float(gold >= 14), min(gold//10, 5)/5, 0, float(bench > 0), xp/60]
    low, high = np.array(low+econ), np.array(high+econ)
    w, v = model["w"], model["v"]
    pos, neg = np.maximum(w, 0), np.minimum(w, 0)
    hlo, hhi = np.tanh(low@pos + high@neg), np.tanh(high@pos + low@neg)
    legal = [0] + ([1] if gold >= 2 else []) + ([2] if gold >= 4 and level < 10 else [])
    legal += [3+i for i, (_, price) in enumerate(o["shop"]) if price <= gold]
    def could_beat(a, b):
        diff = v[:, a] - v[:, b]
        return hhi@np.maximum(diff, 0) + hlo@np.minimum(diff, 0) >= -1e-9
    possible = {a for a in legal if all(could_beat(a, b) for b in legal)}

    # The optional skill sees exact pairs. Enumerate all visible pair identities,
    # including patterns impossible on this board, to retain a conservative bound.
    names = sorted({name for name, _ in o["shop"]})
    skill = model["skill"].reshape(5, 5)
    for flags in product((False, True), repeat=len(names)):
        pairs = {name for name, flag in zip(names, flags) if flag}
        if not (hp <= 31 and gold >= 6 or any(o["shop"][a-3][0] in pairs for a in legal if a >= 3)):
            continue
        def skill_score(a):
            group = {0: 0, 1: 2, 2: 1}.get(a, 3)
            pair = a >= 3 and o["shop"][a-3][0] in pairs
            return np.array([1, hp/100, gold/40, float(pair), 1]) @ skill[group]
        scores = [skill_score(a) for a in legal]
        possible.update(a for a, score in zip(legal, scores) if score >= max(scores)-1e-9)
    return sorted(possible)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path)
    parser.add_argument("checkpoint", type=Path)
    args = parser.parse_args()
    with np.load(args.checkpoint, allow_pickle=False) as model:
        for event in json.loads(args.labels.read_text())["events"]:
            obs = event["observation"]
            actions = possible_actions(obs, model)
            if actions is not None:
                print(json.dumps(dict(second=obs["t_sec"], possible=actions)))
