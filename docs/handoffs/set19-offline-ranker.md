# Set 19 offline reroll and XP evaluation

Branch `codex/set19-offline-ranker`, based on `1a8c1ce`. The evaluator is a standalone Node command and has no runtime entry point. It accepts the four grouped `tft.training.example.v1` JSONL files from the dataset exporter.

```sh
python3 scripts/export-training-dataset.py --output "$TFT_DATASET_DIR"
node scripts/evaluate-offline-ranker.js --dataset "$TFT_DATASET_DIR" --iterations 10000 > "$TFT_OFFLINE_REPORT"
```

Use `--config FILE` for a different pinned Set 19 profile or an explicit reroll target. By default the evaluator loads `src/data/fixtures/set19-live-xp/hud-config.json`, including the patch, XP thresholds and a 20-gold level-up reserve. To enable reroll generation, supply a top-level `target` with `id`, `cost`, `copiesLeft`, `champsAtCost` and `priority`. Keep that context fixed before evaluating heldout rows. The evaluator reads no per-event targets, action details or post-action snapshots when generating candidates.

## Method

- Require observed patch, self planning and economy. A priced reroll also needs five observed ordinary shop slots and a complete owned bench with a vacancy under this adapter. For a displayed champion name normalized to ID and tier by the pinned catalog, the evaluator verifies the catalog SHA-256 and exact pre-action frame and checks the inferred values against the catalog. Shop kind and price still need direct observation. XP needs an observed, internally consistent counter and enough gold for one purchase. The existing `decide` function generates and scores each candidate with the other scoped action disabled. The rule baseline sorts the eligible actions by score and breaks ties in favor of XP.
- Fit a deterministic eight-feature L2 logistic model on observed training labels with both actions eligible. Fit requires both action classes across at least two training groups. The model reorders the same engine candidates and inherits engine decisions when there is one or none. The repeated scoring calls exclude training, disk reads, OCR and replay setup.
- Reject duplicate example IDs and leakage across groups, VOD IDs, match IDs and clip hashes. Report validation and test independently. Synthetic rows stay out of fitting and heldout rankings. An inferred action gets its own count and is excluded from observed-label metrics.
- Input diagnostics measure proposed actions, mechanical validity of proposed actions, and abstentions over all heldout rows. Ranking uses observed reroll and XP labels. Missing label actions and abstentions contribute zero to top-1 agreement and mean reciprocal rank. The uniform baseline assigns equal probability to all candidates on each of the same labelled rows. `null` denotes an unavailable metric. Agreement with recorded choices is a behavior-cloning measure. The data has no counterfactual combat or placement outcomes for candidate actions.

## Pilot results

The dataset export used the six real Set 19 inputs and the generated synthetic cases supplied with the exporter. The report includes the SHA-256 of each consumed split and the exact configuration.

| Split | Rows | Groups | Observed reroll or XP labels | Other labels | Engine proposals |
| --- | ---: | ---: | ---: | --- | ---: |
| Train | 5 | 1 | 4 | 1 observed buy | 2 |
| Validation | 3 | 1 | 0 | 3 inferred rerolls | 0 |
| Test | 1 | 1 | 0 | 1 observed buy | 0 |
| Synthetic | 4 | — | — | Engine fixtures | — |

Zero training rows had both engine candidates. A real-data fit, heldout top-1 and MRR, and trained inference timings were unavailable. All four heldout rows had inferred set and patch evidence, so the engine abstained on each. With zero proposals, heldout action validity was also unavailable.

In one local run with 10,000 timed calls on Node 24.22.3, heldout candidate evaluation had a p50 of approximately 0.00011 ms and a p95 of 0.00035 ms across four early-abstention cases. An independent microbenchmark of the scoring function with fixed reference weights and two fixed vectors had a p50 of approximately 0.00009 ms and a p95 of 0.00014 ms across 10,000 calls. These are CPU timings of short code paths. The microbenchmark uses untrained weights and reports no VOD inference quality.

Temporary JSON report at `/workspace/scratch/set19-backlog-results/offline-ranker.json`.

## Heldout after linking pre-action observations

The updated exporter has 8 test rows across 2 held-out VODs, including 6 observed XP purchases and 1 observed reroll. Before the client build was verified, the strict evaluator abstained on all 8 inputs with `patch_unconfirmed`. Candidate coverage at that point was 0 on the 7 scoped labels. The train split is unchanged and the ranker still reports `fit.status: unavailable`. See [verified source frames and links](../training-data.md#kiểm-lại-mốc-trước-hành-động).

## Verification

`node --test src/model/offlineRanker.test.js` exercises observed and missing inputs, a fixed-target roll, a free roll, bench ownership, a target already in shop, grouped fitting, unchanged default engine behavior, synthetic isolation, leakage and exporter-file parsing. `npm test` covers the Node suite.

## Readiness of pre-action input

The offline report now includes `inputReadiness` per split for **observed** roll and XP labels. Each column counts its own prerequisite. Affordable XP checks the price of one purchase and the current XP counter. Affordable roll checks the displayed roll price. The joint input count also requires the configured reroll target. A row with all inputs can still fail the existing strategy conditions for either action.

| Split | Scoped rows | Patch observed | Matching patch inferred | Self planning and economy | Affordable XP | Affordable roll | Five readable shop slots | Observed bench vacancy | All inputs except patch with fixed target | Both engine candidates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 4 | 4 | 0 | 4 | 4 | 3 | 2 | 1 | 1 | 0 |
| Validation | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Test | 7 | 7 | 0 | 7 | 7 | 7 | 7 | 1 | 1 | 0 |

The fixed target uses the same Ekko configuration as the ranker test. The train row with full inputs shows 49 gold and 8/68 XP. The engine offers roll. Its XP policy requires 60 gold to reach the next level and a 20-gold reserve. All seven test rows now pass shop validation with verified catalog normalization. k3soju frame 492 records all nine bench slots and is the only test row that satisfies the joint input check. A Buy XP tooltip obscures the bench in all six Setsuko rows. Settings in both VODs shows the same 19.1 client build, linked through the matching lobbies. The standard configuration proposes XP on 6/7 scoped examples. With the fixed Ekko target, it also proposes the observed k3soju reroll, for 7/7 top-1 agreement across two VODs. Each of the seven cases has just one engine candidate, and the uniform baseline also agrees on 7/7. Candidate competition and training fit remain unavailable. [Build evidence](set19-vod-holdout.md#xác-minh-build-client)

For the next training capture, record the patch explicitly and keep gold, XP, roll price, all five shop slots and the full bench visible together before the action. Seek decisions where the configured target is absent from the shop and both engine proposals actually pass on that frame. The fitter requires both observed action classes across at least two independent training groups. Retain separate VODs for validation and test.

To reproduce the table, export the locked dataset and run the existing offline CLI with the pinned target shown below. Report hashes are generated by the CLI.

```sh
node --input-type=module - "$TFT_DATASET_DIR/fixed-target.json" <<'JS'
import { readFileSync, writeFileSync } from "node:fs"
const config = JSON.parse(readFileSync("src/data/fixtures/set19-live-xp/hud-config.json", "utf8"))
config.target = { id: "ekko", cost: 3, copiesLeft: 18, champsAtCost: 9, priority: 20 }
writeFileSync(process.argv[2], JSON.stringify(config))
JS
node scripts/evaluate-offline-ranker.js --dataset "$TFT_DATASET_DIR" \
  --config "$TFT_DATASET_DIR/fixed-target.json" --iterations 0
```
