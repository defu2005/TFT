"""Plan a gesture on an annotated client screenshot. Coordinates are image-local."""
import argparse
import json
from pathlib import Path


# Bind only controls observed in the current screenshot. A prefix is a layout
# convention; this layer does not decide whether the game permits an action.
INTENTS = {
    "buy": ("click", ("shop:",), ()),
    "reroll": ("click", ("control:reroll",), ()),
    "buy-xp": ("click", ("control:xp",), ()),
    "toggle-lock": ("click", ("control:lock",), ()),
    "sell": ("drag", ("bench:", "hex:"), ("control:sell",)),
    "position": ("drag", ("bench:", "hex:"), ("bench:", "hex:")),
    "equip": ("drag", ("item:",), ("bench:", "hex:")),
    "combine-items": ("drag", ("item:",), ("item:",)),
    "use-consumable": ("drag", ("consumable:",), ("item:", "bench:", "hex:")),
    "open-loot": ("click", ("loot:", "anvil:"), ()),
    "choose": ("click", ("augment:", "armory:", "encounter:", "choice:"), ()),
    "reroll-choice": ("click", ("choice-reroll:",), ()),
    "return-home": ("click", ("control:home",), ()),
    "walk": ("right-click", ("ground:", "loot:", "carousel:", "portal:"), ()),
    "inspect-unit": ("right-click", ("bench:", "hex:"), ()),
    "inspect": ("hover", ("item:", "hex:", "bench:", "shop:", "trait:", "augment:", "control:"), ()),
}
PRIMITIVES = ("click", "drag", "scout", "right-click", "hover")


def matches(name, patterns):
    return isinstance(name, str) and any(
        name.startswith(pattern) and len(name) > len(pattern) if pattern.endswith(":")
        else name == pattern for pattern in patterns
    )


def plan_gesture(layout, action, target, destination=None):
    intent = action
    if action in INTENTS:
        action, sources, destinations = INTENTS[action]
        if not matches(target, sources) or (destinations and not matches(destination, destinations)):
            raise ValueError("Invalid target for requested intent")
    if action not in PRIMITIVES:
        raise ValueError("Unsupported gesture")
    if (action == "drag") != (destination is not None):
        raise ValueError("Only drag requires a destination")
    if action == "scout" and not matches(target, ("opponent:",)):
        raise ValueError("Scout requires an observed opponent row")
    width, height = layout["size"]
    if any(type(n) is not int or n < 1 for n in (width, height)):
        raise ValueError("Invalid screenshot size")

    def point(name):
        if name not in layout["targets"]:
            raise ValueError(f"Target absent from screenshot: {name}")
        x, y = layout["targets"][name]
        if type(x) is not int or type(y) is not int or not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"Target outside screenshot: {name}")
        return [x, y]

    start = point(target)
    end = point(destination) if action == "drag" else start
    if action == "drag" and start == end:
        raise ValueError("Drag endpoints coincide")
    events = [{"event": "down", "at": start}]
    if action == "drag":
        events.append({"event": "move", "at": end})
    events.append({"event": "up", "at": end})
    if action == "hover":
        events = [{"event": "move", "at": start}]
    elif action == "right-click":
        for event in events:
            event["button"] = "right"
    return {"action": intent, "target": target, "events": events, "executed": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path)
    parser.add_argument("action", choices=(*PRIMITIVES, *INTENTS))
    parser.add_argument("target")
    parser.add_argument("destination", nargs="?")
    args = parser.parse_args()
    try:
        layout = json.loads(args.layout.read_text(encoding="utf-8-sig"))
        print(json.dumps(plan_gesture(layout, args.action, args.target, args.destination)))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
