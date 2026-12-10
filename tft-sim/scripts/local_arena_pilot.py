"""Measure a local eight-seat TFT_GOAT pilot on synthetic content (single worker)."""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import time
from pathlib import Path

import numpy as np
import tft_goat
from tft_goat.engine.resolver import EngineResolver
from tft_goat.env.tft_env import TftEnv
from tft_goat.env.state import PlayerState

from tft_sim.tftgoat import default_content, play, random_policy, scripted_policy, summarize
if __name__ == "__main__":  # chi cai khi chay thanh script; import khong cai chan cho ca tien trinh
    from tft_sim.equip_guard import install_equip_guard  # chan EQUIP vo tac dung (M3)
    install_equip_guard()


def revision(directory):
    return subprocess.check_output(
        ["git", "-C", str(directory), "rev-parse", "HEAD"], text=True
    ).strip()


def new_env():
    if "held_items" not in PlayerState.__dataclass_fields__:
        raise RuntimeError("Apply tft-sim/patches/tft-goat-inventory.patch to the pinned TFT_GOAT checkout")
    return TftEnv(set_content=default_content(), resolver=EngineResolver())


def replay(seed):
    digest = hashlib.sha256()

    def record(policy):
        def traced(env, agent, obs, mask, rng):
            action = int(policy(env, agent, obs, mask, rng))
            digest.update(f"{agent}:{action}\n".encode("ascii"))
            return action

        return traced

    result = play(new_env(), seed, record(scripted_policy), record(random_policy))
    return {
        "seed": seed,
        "completed": result.completed,
        "steps": result.steps,
        "placements_a": result.placements_a,
        "placements_b": result.placements_b,
        "action_sha256": digest.hexdigest(),
    }


def measure(seeds, policy_b):
    env = new_env()
    start = time.perf_counter()
    lobbies = [play(env, seed, scripted_policy, policy_b) for seed in seeds]
    elapsed = time.perf_counter() - start
    for lobby in lobbies:
        placements = sorted(lobby.placements_a + lobby.placements_b)
        if not lobby.completed or placements != list(range(1, 9)) or any(lobby.illegal.values()):
            raise RuntimeError(f"Invalid lobby result for seed {lobby.seed}")
    return {
        "first_seed": seeds.start,
        "last_seed": seeds.stop - 1,
        "elapsed_s": elapsed,
        "lobbies_per_hour": len(lobbies) * 3600 / elapsed,
        **summarize(lobbies),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lobbies", type=int, default=16, help="lobbies per comparison")
    parser.add_argument("--first-seed", type=int, default=193000)
    args = parser.parse_args()
    if args.lobbies < 2 or args.first_seed < 0:
        parser.error("at least two lobbies and a nonnegative first seed are required")
    first = args.first_seed
    middle = first + args.lobbies
    first_replay = replay(first)
    if not first_replay["completed"] or first_replay != replay(first):
        raise RuntimeError("Replay failed to reproduce the completed action trace and placements")
    report = {
        "evidence_kind": "synthetic",
        "content": "synth-fullrecipe",
        "resolver": "EngineResolver",
        "sim_revision": revision(Path(__file__).parent),
        "tft_goat_revision": revision(Path(tft_goat.__file__).parent),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "workers": 1,
        "replay": first_replay,
        "scripted_vs_random": measure(range(first, middle), random_policy),
        "scripted_vs_scripted": measure(range(middle, middle + args.lobbies), scripted_policy),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
