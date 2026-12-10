"""Distill the combined tool checkpoint onto economy, unit counts, and visible shop prices."""
import argparse
from collections import Counter
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

from combined_tool_student import combined
from tool_student import match, tools_for, train
from hud_policy import action_name, hud_input, pick, uses_shop_pairs

if __name__ == "__main__":  # M3: chi cai chan khi chay nhu script
    from tft_sim.equip_guard import install_equip_guard
    install_equip_guard()


class TrainingStopped(Exception):
    pass


def from_arena(o, shop_pairs=False, shared=False):
    return hud_input(o.gold, o.hp, o.level, o.xp, len(o.board), len(o.bench),
                     [s[1] if s else None for s in o.shop],
                     [s[0] if s else None for s in o.shop] if shop_pairs or shared else None, shared=shared)


def replay_vod(w, v):
    labels = Path(__file__).resolve().parents[2]/"manifests/evidence"
    events = json.loads((labels/"m1-teacher-robin-rich.json").read_text())["events"]
    cases = json.loads((labels/"m1-robin-action-windows.json").read_text())["cases"]
    vod = []
    for row in events:
        o = row["observation"]
        if (o.get("view_mode") != "self" or o.get("combat_phase") != "planning"
                or o.get("reroll_price") != 2 or o.get("board_capacity") != o.get("level")
                or len(o.get("shop", [])) != 5 or not all(o["shop"])):
            continue
        x, legal = hud_input(o["gold"], o["hp"], o["level"], int(o["xp"].split("/")[0]),
                             o["board_unit_count"], o["bench_count"], [s[1] for s in o["shop"]],
                             [s[0] for s in o["shop"]] if uses_shop_pairs(w) else None, shared=w.shape[0] == 14)
        candidates = [c for c in cases if c["seq"] == row["seq"]
                      and c.get("before", o).get("t_sec") == o["t_sec"]]
        vod.append(dict(second=o["t_sec"], proposal=action_name(pick(w, v, x, legal)),
                        observed=[c["action"] for c in candidates]))
    return vod


