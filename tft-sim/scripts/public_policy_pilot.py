"""Reproducible smoke test only. No model selection or strength claim."""
import json
from functools import partial
from pathlib import Path

import tft_goat
from local_arena_pilot import new_env, revision
from tft_sim.public_policy import play_public_factories, random_public, tempo_public
if __name__ == "__main__":  # chi cai khi chay thanh script; import khong cai chan cho ca tien trinh
    from tft_sim.equip_guard import install_equip_guard  # chan EQUIP vo tac dung (M3)
    install_equip_guard()


def pilot():
    pin = revision(Path(tft_goat.__file__).parent)
    if pin != "d5358e9402569f745bea81b61c5aed0500c57d66":
        raise ValueError("Unexpected TFT_GOAT revision")
    runs = []
    for seed in (193100, 193101, 193102, 193103, 193100):
        result, rejects = play_public_factories(new_env(), seed, lambda: partial(tempo_public),
                                      lambda: partial(random_public), policy_seed=17)
        placements = result.placements_a + result.placements_b
        if not result.completed or sorted(placements) != list(range(1, 9)) or any(result.illegal.values()):
            raise ValueError("Incomplete or invalid lobby")
        runs.append(dict(seed=seed, steps=result.steps, placements_by_group=placements, rejected=rejects))
    if runs.pop() != runs[0]:
        raise ValueError("Replay mismatch")
    return dict(evidence_kind="synthetic", engine_revision=pin, policy_seed=17,
                policies=["tempo_public_v1", "random_public_v1"], replay_summary_equal=True, runs=runs)


if __name__ == "__main__":
    print(json.dumps(pilot(), indent=2))
