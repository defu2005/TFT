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


def compare_purchase(pending, before, after):
    """Compare visible transitions with a replay proposal; no input receipt is implied."""
    old, new = before.get("shopSlots"), after.get("shopSlots")
    balance, remaining = before.get("gold"), after.get("gold")
    if (not after.get("hudDetected") or type(remaining) is not int or type(balance) is not int
            or before.get("resolution") != after.get("resolution")
            or not isinstance(new, list) or len(new) != 5
            or any(not isinstance(card, dict) for card in new)):
        return {"status": "unknown", "reason": "incomplete_hud"}
    changed = [i for i in range(5) if old[i] != new[i]]
    if not changed and remaining == balance:
        return None
    if len(changed) == 1:
        i = changed[0]
        card = old[i]
        if (new[i] == {"kind": "empty"} and card.get("id") and type(card.get("price")) is int
                and remaining == balance-card["price"]):
            status = "matches_proposal" if pending == f"shop:{i+1}" else "different_purchase"
            return {"status": status, "observedSlot": i+1, "observedUnit": card["id"],
                    "goldBefore": balance, "goldAfter": remaining, "rosterVerified": False}
    return {"status": "unknown", "reason": "ambiguous_transition"}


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
        pending = None
        for frame in trace["frames"]:
            hud = json.loads((args.trace.parent/frame["hud"]).read_text(encoding="utf-8-sig"))
            decision = proposal(args.trace.parent/frame["image"], hud, model)
            if previous is not None:
                index, prior_hud, prior_decision = previous
                outcome = None
                if pending is not None:
                    planned_at, target = pending
                    outcome = (compare_purchase(target, prior_hud, hud) if frame["index"] == index+1
                               else {"status": "unknown", "reason": "frame_gap"})
                    if outcome is not None:
                        outcome.update(plannedAt=planned_at, proposedTarget=target)
                        pending = None
                if frame["index"] != index+1:
                    result = {"status": "replan", "reason": "frame_gap"}
                else:
                    result = prepare_purchase(prior_decision, decision, prior_hud, hud, boxes)
                if result["status"] == "planned":
                    key = (decision["proposal"], hud["shopSlots"], hud["gold"], hud["level"], hud["xp"],
                           decision["boardCandidates"], decision["benchCandidates"], hud["resolution"])
                    if pending is not None or key == last_plan:
                        result = {"status": "unchanged_plan"}
                    else:
                        last_plan = key
                        pending = frame["index"], result["gesture"]["target"]
                if outcome is not None:
                    result["observedOutcome"] = outcome
                print(json.dumps({"from": index, "to": frame["index"], **result}))
            previous = frame["index"], hud, decision
        if pending is not None:
            print(json.dumps({"plannedAt": pending[0], "proposedTarget": pending[1],
                              "status": "unknown", "reason": "clip_ended"}))