def train_shared(rows, check_stop=lambda: None):
    inputs = np.asarray([row[0] for row in rows])
    labels = np.asarray([row[2] for row in rows])
    mask = np.zeros((len(rows), 26), dtype=bool)
    for i, (_, legal, _) in enumerate(rows):
        mask[i, legal] = True
    rng = np.random.default_rng(19)
    w = rng.normal(0, .15, (inputs.shape[-1], 32))
    v = rng.normal(0, .15, (32, 26))
    for _ in range(20):
        check_stop()
        for ids in np.array_split(rng.permutation(len(rows)), max(1, len(rows)//64)):
            batch = inputs[ids]
            hidden = np.tanh(batch @ w)
            scores = hidden[:, 0] @ v
            scores[:, 3:8] = hidden[:, 1:] @ v[:, 3]
            scores[~mask[ids]] = -np.inf
            prob = np.exp(scores - scores.max(axis=1, keepdims=True))
            prob /= prob.sum(axis=1, keepdims=True)
            prob[np.arange(len(ids)), labels[ids]] -= 1
            prob /= len(ids)
            # Route all five purchase gradients through the same output column.
            gradient = np.zeros((len(ids), 6, 26))
            gradient[:, 0] = prob
            gradient[:, 0, 3:8] = 0
            gradient[:, 1:, 3] = prob[:, 3:8]
            flat = gradient.reshape(-1, 26)
            dh = (flat @ v.T) * (1 - hidden.reshape(-1, 32)**2)
            v -= .25 * (hidden.reshape(-1, 32).T @ flat)
            w -= .25 * (batch.reshape(-1, w.shape[0]).T @ dh)
    return w, v


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("teacher", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--shop-pairs", action="store_true", help="include pairwise shop identity matches")
    parser.add_argument("--shared-offers", action="store_true", help="tie the five shop scorers")
    parser.add_argument("--stop-file", type=Path, help="request a graceful stop when this file exists")
    parser.add_argument("--progress", action="store_true", help="report training stages on stderr")
    args = parser.parse_args()

    def check_stop():
        if args.stop_file is not None and args.stop_file.is_file():
            raise TrainingStopped

    check_stop()
    def progress(message):
        if args.progress:
            print(message, file=sys.stderr, flush=True)

    if args.shared_offers and args.shop_pairs:
        parser.error("Choose one shop representation")
    fit = (lambda rows: train_shared(rows, check_stop)) if args.shared_offers else lambda rows: train(rows, [], [])
    args.output.mkdir(parents=True, exist_ok=True)
    with np.load(args.teacher, allow_pickle=False) as model:
        bw, bv, skill = (model[k] for k in ("w", "v", "skill"))
    def collect(seeds, rollout=None):
        rows = []
        skipped = 0
        def teacher(o, base):
            nonlocal skipped
            check_stop()
            tool = combined(o, base, skill)
            a = next(a for a, c in tools_for(o).items() if c == tool)
            x, legal = from_arena(o, args.shop_pairs, args.shared_offers)
            if a in legal:
                rows.append((x, legal, a))
            else:
                skipped += 1
            if rollout is None:
                return tool
            return tools_for(o)[pick(*rollout, x, legal)]
        games = [match(seed, bw, bv, True, select_tool=teacher) for seed in seeds]
        return rows, games, skipped
    progress('Generating training samples in the simulator')
    train_rows, _, train_skipped = collect(range(954000, 954024))
    test_rows, reference, test_skipped = collect(range(954100, 954108))
    progress(f'Fitting first checkpoint on {len(train_rows)} samples')
    w, v = fit(train_rows)
    checkpoint = args.output/"hud-student.npz"
    np.savez(checkpoint, w=w, v=v)
    with np.load(checkpoint, allow_pickle=False) as saved:
        w, v = saved["w"], saved["v"]
    confusion = Counter((action_name(a), action_name(pick(w, v, x, legal))) for x, legal, a in test_rows)
    def student(o, _base):
        check_stop()
        x, legal = from_arena(o, args.shop_pairs, args.shared_offers)
        return tools_for(o)[pick(w, v, x, legal)]
    games = [match(seed, bw, bv, True, select_tool=student) for seed in range(954100, 954108)]
    vod = replay_vod(w, v)
    report = dict(shared_offers=args.shared_offers, shop_pairs=args.shop_pairs, teacher_sha256=hashlib.sha256(args.teacher.read_bytes()).hexdigest(),
                  train_rows=len(train_rows), train_seeds=[954000,954023], train_skipped=train_skipped,
                  test_rows=len(test_rows), test_seeds=[954100,954107], test_skipped=test_skipped,
                  agreement=sum(n for (a,b),n in confusion.items() if a == b),
                  confusion=[dict(label=a,pick=b,n=n) for (a,b),n in sorted(confusion.items())],
                  reference=[g["placement"] for g in reference], student=[g["placement"] for g in games],
                  games=games, vod=vod)
    # Relabel states reached by the student's own errors before a fresh paired evaluation.
    first_weights = w, v
    aggregated = list(train_rows)
    for iteration in range(3):
        progress(f'Aggregating student rollouts {iteration + 1}/3')
        first_seed = 955000 + iteration * 8
        visited, _, skipped = collect(range(first_seed, first_seed+8), rollout=(w, v))
        aggregated.extend(visited)
        w, v = fit(aggregated)
        report.setdefault("aggregation", []).append(dict(first_seed=first_seed, rows=len(visited), skipped=skipped))
    np.savez(args.output/"hud-student-aggregated.npz", w=w, v=v)
    progress('Evaluating on eight held-out simulation lobbies')
    final_seeds = range(956000,956008)
    final_rows, control, _ = collect(final_seeds)
    report["fresh_eval"] = dict(seeds=list(final_seeds), teacher=[g["placement"] for g in control])
    for arm, weights in (("first",first_weights), ("aggregated",(w,v))):
        aw, av = weights
        def evaluate(o, _base):
            check_stop()
            x, legal = from_arena(o, args.shop_pairs, args.shared_offers)
            return tools_for(o)[pick(aw, av, x, legal)]
        evaluated = [match(seed,bw,bv,True,select_tool=evaluate) for seed in final_seeds]
        report["fresh_eval"][arm] = dict(vod=replay_vod(aw, av), placements=[g["placement"] for g in evaluated],
                                         agreement=sum(pick(aw,av,x,legal)==a for x,legal,a in final_rows),
                                         total=len(final_rows))
    (args.output/"report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ("confusion","games")}))


if __name__ == "__main__":
    try:
        main()
    except TrainingStopped:
        print("Training stopped by operator", file=sys.stderr)
