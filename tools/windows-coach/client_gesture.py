"""Plan a gesture on an annotated client screenshot. Coordinates are image-local."""
import argparse
import json
from pathlib import Path


def plan_gesture(layout, action, target, destination=None):
    if action not in ("click", "drag", "scout"):
        raise ValueError("Unsupported gesture")
    if (action == "drag") != (destination is not None):
        raise ValueError("Only drag requires a destination")
    if action == "scout" and not target.startswith("opponent:"):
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
    return {"action": action, "target": target, "events": events, "executed": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path)
    parser.add_argument("action", choices=("click", "drag", "scout"))
    parser.add_argument("target")
    parser.add_argument("destination", nargs="?")
    args = parser.parse_args()
    try:
        layout = json.loads(args.layout.read_text(encoding="utf-8-sig"))
        print(json.dumps(plan_gesture(layout, args.action, args.target, args.destination)))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
