"""Matched synthetic macro distillation pilot. Run with pinned TFT_GOAT on PYTHONPATH."""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from random import Random

import numpy as np
import tft_goat

from local_arena_pilot import new_env, revision
from tft_sim.public_policy import play_public, random_public, tempo_public
from tft_sim.tftgoat import bootstrap_ci

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/swarm-factory"))
from web_gateway_client import complete
if __name__ == "__main__":  # chi cai khi chay thanh script; import khong cai chan cho ca tien trinh
    from tft_sim.equip_guard import install_equip_guard  # chan EQUIP vo tac dung (M3)
    install_equip_guard()

OUT = ROOT / "tft-sim/results/fixed"
CACHE = OUT / "m1-distill-teacher.json"
ACTIONS = ["hold", "roll", "xp"]
FIELDS = ["round", "gold", "level", "hp", "streak", "board", "bench"]


def state(o):
    return [o.round_index, o.gold, o.level, o.hp, o.streak, len(o.board), len(o.bench)]


def features(row):
    now, prev = row["now"], row["previous_round"]
    return np.array([*now, now[1]-prev[1], now[3]-prev[3], 1.0]) / [40, 50, 10, 100, 10, 10, 9, 30, 30, 1]


def macro_policy(choose, *, teacher_context=False):
    def policy(o, legal, memory, rng):
        now = state(o)
        if memory.get("round") != now[0]:
            if teacher_context:
                memory.setdefault("round_starts", []).append(now)
            memory["prev"] = memory.get("start", now)
            memory["round"], memory["start"] = now[0], now
        baseline = tempo_public(o, legal, memory, rng)
        # One learned economy decision per round, after filling the board if possible.
        if baseline not in (0, 1, 2) or 1 not in legal or memory.get("done") == now[0]:
            return baseline
        memory["done"] = now[0]
        row = dict(now=now, previous_round=memory["prev"], legal=[a for a in range(3) if a in legal])
        if teacher_context:
            row["round_starts"] = list(memory["round_starts"])
            row["shop"], row["board_units"], row["bench_units"] = o.shop, o.board, o.bench
        return choose(row, baseline)
    return policy


def lobby(seed, policy, opponent):
    game, rejects = play_public(new_env(), seed, policy, opponent, policy_seed=31)
    if not game.completed or sorted(game.placements_a + game.placements_b) != list(range(1, 9)) or any(game.illegal.values()):
        raise RuntimeError(f"invalid lobby {seed}")
    return game.placements_a, len(rejects)


def collect(seeds=range(745000, 745004), *, samples=6, teacher_context=False):
    rows = []
    for seed in seeds:
        pool = []
        def record(row, action):
            pool.append(dict(row, demo=action))
            return action
        lobby(seed, macro_policy(record, teacher_context=teacher_context), random_public)
        rows.extend(Random(seed).sample(pool, min(samples, len(pool))))
    return rows


def labels(rows, *, cache_dir=None, offline=False):
    queries = [dict(id=i, **{k:v for k,v in row.items() if k != "demo"}) for i,row in enumerate(rows)]
    prompt = ("Act as TFT macro Teacher on synthetic eight-seat games. Rank each legal action for expected placement. "
              "0=end planning, 1=pay 2 to reroll, 2=pay 4 for XP. Other actions use a fixed tempo script. "
              "Each example independent. now and previous_round are ordered " + str(FIELDS) +
              ". Return only a JSON array of objects with id, rank (all legal integer IDs best first), "
              "and cue (one short observable factor). Examples: " + json.dumps(queries))
    if cache_dir is not None:
        prompt = ("Synthetic macro Teacher v2. round_starts lists public snapshots in chronological "
                  "order through the decision. Shop slots are (unit, price); board_units and bench_units "
                  "are (unit, star, equipped count, item ids). Use only supplied evidence. " + prompt)
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    path = CACHE if cache_dir is None else cache_dir / (digest + ".json")
    hit = path.exists()
    if hit:
        cached = json.loads(path.read_text(encoding="utf8"))
        if cached["prompt_sha256"] != digest or cached["verified_mode"] != "extra_high":
            raise ValueError("Teacher cache does not match the experiment")
    else:
        if offline:
            raise ValueError(f"Missing offline Teacher batch {digest}")
        start = perf_counter()
        reply = complete(prompt, thinking_mode="extra_high", timeout_s=300)
        applied = reply["applied"]
        if not (reply["ok"] and applied.get("thinking_mode") == "extra_high" and applied.get("requested_verified")
                and applied.get("thinking_verified") and not applied.get("thinking_fallback")):
            raise ValueError("Unverified Teacher mode")
        raw = reply["text"]
        # Gateway may include Markdown or a code-block language label.
        first, last = raw.find("["), raw.rfind("]")
        if first < 0 or last <= first:
            raise ValueError(f"Teacher returned no array: {raw[:200]!r}")
        raw = raw[first:last+1]
        cached = dict(prompt_sha256=digest, verified_mode="extra_high", teacher_seconds=perf_counter()-start,
                      answers=json.loads(raw))
    for answer in cached["answers"]:
        if (type(answer["id"]) is not int or not isinstance(answer["rank"], list)
                or any(type(a) is not int for a in answer["rank"])
                or not isinstance(answer.get("cue"), str) or not answer["cue"].strip()):
            raise ValueError("Invalid Teacher answer")
    by_id = {v["id"]:v["rank"] for v in cached["answers"]}
    if len(cached["answers"]) != len(rows) or set(by_id) != set(range(len(rows))):
        raise ValueError("Invalid answer IDs")
    for i,row in enumerate(rows):
        if sorted(by_id[i]) != row["legal"]:
            raise ValueError(f"Invalid ranking at {i}")
    if not hit:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False) as out:
            json.dump(cached, out, indent=2)
        try:
            os.link(out.name, path)
        except FileExistsError:
            # A concurrent run published its verified result for this exact prompt first.
            return labels(rows, cache_dir=cache_dir, offline=True)
        finally:
            Path(out.name).unlink(missing_ok=True)
    return by_id, dict(cached, cache_hit=hit)


