"""Dry-run one checkpoint purchase on adjacent frames of an annotated planning clip."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
from propose_hud_image import proposal

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tools/windows-coach"))
from client_gesture import plan_gesture


def prepare_purchase(first, second, before, fresh, shop_boxes):
    action = first.get("proposal", "")
    if not action.startswith("buy_"):
        return {"status": "no_purchase"}
    if first["imageSha256"] == second.get("imageSha256"):
        return {"status": "replan", "reason": "no_new_image_evidence"}
    if second.get("proposal") != action:
        return {"status": "replan", "reason": "proposal_changed_or_unreadable"}
    if any(before.get(key) != fresh.get(key) for key in
           ("resolution", "shopSlots", "gold", "level", "xp", "rerollPrice")):
        return {"status": "replan", "reason": "hud_changed"}
    if any(first[key] != second[key] for key in ("boardCandidates", "benchCandidates")):
        return {"status": "replan", "reason": "roster_count_changed"}
    slot = int(action.removeprefix("buy_"))
    width, height = fresh["resolution"]
    x1, y1, x2, y2 = shop_boxes[slot-1]
    point = [round(width*(x1+x2)/2), round(height*(y1+y2)/2)]
    target = f"shop:{slot}"
    gesture = plan_gesture({"size": [width,height], "targets": {target: point}}, "buy", target)
    return {"status": "planned", "offer": fresh["shopSlots"][slot-1], "gesture": gesture}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="Ordered image/OCR pairs sampled from one self-planning clip")
    parser.add_argument("checkpoint", type=Path)
    args = parser.parse_args()
    trace = json.loads(args.trace.read_text(encoding="utf-8-sig"))
    if trace["view"] != "self" or trace["phase"] != "planning":
        parser.error("Requires an annotated self-planning clip")
    boxes = json.loads((ROOT/"packages/hud-ocr/profiles/set19-1080p.json").read_text())["shop"]
    with np.load(args.checkpoint, allow_pickle=False) as model:
        previous = None
        last_plan = None
        for frame in trace["frames"]:
            hud = json.loads((args.trace.parent/frame["hud"]).read_text(encoding="utf-8-sig"))
            decision = proposal(args.trace.parent/frame["image"], hud, model)
            if previous is not None:
                index, prior_hud, prior_decision = previous
                if frame["index"] != index+1:
                    result = {"status": "replan", "reason": "frame_gap"}
                else:
                    result = prepare_purchase(prior_decision, decision, prior_hud, hud, boxes)
                if result["status"] == "planned":
                    key = (decision["proposal"], hud["shopSlots"], hud["gold"], hud["level"], hud["xp"],
                           decision["boardCandidates"], decision["benchCandidates"], hud["resolution"])
                    if key == last_plan:
                        result = {"status": "unchanged_plan"}
                    else:
                        last_plan = key
                print(json.dumps({"from": index, "to": frame["index"], **result}))
            previous = frame["index"], hud, decision
