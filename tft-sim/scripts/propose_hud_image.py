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


def frame_proposal(frame, hud, weights):
    if hud.get("set") != 19 or hud.get("hudDetected") is not True or hud.get("rerollPrice") != 2:
        return {"missing": "standard Set 19 shop"}
    shop = hud["shopSlots"]
    if len(shop) != 5 or any(card != {"kind": "empty"} and
                             (not card or not card.get("id") or type(card.get("price")) is not int)
                             for card in shop):
        return {"missing": "shop slot identity or price"}
    gold, level = hud.get("gold"), hud.get("level")
    xp, hp = (hud.get("xp") or {}).get("current"), hud.get("hp")
    if any(type(i) is not int for i in (gold, level, xp)) or (hp is not None and type(hp) is not int):
        return {"missing": "economy or health"}
    targets = robin_inspection_layout(frame)["targets"]
    board = sum(k.startswith("hex:") for k in targets)
    bench = len(targets)-board
    prices = [c.get("price") for c in shop]
    ids = [c.get("id") for c in shop] if uses_shop_pairs(weights["w"]) else None
    picks = {pick(weights["w"], weights["v"], *hud_input(gold, h, level, xp, board, bench, prices, ids, shared=weights["w"].shape[0] == 14))
             for h in ([hp] if hp is not None else range(1,101))}
    result = dict(boardCandidates=board, benchCandidates=bench, observedHp=hp,
                  possible=sorted(action_name(a) for a in picks))
    result["rosterTargets"] = sorted(targets)
    if len(picks) == 1:
        result["proposal"] = result["possible"][0]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("image", "hud", "checkpoint"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with np.load(args.checkpoint, allow_pickle=False) as model:
        print(json.dumps(proposal(args.image, json.loads(args.hud.read_text(encoding="utf-8-sig")), model)))
