"""Replay one purchase against annotated HUD frames, without sending OS input."""
import argparse
import json
from pathlib import Path

from client_gesture import plan_gesture


def roster_copies(roster, targets):
    """Count one-star equivalents for known targets on a fully enumerated self HUD."""
    result = {name: 0 for name in targets}
    if roster.get("view") != "self":
        return {}
    for zone in ("board", "bench"):
        group = roster.get(zone) or {}
        units = group.get("units")
        if group.get("complete") is not True or not isinstance(units, list):
            return {}
        positions = set()
        for unit in units:
            position = unit.get("slot")
            if type(position) is not int or not 0 <= position < (9 if zone == "bench" else 28) or position in positions:
                return {}
            positions.add(position)
            name, stars = unit.get("id"), unit.get("stars")
            if not isinstance(name, str) or not name:
                return {}
            if name in result:
                if type(stars) is int and 1 <= stars <= 4:
                    result[name] += 3 ** (stars-1)
                else:
                    del result[name]
    return result


def runtime_purchase_frame(observation, inventory=None, *, tracked_units=()):
    """Adapt synchronized runtime HUD output; absent shop keys mean unreadable."""
    if observation.get("schemaVersion") != "tft.runtime.observation.v1":
        raise ValueError("Unsupported HUD observation")
    at = observation["at"]
    frame = at["frame"]
    if type(frame) is not int or len(observation["shop"]) != 5:
        raise ValueError("Invalid frame index or shop size")

    def observed(field):
        return field.get("value") if field.get("status") == "observed" else None

    shop = {}
    for index, field in enumerate(observation["shop"], start=1):
        card = observed(field)
        if not isinstance(card, dict):
            continue
        key = f"shop:{index}"
        if card.get("kind") == "empty":
            shop[key] = None
        elif card.get("kind") == "champion" and card.get("id"):
            shop[key] = [card["id"], observed(card["price"])]

    context = observation.get("context") or {}
    sync_keys = ("frame", "pts", "timeBase")
    def same_capture(other):
        return all(at.get(k) is not None and at[k] == other.get(k) for k in sync_keys)

    aux = inventory or {}
    # The caller supplies board/bench and geometry from this same capture.
    if not same_capture(aux.get("at", {})):
        aux = {}
    own_planning = (context.get("eligible") is True and context.get("view") == "self"
                    and context.get("phase") == "planning" and same_capture(context.get("at", {})))
    copies = aux.get("copies", {})
    if "roster" in aux:
        units = set(tracked_units) | {card[0] for card in shop.values() if card}
        copies = roster_copies(aux["roster"], units) if own_planning else {}
    return dict(frame=frame, shop=shop, gold=observed(observation["gold"]),
                planning=own_planning, window=aux.get("window"), copies=copies,
                can_buy=aux.get("can_buy") is True, layout=aux.get("layout"))


def check_purchase(slot, decision, latest, following):
    """Frames from one seat, in capture order. copies counts underlying one-star copies."""
    target = f"shop:{slot}"
    offer = decision["shop"].get(target)
    same_window = (decision["window"] is not None and latest["window"] == decision["window"]
                   and decision["planning"] is True and latest["planning"] is True)
    if not same_window or latest["frame"] <= decision["frame"] or not offer:
        return {"status": "replan"}
    unit, price = offer
    gold = latest["gold"]
    copies = latest["copies"].get(unit)
    if (not unit or type(price) is not int or price < 0 or type(gold) is not int
            or gold < price or gold != decision["gold"] or latest["shop"] != decision["shop"]
            or type(copies) is not int or copies < 0 or decision["copies"].get(unit) != copies
            or latest.get("can_buy") is not True):
        return {"status": "replan"}
    if not latest.get("layout") or target not in latest["layout"].get("targets", {}):
        return {"status": "replan"}
    gesture = plan_gesture(latest["layout"], "buy", target)
    result = {"status": "unconfirmed", "gesture": gesture}
    last_frame = latest["frame"]
    for hud in following:
        if hud["frame"] <= last_frame:
            continue
        last_frame = hud["frame"]
        if hud["window"] != latest["window"] or hud["planning"] is not True:
            break
        if (target in hud["shop"] and hud["shop"][target] is None
                and hud["gold"] == gold - price and hud["copies"].get(unit) == copies + 1):
            return dict(result, status="confirmed", frame=last_frame)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    trace = json.loads(args.trace.read_text(encoding="utf-8-sig"))
    if "runtime_frames" in trace:
        frames = []
        tracked = set()
        for row in trace["runtime_frames"]:
            frame = runtime_purchase_frame(**row, tracked_units=tracked)
            frames.append(frame)
            if len(frames) == 1:
                offer = frame["shop"].get(f"shop:{trace['slot']}")
                if offer:
                    tracked.add(offer[0])
        if len(frames) < 2:
            parser.error("Need decision and pre-click frames")
        trace = dict(slot=trace["slot"], decision=frames[0], latest=frames[1], following=frames[2:])
    print(json.dumps(check_purchase(**trace)))
