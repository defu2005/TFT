"""Replay one purchase against annotated HUD frames, without sending OS input."""
import argparse
import json
from pathlib import Path

from client_gesture import plan_gesture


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
    print(json.dumps(check_purchase(**json.loads(args.trace.read_text(encoding="utf-8-sig")))))
