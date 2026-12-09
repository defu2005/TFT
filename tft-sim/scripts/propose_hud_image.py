"""Run a checkpoint on one analyst-selected self-planning frame. Output is a proposal."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image
from hud_policy import action_name, hud_input, pick, uses_shop_pairs

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"packages/local-vision"))
from tft_local_vision.inspection_layout import robin_inspection_layout


def proposal(image, hud, weights):
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    if hud.get("source") != "image" or hud.get("imageSha256") != digest:
        raise ValueError("OCR and image must refer to the same still frame")
    with Image.open(image) as frame:
        result = frame_proposal(frame, hud, weights)
    return dict(result, imageSha256=digest)


def frame_proposal(frame, hud, weights, *, bench_vacancy=None, plan_xp_batch=False):
    if hud.get("set") != 19 or hud.get("hudDetected") is not True:
        return {"missing": "standard Set 19 shop"}
    roll_cost = hud.get("rerollPrice")
    if type(roll_cost) is not int or roll_cost not in (0, 2):
        roll_cost = None
    shop = hud["shopSlots"]
    if len(shop) != 5 or any(card != {"kind": "empty"} and (not card or not card.get("id"))
                             for card in shop):
        return {"missing": "shop slot identity or price"}
    # The Set 19 lexicons price normal offers at up to seven gold.
    # Include zero and intermediate values when checking a missing OCR result.
    possible_prices = range(8)
    uncertain = [i for i, card in enumerate(shop)
                 if card != {"kind": "empty"} and card.get("price") is None]
    if len(uncertain) > 1 or any(
            card.get("price") is not None and
            (type(card["price"]) is not int or card["price"] not in possible_prices) for card in shop):
        return {"missing": "shop slot identity or price"}
    gold, level = hud.get("gold"), hud.get("level")
    xp, hp = (hud.get("xp") or {}).get("current"), hud.get("hp")
    if any(type(i) is not int for i in (gold, level, xp)) or (hp is not None and type(hp) is not int):
        return {"missing": "economy or health"}
    targets = robin_inspection_layout(frame)["targets"]
    board = sum(k.startswith("hex:") for k in targets)
    bench = len(targets)-board
    vacant_slots = (None if bench_vacancy is None else
                    [slot for slot in bench_vacancy.empty_slots(frame) if f"bench:{slot}" not in targets])
    prices = [c.get("price") for c in shop]
    ids = [c.get("id") for c in shop] if uses_shop_pairs(weights["w"]) else None
    price_vectors = [prices]
    if uncertain:
        slot = uncertain[0]
        price_vectors = [prices[:slot] + [price] + prices[slot+1:] for price in possible_prices]
    def choose(balance, experience, health, candidate):
        features, legal = hud_input(balance, health, level, experience, board, bench, candidate, ids,
                                    shared=weights["w"].shape[0] == 14, roll_cost=roll_cost)
        if vacant_slots == []:
            legal = [action for action in legal if not 3 <= action <= 7]
        return pick(weights["w"], weights["v"], features, legal)

    picks = {choose(gold, xp, h, candidate) for candidate in price_vectors
             for h in ([hp] if hp is not None else range(1, 101))}
    result = dict(boardCandidates=board, benchCandidates=bench, observedHp=hp,
                  possible=sorted(action_name(a) for a in picks))
    result["rosterTargets"] = sorted(targets)
    if vacant_slots is not None:
        result["verifiedEmptyBenchSlots"] = vacant_slots
    if uncertain:
        result["unknownPriceSlots"] = [slot + 1 for slot in uncertain]
    if len(picks) == 1:
        action = next(iter(picks))
        if action - 3 not in uncertain:
            result["proposal"] = action_name(action)
        needed = (hud.get("xp") or {}).get("needed")
        if plan_xp_batch and action == 2 and hp is not None and not uncertain and type(needed) is int and needed > xp:
            count = 1
            while (count < 8 and xp+4*count < needed and gold-4*count >= 4
                   and choose(gold-4*count, xp+4*count, hp, prices) == 2):
                count += 1
            result["xpClicks"] = count
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("image", "hud", "checkpoint"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with np.load(args.checkpoint, allow_pickle=False) as model:
        print(json.dumps(proposal(args.image, json.loads(args.hud.read_text(encoding="utf-8-sig")), model)))
