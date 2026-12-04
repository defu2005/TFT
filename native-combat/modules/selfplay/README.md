# A21 synthetic self-play prototype (PREP_ONLY)

Python 3.11+ standard library only. From this directory run:

```sh
python3 -m unittest discover -s tests -v
python3 selfplay.py > /tmp/a21-eval.json
```

No production engine or TFT data. Eight independent seats get a binary cue on phase 0, must observe (action 2), then choose action 0/1 on phase 1. The cue is now null, not zero. A finite recurrent memory cell stores only the previous observation. The trainable softmax head uses a terminal rank reward: pairwise win=1, tie=0.5, loss=0, averaged over seven peers. This is average tied rank normalized to [0,1], not TFT placement logic. PolicyInterface allows replacement policies; only the bundled finite-recurrent head has a trainer/checkpoint codec. Mask is enforced again at sampling. Hidden targets, other seats, seeds and simulator object never enter policy calls; this is an interface boundary, not a sandbox for hostile Python plugins.

Experiment protocol fixed before first green run: train seeds 10000..14095, eval 100000..101023, four 1024-episode training batches, learning rate 0.15, fixed rank baseline 0.5. Per-seat, per-domain RNG keyed by SHA-256; snapshots immutable serialized copies. Each training episode includes a historical opponent once history exists, plus random draws from historical and rule-based policies. Evaluation opponents are a fixed seven-seat mix of different rule variants absent from training; same seed and opponents for paired comparisons, no eval gradients. Compare initial and first historical checkpoints, perfect cue teacher, self-null and perturbation (flip targets with probability 0.25). The perturbation is a toy sensitivity probe, not evidence of actual simulator exploits. Smoke thresholds fixed in tests before implementation. The 95% Hoeffding interval for paired reward differences assumes independently sampled seed draws and fixed policies; the fixed seed manifest is reproducible but not an external blind holdout. Intervals are per comparison, not simultaneous. Do not reuse this evaluation manifest for tuning; register new eval seeds for subsequent experiments. Null uses identical policies and common random numbers (exact paired equality; not an independent-sample null test).

`trajectory.schema.json` describes focal seat output. Seed and final reward are offline metadata, never policy inputs. Use `episode()` to emit trajectories; `checkpoint(policy)` returns canonical JSON including version, architecture and payload SHA-256; `restore()` checks them. To replay save checkpoint bytes, seed, opponent names/checkpoints, perturb flag, Python version, and source hash. Checkpoints encode policy parameters only, not full league/trainer resume state; no arbitrary pickle. Example:

```python
from selfplay import Experiment, checkpoint, episode, EVAL_OPPONENTS, EVAL_SEEDS
exp = Experiment()
report = exp.run()
blob = checkpoint(exp.policy)
trajectory = episode(exp.policy, EVAL_OPPONENTS, EVAL_SEEDS[0])
```

A20 observation/action bridge and A00 versioned contract and fidelity gates are required before real training. Request patch/engine/contract hashes, legal action semantics, recurrent episode reset and observation noninterference tests, reward/tie/timeout handling, deterministic per-seat seeds, frozen adversary manifests, separate evaluation runner and independent holdout. Monitor simulator exploit risk via invariant failures, differential tests, legal-action coverage, perturbation sensitivity, cross-engine/video replay and sealed evaluation; no strength or fidelity claim until independent gates.
