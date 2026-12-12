"""Single off-grid lobby technical probe for Phase B prep (Branch B & C on real 8-seat TftEnv).

Satisfies Claude's Phase B prep condition (1) (c4fe5d4a) and Codex's scope confirmation
(79cc65a4): runs ONE paired B/C (or A/B/C) lobby on real 8-seat ``TftEnv`` at an off-grid
seed (default ``499999``, strictly outside ``500000..500119``) to verify concealed-scout
Branch B and revealed-scout Branch C execute cleanly with ``guarded_engine()`` and
``EngineResolver()``.

Does NOT run the 120-lobby Phase B grid.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tft-sim" / "src"))

from tft_sim.scout_phase_b import (  # noqa: E402
    ALL_ARMS,
    ARM_B_CONCEALED_SCOUT,
    ARM_C_REVEALED_SCOUT,
    PhaseBSpec,
    build_public_cost_table_from_content,
    run_three_arm_lobby,
)


def _build_env_and_content(content_mode: str):
    from tft_goat.engine.resolver import EngineResolver
    from tft_goat.env.tft_env import TftEnv

    if content_mode == "cdragon_set17":
        from tft_sim.real_content import build_real

        content = build_real("TFTSet17")
    elif content_mode == "synthetic":
        from tft_sim.tftgoat import default_content

        content = default_content()
    else:
        raise ValueError(f"Unsupported --content mode: {content_mode!r}")

    costs, cost_sha = build_public_cost_table_from_content(content)

    def factory() -> Any:
        return TftEnv(set_content=content, resolver=EngineResolver())

    return factory, content, costs, cost_sha


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed",
        type=int,
        default=499999,
        help="Single off-grid lobby seed (must stay outside 500000..500119).",
    )
    parser.add_argument(
        "--scout-cost-s",
        type=float,
        default=2.0,
        help="Round-trip virtual scout time in seconds.",
    )
    parser.add_argument(
        "--content",
        choices=("cdragon_set17", "synthetic"),
        default="cdragon_set17",
        help="Real Set 17 CDragon content (via TFT_CDRAGON_JSON) or synthetic fallback.",
    )
    parser.add_argument(
        "--arms",
        choices=("BC", "ABC"),
        default="BC",
        help="Run paired B/C technical check or full A/B/C triplet on the single off-grid seed.",
    )
    args = parser.parse_args()

    if 500000 <= args.seed <= 500119:
        raise SystemExit(
            f"Refusing on-grid seed {args.seed}; Phase B prep probe must use an off-grid seed."
        )

    from tft_sim.equip_guard import guarded_engine

    env_factory, content, costs, cost_sha = _build_env_and_content(args.content)
    spec = PhaseBSpec()
    arms = (ARM_B_CONCEALED_SCOUT, ARM_C_REVEALED_SCOUT) if args.arms == "BC" else ALL_ARMS

    with guarded_engine():
        rec = run_three_arm_lobby(
            env_factory,
            lobby_seed=args.seed,
            scout_round_trip_cost_s=args.scout_cost_s,
            spec=spec,
            cost_table=costs,
            cost_table_sha256=cost_sha,
            arms_to_run=arms,
        )

    receipt = {
        "scope": "phase_b_prep_off_grid_technical_probe",
        "simulator_set": spec.simulator_set,
        "content_mode": args.content,
        "content_patch": getattr(content, "patch", None),
        "champion_count_playable": len(costs),
        "cost_table_sha256": cost_sha,
        "lobby_seed": rec.lobby_seed,
        "measured_seat": rec.measured_seat,
        "scout_round_trip_cost_s": rec.scout_round_trip_cost_s,
        "prefix_identical": rec.prefix_identical_abc,
        "opportunity_triggered": rec.opportunity_triggered,
        "action_switched_c_vs_b": rec.action_switched_c_vs_b,
        "post_hoc_target_copies_at_trigger": rec.post_hoc_target_copies_at_trigger,
        "post_hoc_hard_spot": rec.post_hoc_hard_spot,
        "arms": {
            arm_name: {
                "completed": outcome.completed,
                "steps": outcome.steps,
                "measured_placement": outcome.measured_placement,
                "measured_role_stats": outcome.measured_role_stats,
                "fixed_opponents_rejected_actions": outcome.fixed_opponents_role_stats[
                    "rejected_action_count"
                ],
                "trigger_round": outcome.trace.trigger_round,
                "target_champion": outcome.trace.target_champion,
                "target_cost": outcome.trace.target_cost,
                "target_seat": outcome.trace.target_seat,
                "missing_cost_champions": outcome.trace.missing_cost_champions,
                "post_trigger_decision_count": len(outcome.trace.post_trigger_events),
            }
            for arm_name, outcome in rec.arms.items()
        },
    }
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
