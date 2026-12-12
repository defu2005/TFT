"""One off-grid eight-seat technical check. Does not implement a benchmark sweep."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tft_sim.scout_comparison import compare_arms, run_arm
from tft_sim.scout_phase_b import PRICES, digest


ENGINE = "d5358e9402569f745bea81b61c5aed0500c57d66"
TREE = "cb55faacd5b10258081b1e75f54305c267bb814377effb3b4f446cff18b0b880"
CDRAGON = "caed07e9b1602557b8bce09ed2c80a29d67a1d3fa83c676d85592a52b11c3a9e"
SEED = 499999


def preflight():
    import tft_goat
    from tft_goat.env.shop import Pool
    from tft_sim.real_content import RAW, build_real

    root = Path(tft_goat.__file__).resolve().parent
    files = {p.relative_to(root).as_posix():
             sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
             for p in root.rglob("*.py")}
    if digest(files) != TREE:
        raise ValueError("Expected pinned TFT_GOAT with inventory and shop-tier patches")
    if sha256(RAW.read_bytes()).hexdigest() != CDRAGON:
        raise ValueError("Unexpected CDragon snapshot")
    content = build_real("TFTSet17")
    pool = Pool(content)
    actual = {api: content.champions[api].cost for cost in range(1, 6)
              for api in pool.champions_of_cost(cost)}
    if actual != PRICES:
        raise ValueError("Public prices do not match the engine's purchasable pool")
    return content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-pair", action="store_true", help="run the approved pair after preflight")
    args = parser.parse_args()
    preflight()
    print(json.dumps(dict(engine=ENGINE, patched_python=TREE, cdragon=CDRAGON,
                          simulator_set="TFTSet17", resolver="EngineResolver",
                          seed=SEED, cost=2.0, preflight="ok")), flush=True)
    if not args.run_pair:
        return

    from tft_goat.engine.resolver import EngineResolver
    from tft_goat.env.tft_env import TftEnv
    from tft_sim.equip_guard import guarded_engine
    from tft_sim.real_content import build_real

    reports = []
    with guarded_engine():
        for arm in ("B", "C"):
            # A fresh content object, resolver, environment and policies in each arm.
            env = TftEnv(set_content=build_real("TFTSet17"), resolver=EngineResolver())
            if len(env.possible_agents) != 8 or not isinstance(env.resolver, EngineResolver):
                raise ValueError("Expected eight seats and engine combat")
            report = run_arm(env, SEED, arm, 2.0)
            reports.append(report)
            print(json.dumps(report, sort_keys=True, allow_nan=False), flush=True)
    check = compare_arms(*reports)
    print(json.dumps({"paired": check}, sort_keys=True))
    if not check["eligible"]:
        raise SystemExit("Neither arm got a scouting opportunity. Pair is inconclusive.")


if __name__ == "__main__":
    main()
