# M1 · Set 19 shop-rule reconciliation

**Audit scope, 2026-12-09.** This compares six checked-in Set 19 ruleset/lexicon pairs with the public Python macro evaluator. Contract values describe repository inputs. Live shop probabilities, counts of copies per unit, and unlock conditions still need independent patch-specific verification. This audit makes no live gameplay or placement claim.

| Check | Observed in the checkout | Consequence and next regression |
|---|---|---|
| Revision linkage | All six lexicons match the SHA-256 in their associated ruleset when hashed with repository LF line endings. Each has 94 champions, split by shop tier as 15/18/16/22/23. Their champion keys contain IDs, cost, base price, and optionally aliases. | Pin the individual ruleset before joining a VOD or calibrating an arena. Roster counts include champions whose eligibility is unknown; computing the available pool requires additional data. |
| Tier versus purchase price | In 19.1, Baron Nashor, Rakan, Smeech and Sona have tier 5 and purchase price 7. The macro evaluator accepts target tiers 1 through 5; passing purchase price 7 produces a missing-target-cost result. Its roll budget uses roll cost only. | Pass shop tier for the hit probability. Track actual purchase cost separately. Test whether an agent can roll **and** buy a 7-gold unit before promising to stabilize. |
| Unlock eligibility | An injected experimental observation field `target_unlocked` set to true, false, or null produces identical scores. It is not a supported evaluator input. At level 8, HP 16, gold 40, target tier 4 and seed 42, the chosen action was `roll_stabilize` in all three runs. Current champion records do not encode unlock predicates. | Add explicit per-seat eligibility derived from verified rules and public events. For identical shops and RNG, a locked target cannot be offered; unknown eligibility must remain explicit. |
| Shared pool and level odds | The macro file embeds its own level and pool tables, clamps levels into 4–9, and computes per-slot target hit probability using `tier_odds * remaining / (remaining + 24)`. The `base_pool * 12` local is unused. Modelled scout depletion can change remaining target copies; it does not reconstruct the full tier inventory. | Build two controlled shop states with identical target copies but different depletion of **other** eligible champions in that tier. Check whether hit probabilities move with the full denominator under verified pool rules. Test levels outside 4–9 separately. |

The previous [M0 matrix](set19-m0-fidelity.md) says tier pool is estimated as twelve champion stacks. In the executable evaluator the denominator actually used for a target roll is `remaining + 24`; the twelve-stack expression has no effect. This changes which fixture can detect an incorrect probability. See [macro implementation](../../tft-sim/src/tft_sim/belief_search.py), [19.1 lexicon](../../contracts/lexicons/set19/19.1.json), [ruleset files](../../contracts/rulesets/set19), and [older simulator content loader](../../tft-sim/src/tft_sim/real_content.py).

## Reproduce in a fresh checkout

Run Python 3 from the repository root using the following script body. It uses only the standard library and repository modules.

```python
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, "tft-sim/src")
from tft_sim.belief_search import evaluate_macro_actions

for path in sorted(Path("contracts/rulesets/set19").glob("*.json")):
    rule = json.loads(path.read_bytes())
    raw = Path(rule["lexicon_path"]).read_bytes().replace(b"\r\n", b"\n")
    assert sha256(raw).hexdigest() == rule["lexicon_sha256"], path
    champions = json.loads(raw)["champions"]
    tiers = sorted(Counter(c["cost"] for c in champions).items())
    print(rule["ruleset_id"], len(champions), tiers)
    if rule["ruleset_id"] == "set19:19.1:live":
        print([(c["name"], c["cost"], c["basePrice"]) for c in champions
               if c["cost"] != c["basePrice"]])

state = dict(gold=40, level=8, hp=16, target_champion="target", target_cost=4)
for eligibility in (True, False, None):
    result = evaluate_macro_actions(dict(state, target_unlocked=eligibility), seed=42)
    print(eligibility, result["best_action"], result["action_values"])
print(evaluate_macro_actions(dict(state, target_cost=7))["missing_fields"])
```
