"""Project short same-kind actions from a verified synthetic frame. Never sends input."""
from __future__ import annotations

import re

from hud_policy import action_name, hud_input, pick


def _count(n):
    return type(n) is int and n >= 0


def _inventory(verified):
    board, bench = verified.get("boardCandidates"), verified.get("benchCandidates")
    targets = verified.get("rosterTargets")
    if (not _count(board) or not _count(bench) or bench > 9 or not isinstance(targets, list)
            or not all(isinstance(k, str) for k in targets) or sorted(set(targets)) != targets):
        return None
    occupied = {int(k[-1]) for k in targets if re.fullmatch(r"bench:[0-8]", k)}
    cells = sum(bool(re.fullmatch(r"hex:bar-[0-9]+-[0-9]+", k)) for k in targets)
    if (len(occupied), cells, len(targets)) != (bench, board, bench + board):
        return None
    # A projection bound only. The dispatcher still needs explicit fresh free slots.
    free = 9 - bench
    if "verifiedEmptyBenchSlots" in verified:
        slots = verified["verifiedEmptyBenchSlots"]
        if (not isinstance(slots, (list, tuple))
                or not all(_count(i) and i < 9 and i not in occupied for i in slots)
                or len(set(slots)) != len(slots)):
            return None
        free = len(slots)
    return board, bench, free


def _shop(cards):
    if not isinstance(cards, list) or len(cards) != 5:
        return None
    prices, ids = [], []
    for card in cards:
        if card == {"kind": "empty"}:
            prices.append(None)
            ids.append(None)
        elif (isinstance(card, dict) and card.get("kind") != "empty"
              and isinstance(card.get("id"), str) and card["id"].strip()
              and _count(card.get("price")) and card["price"] <= 7):
            prices.append(card["price"])
            ids.append(card["id"])
        else:
            return None
    return prices, ids


def propose_batch(weights, *, hud, verified, home, phase, owned=None):
    """Re-evaluate the pinned shared policy after each hypothetical change.

    owned is a complete synthetic copy-count map or None when unknown.
    A possible merge invalidates the projected bench and ends this intent.
    """
    def reject(reason):
        return dict(executed=False, steps=[], reason=reason)

    if home is not True or phase != "chuan_bi":
        return reject("context_unverified")
    if (not isinstance(hud, dict) or hud.get("hudDetected") is not True or hud.get("set") != 19
            or not isinstance(verified, dict) or verified.get("unknownPriceSlots")
            or weights["w"].shape[0] != 14):
        return reject("input_unverified")
    gold, hp, level = (hud.get(k) for k in ("gold", "hp", "level"))
    xp, roll = hud.get("xp"), hud.get("rerollPrice")
    if (not _count(gold) or not _count(hp) or hp == 0 or not _count(level) or not 1 <= level <= 10
            or not _count(roll) or roll not in (0, 2) or not _count(hud.get("xpPrice")) or hud["xpPrice"] != 4
            or not isinstance(xp, dict) or not _count(xp.get("current")) or not _count(xp.get("needed"))
            or xp["needed"] <= xp["current"] or verified.get("observedHp") != hp):
        return reject("economy_unverified")
    shop, inventory = _shop(hud.get("shopSlots")), _inventory(verified)
    if not shop or not inventory:
        return reject("shop_or_roster_unverified")
    if owned is not None and (not isinstance(owned, dict) or not all(
            isinstance(k, str) and k.strip() and _count(v) for k, v in owned.items())):
        return reject("copies_unverified")
    copies = dict(owned or {})
    board, bench, free = inventory
    prices, ids = shop
    current, needed = xp["current"], xp["needed"]
    steps = []
    reason = "step_limit"
    for _ in range(8):
        features, legal = hud_input(gold, hp, level, current, board, bench, prices, ids,
                                    shared=True, roll_cost=roll)
        if not free:
            legal = [index for index in legal if not 3 <= index <= 7]
        choice = pick(weights["w"], weights["v"], features, legal)
        action = action_name(choice)
        if not steps and action != verified.get("proposal"):
            return reject("proposal_changed")
        if action in ("hold", "roll") or action.startswith("field_"):
            reason = action
            break
        if steps and (action == "level") != (steps[0]["action"] == "level"):
            reason = "action_changed"
            break
        if action == "level":
            gold -= 4
            current += 4
            steps.append(dict(action=action, price=4, unit=None, gold_after=gold))
            if current >= needed:
                reason = "level_boundary"
                break
        else:
            slot = choice - 3
            price, unit = prices[slot], ids[slot]
            if price == 0:
                reason = "free_offer_unsupported"
                break
            gold -= price
            bench += 1
            free -= 1
            prices[slot] = ids[slot] = None
            steps.append(dict(action=action, price=price, unit=unit, gold_after=gold))
            copies[unit] = copies.get(unit, 0) + 1
            if owned is None or copies[unit] >= 3:
                reason = "possible_merge"
                break
            if not free:
                reason = "bench_full"
                break
            if not any(ids):
                reason = "shop_exhausted"
                break
    if steps and steps[0]["action"] == "level":
        count = verified.get("xpClicks")
        if not _count(count) or count != len(steps):
            return reject("xp_count_changed")
    return dict(executed=False, steps=steps, reason=reason)


def to_intent(projection, *, intent_id, round_id, runner):
    """Convert a nonempty projection to the supplied offline runner's types."""
    if not projection.get("steps") or projection.get("executed") is not False:
        raise ValueError("expected a nonempty offline projection")
    steps = tuple(runner.Step(s["action"], s["price"], s["unit"]) for s in projection["steps"])
    return runner.Intent(intent_id=intent_id, round_id=round_id, steps=steps, level_cap=10)