def train(rows, ranks, teacher_weight):
    x = np.stack([features(row) for row in rows])
    y = np.eye(3)[[r["demo"] for r in rows]]
    mask = np.zeros_like(y, dtype=bool)
    for i, row in enumerate(rows):
        mask[i,row["legal"]] = True
        if teacher_weight:
            order = ranks[i]
            weights = np.arange(len(order), 0, -1, dtype=float)
            y[i] *= 1 - teacher_weight
            y[i,order] += teacher_weight * weights / weights.sum()
    gen = np.random.default_rng(31)
    w = gen.normal(0,.2,(x.shape[1],12))
    v = gen.normal(0,.2,(12,3))
    checkpoints = {}
    start = perf_counter()
    for step in range(65):
        if step in (0,4,16,64):
            checkpoints[step] = (w.copy(), v.copy(), perf_counter()-start)
        if step == 64:
            break
        h = np.tanh(x @ w)
        logits = np.where(mask, h @ v, -np.inf)
        p = np.exp(logits-logits.max(axis=1, keepdims=True))
        err = (p/p.sum(axis=1,keepdims=True)-y)/len(y)
        dw = x.T @ ((err @ v.T)*(1-h*h))
        v -= .4*(h.T @ err)
        w -= .4*dw
    return checkpoints


def evaluate(weights,seeds):
    w,v,seconds = weights
    def choose(row, baseline):
        scores = np.tanh(features(row) @ w) @ v
        return max(row["legal"], key=lambda a:scores[a])
    games = [lobby(seed, macro_policy(choose), tempo_public) for seed in seeds]
    places = np.array([p for p,_ in games])
    return dict(train_seconds=seconds, mean=float(places.mean()), top4=float((places<=4).mean()),
                bottom2=float((places>=7).mean()), lobby_means=places.mean(axis=1).tolist(),
                rejects=sum(n for _,n in games))


def compare_teacher_weights(rows, ranks, pin):
    seeds = range(748000, 748024)
    report = dict(engine=pin, evidence="synthetic", seeds=list(seeds), updates=64,
                  teacher_cache_sha256=hashlib.sha256(CACHE.read_bytes()).hexdigest())
    for name, weight in (("A", 0), ("B", 0.5), ("C", 1)):
        checkpoints = train(rows, ranks, weight)
        agreement = {}
        for step, (w, v, _) in checkpoints.items():
            hits = 0
            for i, row in enumerate(rows):
                scores = np.tanh(features(row) @ w) @ v
                pick = max(row["legal"], key=lambda a: scores[a])
                hits += pick == ranks[i][0]
            agreement[step] = hits
        report[name] = dict(teacher_weight=weight, train_top1_hits=agreement,
                            train_count=len(rows), final=evaluate(checkpoints[64], seeds))
    for ref in ("A", "B"):
        delta = np.subtract(report["C"]["final"]["lobby_means"], report[ref]["final"]["lobby_means"])
        report["C_minus_"+ref] = dict(mean=float(delta.mean()), ci95=bootstrap_ci(delta))
    (OUT/"m1-distill-direct.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")


def main():
    pin = revision(Path(tft_goat.__file__).parent)
    if pin != "d5358e9402569f745bea81b61c5aed0500c57d66":
        raise ValueError("Unexpected engine revision")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direct-teacher", action="store_true")
    args = parser.parse_args()
    rows = collect()
    ranks,cache = labels(rows)
    if args.direct_teacher:
        return compare_teacher_weights(rows, ranks, pin)
    report = dict(engine=pin, evidence="synthetic", teacher_seconds=cache["teacher_seconds"],
                  rows=rows, teacher_top1_differs=sum(ranks[i][0]!=r["demo"] for i,r in enumerate(rows)))
    for name in ("A","B"):
        checkpoints = train(rows,ranks,0.5 if name == "B" else 0)
        curve = {k:evaluate(weights,range(746000,746008)) for k,weights in checkpoints.items()}
        report[name] = dict(curve=curve, first_target=next((k for k,v in curve.items() if v["mean"]<=4.5),None),
                            final=evaluate(checkpoints[64],range(747000,747024)))
    delta = np.subtract(report["B"]["final"]["lobby_means"],report["A"]["final"]["lobby_means"])
    report["paired_B_minus_A"] = dict(mean=float(delta.mean()), ci95=bootstrap_ci(delta))
    (OUT/"m1-distill-pilot.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(report["paired_B_minus_A"])


if __name__ == "__main__":
    main()
