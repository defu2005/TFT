"""Dry-run checkpoint shop actions on adjacent frames of an annotated planning clip."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
from propose_hud_image import proposal

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tools/windows-coach"))
from client_gesture import plan_gesture


def prepare_shop_action(first, second, before, fresh, shop_boxes, *, independent_capture=False):
    action = first.get("proposal", "")
    if action not in ("roll", "level") and not action.startswith("buy_"):
        return {"status": "no_shop_action"}
    if not independent_capture and first["imageSha256"] == second.get("imageSha256"):
        return {"status": "replan", "reason": "no_new_image_evidence"}
    if second.get("proposal") != action:
        return {"status": "replan", "reason": "proposal_changed_or_unreadable"}
    if any(before.get(key) != fresh.get(key) for key in
           ("resolution", "shopSlots", "gold", "level", "xp", "rerollPrice", "xpPrice")):
        return {"status": "replan", "reason": "hud_changed"}
    if any(first[key] != second[key] for key in ("boardCandidates", "benchCandidates")):
        return {"status": "replan", "reason": "roster_count_changed"}
    if first.get("rosterTargets") != second.get("rosterTargets"):
        return {"status": "replan", "reason": "roster_targets_changed"}
    if (action.startswith("buy_") and "verifiedEmptyBenchSlots" in second
            and not set(first.get("verifiedEmptyBenchSlots", ())).intersection(second["verifiedEmptyBenchSlots"])):
        return {"status": "replan", "reason": "bench_vacancy_changed"}
    width, height = fresh["resolution"]
    if action in ("roll", "level"):
        is_roll = action == "roll"
        price = fresh.get("rerollPrice" if is_roll else "xpPrice")
        if type(price) is not int or price not in ((0, 2) if is_roll else (4,)) or fresh["gold"] < price:
            return {"status": "replan", "reason": "control_price_unconfirmed"}
        target = "control:reroll" if is_roll else "control:xp"
        point = [round(width*290/1280), round(height*(691 if is_roll else 640)/720)]
        gesture = plan_gesture({"size": [width,height], "targets": {target:point}},
                               "reroll" if is_roll else "buy-xp", target)
        if not is_roll:
            repeats = second.get("xpClicks", 1)
            if (type(repeats) is not int or not 1 <= repeats <= 8 or repeats != first.get("xpClicks", 1)
                    or repeats * price > fresh["gold"]):
                return {"status": "replan", "reason": "xp_count_unconfirmed"}
            if repeats > 1:
                xp = fresh.get("xp") or {}
                current, needed = xp.get("current"), xp.get("needed")
                if (type(current) is not int or type(needed) is not int or current+4*(repeats-1) >= needed):
                    return {"status": "replan", "reason": "xp_batch_crosses_level_boundary"}
                gesture["repeats"] = repeats
        return {"status": "planned", "price": price, "gesture": gesture}
    slot = int(action.removeprefix("buy_"))
    offer = fresh["shopSlots"][slot-1]
    if (not isinstance(offer, dict) or not offer.get("id") or type(offer.get("price")) is not int
            or not 0 <= offer["price"] <= fresh["gold"]):
        return {"status": "replan", "reason": "purchase_price_unconfirmed"}
    x1, y1, x2, y2 = shop_boxes[slot-1]
    point = [round(width*(x1+x2)/2), round(height*(y1+y2)/2)]
    target = f"shop:{slot}"
    gesture = plan_gesture({"size": [width,height], "targets": {target: point}}, "buy", target)
    return {"status": "planned", "offer": offer, "gesture": gesture}


def compare_control(target, before, after, *, repeats=1):
    old, new = before.get("shopSlots"), after.get("shopSlots")
    balance, remaining = before.get("gold"), after.get("gold")
    xp, next_xp = before.get("xp") or {}, after.get("xp") or {}
    level, next_level = before.get("level"), after.get("level")
    if (not after.get("hudDetected") or before.get("resolution") != after.get("resolution")
            or any(type(n) is not int for n in (balance, remaining, level, next_level,
                   xp.get("current"), xp.get("needed"), next_xp.get("current"), next_xp.get("needed")))
            or not all(isinstance(shop, list) and len(shop) == 5 for shop in (old, new))):
        return {"status":"unknown", "reason":"incomplete_hud"}
    def identities(shop):
        return [(c.get("id") or "empty") if isinstance(c, dict) and (c.get("id") or c == {"kind":"empty"})
                else None for c in shop]
    first, second = identities(old), identities(new)
    if None in first + second:
        return {"status": "unknown", "reason": "incomplete_hud"}
    same_shop = first == second
    same_xp = xp == next_xp and level == next_level
    if same_shop and same_xp and remaining == balance:
        return None
    if target == "control:reroll":
        changed_cards = sum(a != b for a,b in zip(first,second) if a and b and b != "empty")
        cost = before.get("rerollPrice")
        matches = (same_xp and "empty" not in second and changed_cards >= 2
                   and type(cost) is int and cost in (0, 2) and remaining == balance-cost)
    else:
        total = xp["current"] + 4*repeats
        expected = (level+1, total-xp["needed"]) if total >= xp["needed"] else (level, total)
        matches = (same_shop and before.get("xpPrice") == 4 and remaining == balance-4*repeats
                   and (next_level, next_xp["current"]) == expected
                   and (next_level != level or next_xp["needed"] == xp["needed"]))
        spent = balance-remaining
        if (same_shop and before.get("xpPrice") == 4 and 0 < spent < 4*repeats and spent % 4 == 0
                and next_level == level and next_xp["needed"] == xp["needed"]
                and next_xp["current"] == xp["current"]+spent < xp["needed"]):
            return {"status": "waiting", "reason": "xp_batch_in_progress", "xpClicksObserved": spent//4}
    result = {"status":"matches_proposal" if matches else "unknown", "goldBefore":balance, "goldAfter":remaining}
    if repeats > 1:
        result["xpClicks"] = repeats
        result["xpBefore"], result["xpAfter"] = xp["current"], next_xp["current"]
    return result


def compare_purchase(pending, before, after):
    """Compare visible transitions with a replay proposal; no input receipt is implied."""
    old, new = before.get("shopSlots"), after.get("shopSlots")
    balance, remaining = before.get("gold"), after.get("gold")
    if (not before.get("hudDetected") or not after.get("hudDetected") or type(remaining) is not int or type(balance) is not int
            or before.get("resolution") != after.get("resolution")
            or not all(isinstance(shop, list) and len(shop) == 5 for shop in (old, new))
            or any(card != {"kind": "empty"} and
                   (not isinstance(card, dict) or not card.get("id") or
                    (card.get("price") is not None and type(card["price"]) is not int))
                   for shop in (old, new) for card in shop)):
        return {"status": "unknown", "reason": "incomplete_hud"}
    changed = [i for i, (prior, current) in enumerate(zip(old, new))
               if prior.get("id") != current.get("id") or
               (type(prior.get("price")) is type(current.get("price")) is int
                and prior["price"] != current["price"])]
    if not changed and remaining == balance:
        return None
    if len(changed) == 1:
        i = changed[0]
        card = old[i]
        if (new[i] == {"kind": "empty"} and card.get("id") and type(card.get("price")) is int
                and remaining == balance-card["price"]):
            status = "matches_proposal" if pending == f"shop:{i+1}" else "different_purchase"
            unread_other_prices = [j+1 for j, (prior, current) in enumerate(zip(old, new))
                                   if j != i and prior.get("id") and
                                   (prior.get("price") is None or current.get("price") is None)]
            receipt = {"status": status, "observedSlot": i+1, "observedUnit": card["id"],
                       "goldBefore": balance, "goldAfter": remaining, "rosterVerified": False}
            if unread_other_prices:
                receipt["unreadOtherPriceSlots"] = unread_other_prices
            return receipt
    return {"status": "unknown", "reason": "ambiguous_transition"}


def bench_transition(before, after):
    """Describe candidate health bars only; a new bar does not establish a unit identity."""
    if any("rosterTargets" not in decision for decision in (before, after)):
        return {"status": "unreadable"}
    old, new = (set(decision["rosterTargets"]) for decision in (before, after))
    added = sorted(key for key in new-old if key.startswith("bench:"))
    removed = sorted(key for key in old-new if key.startswith("bench:"))
    board_changed = any(key.startswith("hex:") for key in old ^ new)
    status = "one_new_bench_candidate" if len(added) == 1 and not removed and not board_changed else "ambiguous"
    return {"status": status, "added": added, "removed": removed, "boardChanged": board_changed}


def observed_purchase_example(before, after, decision, latest=None):
    """Label only the pre-action frame, including frames where the policy abstained."""
    outcome = compare_purchase(None, before, after)
    if not outcome or "observedSlot" not in outcome:
        return None
    label = f"buy_{outcome['observedSlot']}"
    return {"benchEvidence": bench_transition(decision, latest or {}),
            "imageSha256": decision["imageSha256"], "action": label,
            "policyProposal": decision.get("proposal"), "unit": outcome["observedUnit"],
            "goldBefore": outcome["goldBefore"], "goldAfter": outcome["goldAfter"],
            "evidence": "shop_slot_emptied_and_exact_spend"}


class ShopObserver:
    """Keep one outstanding dry-run plan and record the subsequent HUD evidence."""
    def __init__(self, boxes):
        self.boxes = boxes
        self.previous = None
        self.pending = None
        self.pending_repeats = 1
        self.pending_baseline = None
        self.last_plan = None
        self.unchanged_receipts = 0

    def feed(self, index, hud, decision, verify=None, *, wait_for_incomplete=False, receipt_only=False):
        previous = self.previous
        self.previous = index, hud, decision
        if previous is None:
            return {"status": "first_frame"}
        prev_index, prior_hud, prior_decision = previous
        adjacent = index == prev_index+1
        outcome = None
        if self.pending is not None:
            planned_at, target = self.pending
            compare = compare_control if target.startswith("control:") else compare_purchase
            baseline_hud, baseline_decision = (
                self.pending_baseline if wait_for_incomplete and self.pending_baseline else (prior_hud, prior_decision))
            options = {"repeats": self.pending_repeats} if target.startswith("control:") else {}
            outcome = (compare(target, baseline_hud, hud, **options) if adjacent
                       else {"status": "unknown", "reason": "frame_gap"})
            xp = hud.get("xp") or {}
            identical = (outcome is None and receipt_only
                         and all(baseline_hud.get(key) == hud.get(key) for key in ("gold", "level", "xp", "shopSlots"))
                         and all(type(value) is int for value in (hud.get("gold"), hud.get("level"),
                                                                 xp.get("current"), xp.get("needed"))))
            self.unchanged_receipts = self.unchanged_receipts + 1 if identical else 0
            if outcome is not None:
                if outcome["status"] == "waiting":
                    return {"from": prev_index, "to": index, **outcome}
                if wait_for_incomplete and outcome.get("reason") == "incomplete_hud":
                    return {"from": prev_index, "to": index, "status": "waiting", "reason": "incomplete_hud"}
                if "observedSlot" in outcome:
                    outcome["benchEvidence"] = bench_transition(baseline_decision, decision)
                outcome.update(plannedAt=planned_at, proposedTarget=target)
                self.pending = None
        if receipt_only:
            result = {"status": "receipt_only"}
        else:
            result = (prepare_shop_action(prior_decision, decision, prior_hud, hud, self.boxes,
                                          independent_capture=verify is not None) if adjacent
                      else {"status": "replan", "reason": "frame_gap"})
        if result["status"] == "planned":
            key = (decision["proposal"], hud["shopSlots"], hud["gold"], hud["level"], hud["xp"],
                   decision["boardCandidates"], decision["benchCandidates"], hud["resolution"])
            if self.pending is not None or key == self.last_plan:
                result = {"status": "unchanged_plan"}
            elif verify is not None and (reason := verify()):
                result = {"status": "replan", "reason": reason}
            else:
                self.last_plan = key
                self.pending = index, result["gesture"]["target"]
                self.pending_repeats = result["gesture"].get("repeats", 1)
                self.pending_baseline = hud, decision
                self.unchanged_receipts = 0
        if outcome is not None:
            result["observedOutcome"] = outcome
        return {"from": prev_index, "to": index, **result}

    def finish(self, reason, *, allow_no_effect=False):
        if self.pending is not None:
            index, target = self.pending
            self.pending = None
            if allow_no_effect and self.unchanged_receipts >= 2:
                return {"plannedAt": index, "proposedTarget": target, "status": "no_observed_effect",
                        "reason": "unchanged_visible_hud", "corroboratingSamples": self.unchanged_receipts}
            return {"plannedAt": index, "proposedTarget": target, "status": "unknown", "reason": reason}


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
        observer = ShopObserver(boxes)
        previous = None
        for frame in trace["frames"]:
            hud = json.loads((args.trace.parent/frame["hud"]).read_text(encoding="utf-8-sig"))
            decision = proposal(args.trace.parent/frame["image"], hud, model)
            result = observer.feed(frame["index"], hud, decision)
            if previous and frame["index"] == previous[0]+1:
                if example := observed_purchase_example(previous[1], hud, previous[2], decision):
                    result["humanExample"] = example
            previous = frame["index"], hud, decision
            if result["status"] != "first_frame":
                print(json.dumps(result))
        if final := observer.finish("clip_ended"):
            print(json.dumps(final))
