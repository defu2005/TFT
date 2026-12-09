"""Project checkpoint decisions into a visible-HUD plan for offline review."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from hud_policy import hud_input, pick, uses_shop_pairs


def plan_hud_sequence(hud, decision, weights):
    """Return a plan for review. A projected step is not an input action."""
    proposal = decision.get("proposal", "")
    gold, level = hud.get("gold"), hud.get("level")
    if not hud.get("hudDetected") or type(gold) is not int or type(level) is not int:
        return None

    xp = hud.get("xp") or {}
    current, needed = xp.get("current"), xp.get("needed")
    if proposal == "level":
        price = hud.get("xpPrice")
        if price != 4 or level >= 10 or not all(type(n) is int for n in (current, needed)) or not 0 <= current < needed:
            return None
        clicks = (needed - current + 3) // 4
        if gold < clicks * price:
            return None
        return {"intent": "level_to", "targetLevel": level + 1, "cost": clicks * price,
                "steps": [{"action": "buy_xp", "goldAfter": gold - (i + 1) * price,
                           "levelAfter": level + int(i + 1 == clicks),
                           "xpAfter": current + (i + 1) * 4 - (needed if i + 1 == clicks else 0)}
                          for i in range(clicks)]}

    if proposal not in {f"buy_{slot}" for slot in range(1, 6)}:
        return None
    cards = hud.get("shopSlots")
    board, bench, hp = decision.get("boardCandidates"), decision.get("benchCandidates"), hud.get("hp")
    if (not isinstance(cards, list) or len(cards) != 5 or not all(type(n) is int for n in (board, bench, hp, current))
            or any(not isinstance(card, dict) or (card != {"kind": "empty"}
                   and (not card.get("id") or type(card.get("price")) is not int or not 0 <= card["price"] <= 7))
                   for card in cards)):
        return None
    ids = [card.get("id") for card in cards]
    prices = [card.get("price") for card in cards]
    w, v = weights["w"], weights["v"]
    roll_price = hud.get("rerollPrice")
    if type(roll_price) is not int or roll_price not in (0, 2):
        roll_price = None
    planned = []
    balance = gold
    for _ in range(5):
        x, legal = hud_input(balance, hp, level, current, board, bench, prices,
                             ids if uses_shop_pairs(w) else None, shared=w.shape[0] == 14, roll_cost=roll_price)
        action = pick(w, v, x, legal)
        if not 3 <= action <= 7 or (not planned and action != int(proposal[-1]) + 2):
            break
        slot = action - 3
        balance -= prices[slot]
        planned.append({"action": "buy", "slot": slot + 1, "unit": ids[slot], "goldAfter": balance})
        prices[slot] = ids[slot] = None
        bench += 1  # An automatic merge can free a slot. That requires a fresh observation.
    return {"intent": "buy_bundle", "cost": gold - balance, "steps": planned} if planned else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path)
    parser.add_argument("checkpoint", type=Path)
    args = parser.parse_args()
    counts = Counter()
    examples = {}
    with np.load(args.checkpoint, allow_pickle=False) as saved, args.events.open(encoding="utf-8") as events:
        weights = {key: saved[key] for key in ("w", "v")}
        for line in events:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue  # The live writer can be appending the last row.
            result = plan_hud_sequence(row.get("hud") or {}, row.get("decision") or {}, weights)
            if result:
                key = (result["intent"], len(result["steps"]))
                counts[key] += 1
                examples.setdefault(key, {"frame": row["frame"], **result})
    print(json.dumps({"counts": {f"{intent}:{size}": n for (intent, size), n in sorted(counts.items())},
                      "examples": list(examples.values())}, indent=2))


if __name__ == "__main__":
    main()
