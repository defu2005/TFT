"""Time a pinned HUD checkpoint on synthetic frames. No capture, input, network or replay."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, replace
from decimal import Decimal
import json
from pathlib import Path
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tft-sim/scripts"))
from repro_hud_student import (canonical_json_sha256, load_and_verify_checkpoint,
                               render_synthetic_robin_frame, sha256_text_lf)
from propose_hud_image import frame_proposal
from hud_policy import action_name, hud_input
from replay_hud_purchase import prepare_shop_action
from teacher_replay_offline import HudTimes, Observation, Response, compare, summarize

SHA = "b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa"
PROFILE = ROOT / "packages/hud-ocr/profiles/set19-1080p.json"
OFFERS = tuple(zip("abcde", (1, 1, 2, 3, 4)))
EMPTY = (None,) * 5
TTL = 1.0


@dataclass(frozen=True)
class Screen:
    """Closed, invented fixture. The economy is supplied, not OCR'd from the rendered bars."""
    gold: int = 2
    level: int = 4
    hp: int = 80
    offers: tuple = OFFERS
    bench: tuple = (0, 1)
    phase: str = "chuan_bi"
    home: bool | None = True
    detected: bool = True

    def hud(self):
        cards = [dict(id=c[0], price=c[1]) if c else dict(kind="empty") for c in self.offers]
        return dict(set=19, resolution=[1920, 1080], hudDetected=self.detected,
                    gold=self.gold, level=self.level, hp=self.hp,
                    xp=dict(current=2, needed=10), shopSlots=cards, rerollPrice=2, xpPrice=4)

    def render(self):
        return render_synthetic_robin_frame(self.level, list(self.bench))

    def observation(self, t):
        if not self.detected:
            return Observation(t, self.phase, self.home, None, None)
        _, legal = hud_input(self.gold, self.hp, self.level, 2, self.level, len(self.bench),
                             [c[1] if c else None for c in self.offers],
                             [c[0] if c else None for c in self.offers], shared=True, roll_cost=2)
        tokens = tuple(f"{c[0]}:{c[1]}" if c else "empty" for c in self.offers)
        return Observation(t, self.phase, self.home, tokens,
                           tuple(map(action_name, legal)), self.gold, self.level)


def scenarios():
    shop = Screen()
    xp = Screen(gold=24, offers=EMPTY)
    swap = replace(shop, offers=(("z", 1), *OFFERS[1:]))
    # Four observations after the cut. The fourth is exactly at expiry.
    def run(start, first=None, rest=None):
        return (start, first or start, *((rest or start,) * 3))

    return {
        "buy": run(shop),
        "xp_batch": run(xp),
        "reroll": run(replace(xp, level=10, hp=5)),
        "hold": run(Screen(gold=0)),
        "abstain": run(Screen(detected=False)),
        "shop_swap_then_back": run(shop, swap),
        "price_only": run(shop, replace(shop, offers=(("a", 2), *OFFERS[1:]))),
        "lost_view_then_back": run(shop, replace(shop, home=None)),
        "combat": run(shop, replace(shop, phase="giao_tranh")),
        "no_longer_affordable": run(shop, replace(shop, gold=0)),
        "gold_changed_still_legal": run(shop, replace(shop, gold=3)),
        "bench_moved": run(shop, replace(shop, bench=(0, 2))),
        "swap_at_half_second": run(shop, shop, swap),
    }


def teacher_stub(history):
    """Fixed 450 ms, first affordable purchase or hold. No model, simulated cache unknown."""
    legal = history[-1].legal
    action = next((a for a in legal if a.startswith("buy_")), "hold") if legal else None
    return Response(action, 0.45)


