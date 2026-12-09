"""Offline checkpoint proposals on time-aligned HUD observations and manual roster labels."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path

import numpy as np

from combined_tool_student import combined
from tool_student import encode, tools_for
from purchase_replay import runtime_purchase_frame
from tft_sim.public_policy import Observation


def propose(row, model):
    hud = row["observation"]
    aux = row.get("inventory") or {}
    frame = runtime_purchase_frame(hud, aux)
    missing = []
    if not frame["planning"]:
        missing.append("self_planning")
    if not all(hud["at"].get(k) is not None and hud["at"][k] == aux.get("at", {}).get(k)
               for k in ("frame", "pts", "timeBase")):
        aux = {}
    if aux.get("standardPlanningControls") is not True:
        missing.append("standard_controls_without_modal")
    roster = aux.get("roster", {})
    groups, slots = {}, {}
    for zone, size in (("bench", 9), ("board", 28)):
        group = roster.get(zone, {})
        units = group.get("units")
        packed = {}
        valid = roster.get("view") == "self" and group.get("complete") is True and isinstance(units, list)
        for unit in units if valid else ():
            slot, name, stars, items = (unit.get(k) for k in ("slot", "id", "stars", "itemCount"))
            if (type(slot) is not int or not 0 <= slot < size or slot in packed
                    or not isinstance(name, str) or not name or type(stars) is not int
                    or not 1 <= stars <= 4 or type(items) is not int or not 0 <= items <= 3):
                valid = False
                break
            packed[slot] = (name, stars, items, ())
        if not valid:
            missing.append(zone)
        slots[zone] = sorted(packed)
        groups[zone] = tuple(packed[k] for k in slots[zone])

    values = {}
    for key, field in (("gold", hud["gold"]), ("hp", hud["hp"]), ("level", hud["level"]),
                       ("xp", hud["xp"]["current"]), ("rerollPrice", hud["rerollPrice"])):
        v = field.get("value")
        if field.get("status") != "observed" or type(v) is not int or v < 0:
            missing.append(key)
        values[key] = v
    if "rerollPrice" not in missing and values["rerollPrice"] != 2:
        missing.append("nonstandard_reroll_cost")
    shop = []
    for i in range(1, 6):
        key = f"shop:{i}"
        card = frame["shop"].get(key)
        if key not in frame["shop"] or (card and (type(card[1]) is not int or card[1] < 0)):
            missing.append(key)
        shop.append(tuple(card) if card else None)
    if missing:
        return dict(frame=frame["frame"], missing=missing)
    # Unused simulator fields do not enter the checkpoint or its tool mask.
    obs = Observation(0, values["gold"], values["level"], values["xp"], values["hp"], 0, False,
                      tuple(shop), groups["bench"], groups["board"], (), (), (), ())
    calls = tools_for(obs)
    scores = np.tanh(np.asarray(encode(obs, True)) @ model["w"]) @ model["v"]
    pick = combined(obs, calls[max(calls, key=lambda a: scores[a])], model["skill"])
    result = asdict(pick)
    if pick.name == "field":
        result["slot"] = slots["bench"][pick.slot]
    return dict(frame=frame["frame"], proposal=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("checkpoint", type=Path)
    args = parser.parse_args()
    rows = json.loads(args.trace.read_text(encoding="utf-8-sig"))["runtime_frames"]
    with np.load(args.checkpoint, allow_pickle=False) as model:
        decisions = [propose(row, model) for row in rows]
    print(json.dumps(dict(frames=len(rows), proposals=sum("proposal" in d for d in decisions),
                          missing=Counter(k for d in decisions for k in d.get("missing", [])),
                          decisions=decisions)))
