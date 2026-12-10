"""Distill a GPT Extra High macro policy; publish the completed run as one directory."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import tft_goat
import tft_goat.env.actions
import tft_goat.env.shop
import tft_goat.env.state
import distill_macro_pilot

from distill_macro_pilot import collect, evaluate, features, labels, revision, train
if __name__ == "__main__":  # chi cai khi chay thanh script; import khong cai chan cho ca tien trinh
    from tft_sim.equip_guard import install_equip_guard  # chan EQUIP vo tac dung (M3)
    install_equip_guard()


def dataset(seeds, samples, cache, offline):
    rows, targets, batches = [], {}, []
    for seed in seeds:
        batch = collect([seed], samples=samples, teacher_context=True)
        if not batch:
            raise ValueError(f"No public macro decisions in training source {seed}")
        ranks, receipt = labels(batch, cache_dir=cache, offline=offline)
        batches.append(dict(seed=seed, count=len(batch), prompt_sha256=receipt["prompt_sha256"],
                            cache_hit=receipt["cache_hit"], verified_mode=receipt["verified_mode"]))
        targets.update({len(rows)+i: rank for i, rank in ranks.items()})
        rows.extend(batch)
    return rows, targets, batches


def hits(rows, ranks, w, v):
    count = 0
    for i, row in enumerate(rows):
        scores = np.tanh(features(row) @ w) @ v
        count += max(row["legal"], key=lambda action: scores[action]) == ranks[i][0]
    return count


def run(args):
    pin = revision(Path(tft_goat.__file__).parent)
    if pin != "d5358e9402569f745bea81b61c5aed0500c57d66":
        raise ValueError("Unexpected simulator revision")
    if args.output.exists():
        raise ValueError("Choose a new run directory")
    if args.output.resolve() == args.cache.resolve() or args.output.resolve() in args.cache.resolve().parents:
        raise ValueError("Keep shared cache outside the result directory")
    if min(args.train_lobbies, args.validation_lobbies, args.arena_lobbies, args.samples) < 1 or args.seed < 0:
        raise ValueError("Need nonnegative seed and positive dataset sizes")
    start = args.seed
    tr = range(start, start+args.train_lobbies)
    val = range(tr.stop, tr.stop+args.validation_lobbies)
    arena = range(val.stop, val.stop+args.arena_lobbies)
    rows, ranks, train_batches = dataset(tr, args.samples, args.cache, args.offline)
    validation, answers, val_batches = dataset(val, args.samples, args.cache, args.offline)
    sources = [Path(__file__), Path(distill_macro_pilot.__file__), Path(tft_goat.env.actions.__file__),
               Path(tft_goat.env.shop.__file__), Path(tft_goat.env.state.__file__)]
    report = dict(source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                  schema="macro-distillation-v1", evidence="synthetic", engine=pin,
                  project_revision=revision(Path(__file__).parent), train=train_batches,
                  validation=val_batches, arena_seeds=list(arena), students={})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        work = Path(tmp) / "run"
        work.mkdir()
        (work/"examples.json").write_text(json.dumps(dict(train=rows, validation=validation, train_ranks=ranks, validation_ranks=answers),
                                                     ensure_ascii=False), encoding="utf8")
        for arm, teacher_weight in (("demo",0), ("mixed",0.5), ("teacher",1)):
            curve = train(rows, ranks, teacher_weight)
            w,v,seconds = curve[64]
            checkpoint = work/(arm+".npz")
            np.savez(checkpoint, w=w, v=v)
            with np.load(checkpoint, allow_pickle=False) as saved:
                strength = evaluate((saved["w"], saved["v"], seconds), arena)
            report["students"][arm] = dict(teacher_weight=teacher_weight,
                validation_hits={step:hits(validation, answers, weights[0], weights[1])
                                 for step,weights in curve.items()},
                validation_n=len(validation), arena=strength,
                checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest())
        (work/"report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
        work.rename(args.output)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--seed", type=int, default=831900)
    p.add_argument("--train-lobbies", type=int, default=4)
    p.add_argument("--validation-lobbies", type=int, default=2)
    p.add_argument("--arena-lobbies", type=int, default=8)
    p.add_argument("--samples", type=int, default=6)
    result = run(p.parse_args())
    print({arm:r["arena"]["mean"] for arm,r in result["students"].items()})