def trial(screens, weights, boxes, *, infer=frame_proposal, clock=perf_counter_ns, hud_times=None):
    start = screens[0]
    frame, before = start.render(), start.hud()
    first = {}

    def student(history):
        if history[-1] != start.observation(0):
            raise ValueError("fixture and decision cut disagree")
        tick = clock()
        proposal = infer(frame, before, weights, plan_xp_batch=True)
        elapsed = clock() - tick
        first.update(proposal)
        return Response(proposal.get("proposal"), elapsed / 1e9)

    future = {i / 4: s for i, s in enumerate(screens[1:], 1)}
    if hud_times is None:
        hud_times = tuple(HudTimes.instant(t) for t in (0, *future))
    pair = compare([start.observation(0)], [s.observation(t) for t, s in future.items()],
                   decision_s=0, ttl_s=TTL, checkpoint=student, teacher=teacher_stub,
                   hud_times=hud_times)
    result = pair.checkpoint
    if result.reason != "would_execute":
        return pair, {"status": result.reason}
    # Only the checkpoint goes through the second, stricter shop planner. A synthetic
    # observation at a distinct timestamp may render identical pixels. Never dispatch.
    if not result.checked_at_s:
        return pair, {"status": "no_fresh_frame"}
    fresh = future[result.checked_at_s]
    image, hud = fresh.render(), fresh.hud()
    tick = clock()
    second = infer(image, hud, weights, plan_xp_batch=True)
    plan = prepare_shop_action(first, second, before, hud, boxes, independent_capture=True)
    elapsed = clock() - tick
    record = dict(status=plan.get("reason", plan["status"]), recheck_ns=elapsed)
    if plan["status"] == "planned":
        gesture = plan["gesture"]
        if gesture["executed"] is not False:
            raise RuntimeError("expected a dry plan")
        finish = Decimal(str(result.hud_ready_s)) + Decimal(elapsed) / 1_000_000_000
        next_frame = next((t for t in future if t > result.checked_at_s), TTL)
        if finish >= Decimal(str(TTL)):
            record["status"] = "recheck_expired"
        elif finish >= Decimal(str(next_frame)):
            record["status"] = "recheck_superseded"
        else:
            record.update(target=gesture["target"], repeats=gesture.get("repeats", 1))
    return pair, record


def latency_ms(ns):
    values = sorted(ns)
    if not values:
        return dict(n=0, p50_ms=None, p95_ms=None)
    return dict(n=len(values), **{f"p{p}_ms": values[(len(values)*p + 99)//100 - 1] / 1e6
                                  for p in (50, 95)})


def benchmark(path, rounds):
    if rounds < 1:
        raise ValueError("rounds must be positive")
    weights, _ = load_and_verify_checkpoint(path, expected_sha256=SHA,
                                            expected_shapes={"w": [14, 32], "v": [32, 26]})
    boxes = json.loads(PROFILE.read_text(encoding="utf-8"))["shop"]
    cases = scenarios()
    trial(cases["buy"], weights, boxes)  # one warm-up pair, excluded
    rows, pairs = [], []
    for i in range(rounds):
        for name, frames in cases.items():
            pair, plan = trial(frames, weights, boxes)
            pairs.append(pair)
            rows.append(dict(case=name, iteration=i, **asdict(pair), student_shop_check=plan))
    proposals = (round(p.checkpoint.response.latency_s * 1e9) for p in pairs
                 if p.checkpoint.response.action is not None)
    checks = (r["student_shop_check"]["recheck_ns"] for r in rows
              if "recheck_ns" in r["student_shop_check"])
    return dict(schema="tft.synthetic.hud.timing.v1", sha256=SHA,
                student_non_abstain=latency_ms(proposals), student_recheck=latency_ms(checks),
                fixture_sha256=canonical_json_sha256({k: list(map(asdict, v)) for k, v in cases.items()}),
                profile_sha256_lf=sha256_text_lf(PROFILE),
                clock="perf_counter_ns, warm frame_proposal only, no rendering, capture or OCR",
                timeline="synthetic 250 ms observations, instant HUD, 1 s exclusive TTL",
                teacher_kind="fixed 450 ms stub, no cache measurement or quality inference",
                external_calls=0, dispatched=0, rounds=rounds, paired_timing=summarize(pairs),
                student_shop_checks=dict(Counter(r["student_shop_check"]["status"] for r in rows)),
                trials=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--checkpoint", required=True, type=Path)
    cli.add_argument("--rounds", type=int, default=5)
    cli.add_argument("--report", type=Path, required=True)
    args = cli.parse_args()
    report = benchmark(args.checkpoint, args.rounds)
    with args.report.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in report.items() if k != "trials"}, indent=2))
