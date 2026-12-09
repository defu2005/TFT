"""Distill the combined tool checkpoint onto economy, unit counts, and visible shop prices."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np

from combined_tool_student import combined
from tool_student import match, tools_for, train


def hud_input(gold, hp, level, xp, board, bench, prices):
    x = [1, gold/50, hp/100, level/10, xp/60, board/10, bench/9, (level-board)/10,
         min(gold//10, 5)/5, float(gold >= 14)]
    x.extend(0 if p is None else p/5 for p in prices)
    legal = [0]
    if gold >= 2:
        legal.append(1)
    if gold >= 4 and level < 10:
        legal.append(2)
    if bench < 9:
        legal.extend(3+i for i, p in enumerate(prices) if p is not None and p <= gold)
    if board < level:
        legal.extend(range(17, 17+bench))
    return x, legal


def from_arena(o):
    return hud_input(o.gold, o.hp, o.level, o.xp, len(o.board), len(o.bench),
                     [s[1] if s else None for s in o.shop])


def pick(w, v, x, legal):
    scores = np.tanh(np.asarray(x) @ w) @ v
    return max(legal, key=lambda a: scores[a])


def action_name(a):
    if a < 3:
        return ("hold", "roll", "level")[a]
    return f"buy_{a-2}" if a < 8 else f"field_{a-16}"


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
                             o["board_unit_count"], o["bench_count"], [s[1] for s in o["shop"]])
        candidates = [c for c in cases if c["seq"] == row["seq"]
                      and c.get("before", o).get("t_sec") == o["t_sec"]]
        vod.append(dict(second=o["t_sec"], proposal=action_name(pick(w, v, x, legal)),
                        observed=[c["action"] for c in candidates]))
    return vod


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("teacher", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with np.load(args.teacher, allow_pickle=False) as model:
        bw, bv, skill = (model[k] for k in ("w", "v", "skill"))
    def collect(seeds, rollout=None):
        rows = []
        skipped = 0
        def teacher(o, base):
            nonlocal skipped
            tool = combined(o, base, skill)
            a = next(a for a, c in tools_for(o).items() if c == tool)
            x, legal = from_arena(o)
            if a in legal:
                rows.append((x, legal, a))
            else:
                skipped += 1
            if rollout is None:
                return tool
            return tools_for(o)[pick(*rollout, x, legal)]
        games = [match(seed, bw, bv, True, select_tool=teacher) for seed in seeds]
        return rows, games, skipped
    train_rows, _, train_skipped = collect(range(954000, 954024))
    test_rows, reference, test_skipped = collect(range(954100, 954108))
    w, v = train(train_rows, [], [])
    checkpoint = args.output/"hud-student.npz"
    np.savez(checkpoint, w=w, v=v)
    with np.load(checkpoint, allow_pickle=False) as saved:
        w, v = saved["w"], saved["v"]
    confusion = Counter((action_name(a), action_name(pick(w, v, x, legal))) for x, legal, a in test_rows)
    def student(o, _base):
        x, legal = from_arena(o)
        return tools_for(o)[pick(w, v, x, legal)]
    games = [match(seed, bw, bv, True, select_tool=student) for seed in range(954100, 954108)]
    vod = replay_vod(w, v)
    report = dict(teacher_sha256=hashlib.sha256(args.teacher.read_bytes()).hexdigest(),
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
        first_seed = 955000 + iteration * 8
        visited, _, skipped = collect(range(first_seed, first_seed+8), rollout=(w, v))
        aggregated.extend(visited)
        w, v = train(aggregated, [], [])
        report.setdefault("aggregation", []).append(dict(first_seed=first_seed, rows=len(visited), skipped=skipped))
    np.savez(args.output/"hud-student-aggregated.npz", w=w, v=v)
    final_seeds = range(956000,956008)
    final_rows, control, _ = collect(final_seeds)
    report["fresh_eval"] = dict(seeds=list(final_seeds), teacher=[g["placement"] for g in control])
    for arm, weights in (("first",first_weights), ("aggregated",(w,v))):
        aw, av = weights
        def evaluate(o, _base):
            x, legal = from_arena(o)
            return tools_for(o)[pick(aw, av, x, legal)]
        evaluated = [match(seed,bw,bv,True,select_tool=evaluate) for seed in final_seeds]
        report["fresh_eval"][arm] = dict(vod=replay_vod(aw, av), placements=[g["placement"] for g in evaluated],
                                         agreement=sum(pick(aw,av,x,legal)==a for x,legal,a in final_rows),
                                         total=len(final_rows))
    (args.output/"report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ("confusion","games")}))


if __name__ == "__main__":
    main()
