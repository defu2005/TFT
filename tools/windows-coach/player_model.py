"""Deterministic player-controlled tabletop. No operating-system input adapter."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import time
from uuid import uuid4

SCHEMA = "tft.player.sim.v1"
SCENARIO = "tabletop-8-seats"
LEGACY_SCENARIO = "tabletop-1"
HOME = "home"
BOARD = tuple(f"P{i}" for i in range(1, 10))
BENCH = tuple(f"B{i}" for i in range(1, 4))
SLOTS = BOARD + BENCH


@dataclass(frozen=True)
class Seat:
    number: int
    label: str
    color: str
    units: tuple[tuple[str, str], ...] = ()


SEATS = {
    HOME: Seat(1, "Bàn mình", "#78e3d1"),
    "amber": Seat(2, "Hổ phách", "#f7bf6a", (("P2", "A-Quartz"), ("P6", "A-Spark"))),
    "violet": Seat(3, "Tím", "#bba1f1", (("P3", "V-Aster"), ("P7", "V-Flint"))),
    "coral": Seat(4, "San hô", "#f1978f", (("P1", "C-Reef"), ("P9", "C-Pearl"))),
    "jade": Seat(5, "Ngọc", "#9be394", (("P1", "J-Fern"), ("P5", "J-Pine"))),
    "indigo": Seat(6, "Chàm", "#98b2fb", (("P4", "I-Cloud"), ("P8", "I-Rain"))),
    "rose": Seat(7, "Hồng", "#f5a8c9", (("P5", "R-Bloom"), ("P9", "R-Thorn"))),
    "slate": Seat(8, "Đá xám", "#c9d6e5", (("P2", "S-Pebble"), ("P7", "S-Spire"))),
}
LEGACY_OPPONENTS = ("amber", "violet")
OFFERS = (("Jade", "Flint", "Topaz"), ("Aster", "Quartz", "Spark"), ("Mica", "Jade", "Aster"))
CHOICES = {"coin": ("Take 3 coins", 3), "gear": ("Take one gear", 0)}


class Rejected(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def initial_state():
    return {"actor": "player", "view": HOME, "revision": 0, "phase": "planning", "round": 1,
            "gold": 12, "xp": 0, "level": 2, "rolls": 0, "serial": 0, "gear": 1,
            "cells": {"P1": "Jade-0", "P5": "Mica-0", "B1": "Spark-0"},
            "equipped": {}, "offers": list(OFFERS[0])}


def snapshot(state, scenario=SCENARIO):
    view = state["view"]
    if view != HOME and scenario != LEGACY_SCENARIO:
        # Keep private player state out of both the renderer and recorded
        # scout frames. Only the selected fixture board is projected.
        return {"view": view, "revision": state["revision"],
                "visibleCells": dict(SEATS[view].units), "visibleEquipped": {}}
    result = deepcopy(state)
    result["visibleCells"] = deepcopy(state["cells"]) if view == HOME else dict(SEATS[view].units)
    result["visibleEquipped"] = deepcopy(state["equipped"]) if view == HOME else {}
    return result


def require_home(state, target):
    require(state["view"] == HOME, "scouting_read_only")
    require(target.get("board") == HOME, "wrong_board")
    require(state["phase"] == "planning", "planning_required")


def apply_action(state, kind, target, scenario):
    require(state["phase"] != "ended", "match_ended")
    if kind in ("scout", "return"):
        board = target.get("board")
        seats = LEGACY_OPPONENTS if scenario == LEGACY_SCENARIO else SEATS
        require(isinstance(board, str) and (board != HOME and board in seats if kind == "scout" else board == HOME),
                "wrong_board")
        require(state["view"] != board, "already_viewing")
        state["view"] = board
    elif kind in ("move", "sell", "equip", "buy", "roll", "xp"):
        require_home(state, target)
        cells = state["cells"]
        if kind == "move":
            source, destination = target.get("from"), target.get("slot")
            require(source in SLOTS and destination in SLOTS and source != destination, "wrong_slot")
            require(source in cells, "empty_source")
            unit = cells.pop(source)
            displaced = cells.get(destination)
            cells[destination] = unit
            if displaced is not None:
                cells[source] = displaced
        elif kind == "sell":
            slot = target.get("slot")
            require(slot in SLOTS and slot in cells, "empty_source")
            state["gear"] += int(bool(state["equipped"].pop(cells.pop(slot), None)))
            state["gold"] += 1
        elif kind == "equip":
            slot = target.get("slot")
            require(slot in SLOTS and slot in cells, "empty_source")
            require(state["gear"] > 0 and cells[slot] not in state["equipped"], "gear_unavailable")
            state["gear"] -= 1
            state["equipped"][cells[slot]] = "Lens"
        elif kind == "buy":
            index = target.get("slot")
            require(type(index) is int and 1 <= index <= len(state["offers"]), "wrong_slot")
            unit = state["offers"][index - 1]
            free = next((slot for slot in BENCH if slot not in cells), None)
            require(unit and free and state["gold"] >= 2, "purchase_unavailable")
            state["gold"] -= 2
            state["serial"] += 1
            cells[free] = f"{unit}-{state['serial']}"
            state["offers"][index - 1] = None
        elif kind == "roll":
            require(state["gold"] >= 2, "insufficient_gold")
            state["gold"] -= 2
            state["rolls"] += 1
            state["offers"] = list(OFFERS[state["rolls"] % len(OFFERS)])
        else:
            require(state["gold"] >= 4, "insufficient_gold")
            state["gold"] -= 4
            state["xp"] += 4
            if state["xp"] == 8:
                state["xp"] = 0
                state["level"] += 1
    elif kind == "choice":
        require(target.get("board") == HOME, "wrong_board")
        require(state["view"] == HOME and state["phase"] == "choice", "choice_unavailable")
        choice = target.get("choice")
        require(choice in CHOICES, "unknown_choice")
        state["gold"] += CHOICES[choice][1]
        state["gear"] += int(choice == "gear")
        state["phase"] = "planning"
    elif kind == "wait":
        require(state["view"] == HOME and target.get("board") == HOME, "wrong_board")
        require(state["phase"] != "choice", "choice_required")
        if state["phase"] == "planning":
            state["phase"] = "combat"
        elif state["round"] == 3:
            state["phase"] = "ended"
        else:
            state["round"] += 1
            state["gold"] += 3
            state["phase"] = "choice" if state["round"] == 2 else "planning"
    elif kind == "finish":
        require(state["view"] == HOME and target.get("board") == HOME, "wrong_board")
        state["phase"] = "ended"
    else:
        raise Rejected("unsupported_action")
    state["revision"] += 1


def observe(kind, target, before, after, expected):
    if before is None or after is None:
        return "unknown", "missing_frame"
    if kind in ("scout", "return") and after["view"] != target["board"]:
        return "different_action", "wrong_board"
    if kind == "move":
        if before["view"] != HOME or after["view"] != target["board"]:
            return "different_action", "wrong_board"
        src, dst = target["from"], target["slot"]
        old, new = before["visibleCells"], after["visibleCells"]
        if new.get(dst) != old.get(src) or new.get(src) != old.get(dst):
            return "different_action", "wrong_slot"
    if after != expected or after["revision"] != before["revision"] + 1:
        return "different_action", "state_mismatch"
    return "matched", "state_confirmed"


class PlayerSession:
    def __init__(self, frame, scenario=SCENARIO):
        self.state = initial_state()
        self.scenario = scenario
        self.frame = frame
        self.rows = []
        self.seen = set()
        self.origin = time.monotonic_ns()
        self.record("session", 0, schemaVersion=SCHEMA, scenario=scenario, live="NOT_RUN")

    def now(self):
        return (time.monotonic_ns() - self.origin) // 1000

    def record(self, event, t_us, **data):
        self.rows.append({"source": "synthetic", "seq": len(self.rows), "tUs": t_us, "type": event, **data})
        return self.rows[-1]

    def perform(self, intent, t_us=None):
        require(self.rows[-1]["type"] != "outcome", "session_closed")
        t_us = max(self.now(), self.rows[-1]["tUs"]) if t_us is None else t_us
        require(type(t_us) is int and t_us >= self.rows[-1]["tUs"], "clock_reversed")
        self.record("intent", t_us, **intent)
        identity = {key: intent[key] for key in ("id", "actor", "kind", "target")}
        try:
            require(intent["actor"] == self.state["actor"], "wrong_actor")
            require(intent["id"] not in self.seen, "duplicate")
            self.seen.add(intent["id"])
            require(intent["revision"] == self.state["revision"] and t_us < intent["deadlineUs"], "stale")
            changed = deepcopy(self.state)
            apply_action(changed, intent["kind"], intent["target"], self.scenario)
        except Rejected as error:
            return self.record("rejected", t_us, **identity, verdict="not_dispatched", reason=str(error))
        before = self.capture(t_us, identity, "before")
        self.record("dispatch", t_us, **identity, revision=changed["revision"])
        self.state = changed
        after = self.capture(t_us, identity, "after")
        verdict, reason = observe(intent["kind"], intent["target"], before and before["state"],
                                  after and after["state"], snapshot(changed, self.scenario))
        return self.record("observed", t_us, **identity, before=before and before["seq"],
                           after=after and after["seq"], verdict=verdict, reason=reason)

    def capture(self, t_us, identity, relation):
        index = len(self.rows)
        data = self.frame(snapshot(self.state, self.scenario), index)
        if data is None:
            return None
        return self.record("frame", t_us, **identity, relation=relation, state=data)

    def close(self, reason):
        if self.rows[-1]["type"] != "outcome":
            self.record("outcome", max(self.now(), self.rows[-1]["tUs"]), reason=reason, live="NOT_RUN")


def verify_replay(rows):
    session = rows[0]
    scenario = session.get("scenario")
    require(session.get("schemaVersion") == SCHEMA and scenario in (SCENARIO, LEGACY_SCENARIO), "wrong_schema")
    frames = {row["seq"]: row["state"] for row in rows if row["type"] == "frame"}

    def check_frame(expected, index):
        if index not in frames:
            return None
        require(frames[index] == expected, "frame_state_mismatch")
        return expected

    replay = PlayerSession(check_frame, scenario)
    for row in rows[1:]:
        if row["type"] == "intent":
            intent = {key: row[key] for key in ("id", "actor", "kind", "target", "revision", "deadlineUs")}
            replay.perform(intent, row["tUs"])
        elif row["type"] == "outcome":
            replay.record("outcome", row["tUs"], reason=row["reason"], live="NOT_RUN")
    require(replay.rows == rows, "timeline_mismatch")
    return snapshot(replay.state, scenario)


def create_evidence(store):
    path = Path(store) / "sessions" / ("tabletop-" + uuid4().hex)
    (path / "frames").mkdir(parents=True)
    return path


def save_evidence(path, rows):
    timeline = path / "timeline.jsonl"
    data = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    timeline.write_text(data, encoding="utf-8")
    replayed = verify_replay([json.loads(line) for line in data.splitlines()])
    frame_hashes = {}
    for row in rows:
        if row["type"] == "frame":
            image = f"frames/{row['seq']:04d}.png"
            frame_hashes[image] = hashlib.sha256((path / image).read_bytes()).hexdigest()
    manifest = {"schemaVersion": SCHEMA, "scenario": rows[0]["scenario"], "source": "synthetic", "live": "NOT_RUN",
                "dispatches": sum(row["type"] == "dispatch" for row in rows),
                "timelineSha256": hashlib.sha256(timeline.read_bytes()).hexdigest(),
                "frames": frame_hashes, "replay": "verified", "finalState": replayed}
    (path / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
