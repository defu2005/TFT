"""Deterministic player-controlled tabletop. No operating-system input adapter."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path
import time
from uuid import uuid4

SCHEMA = "tft.player.sim.v1"
SCENARIO = "tabletop-8-seats"
LEGACY_SCENARIO = "tabletop-1"
MATCH_SCENARIO = "tabletop-standard-fixture-1"
OPENING_SCENARIO = "tabletop-opening-fixture-2"
MATCH_SCENARIOS = (MATCH_SCENARIO, OPENING_SCENARIO)
MATCH_PATCH = "19.1"
MATCH_MODE = "standard-8-seat-fixture"
DEFAULT_SEED = 19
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
ROUND_CHOICES = {2: ("augment", "armory"), 3: ("carousel", "patch_event"), 4: ("reward",)}
CHOICE_OPTIONS = {
    "augment": ("coin", "gear"), "armory": ("gear", "tonic"), "carousel": ("Quartz", "Flint"),
    "patch_event": ("trade", "skip"), "reward": ("coin", "tonic"),
}
SEAT_LOSS = dict(zip(SEATS, (1, 4, 2, 3, 1, 5, 2, 4)))


class Rejected(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def initial_state(scenario=SCENARIO, seed=DEFAULT_SEED):
    state = {"actor": "player", "view": HOME, "revision": 0, "phase": "planning", "round": 1,
            "gold": 12, "xp": 0, "level": 2, "rolls": 0, "serial": 0, "gear": 1,
            "cells": {"P1": "Jade-0", "P5": "Mica-0", "B1": "Spark-0"},
            "equipped": {}, "offers": list(OFFERS[0])}
    if scenario in MATCH_SCENARIOS:
        state.update(shopLocked=False, shopIndex=0, items=1, loot=0, choices=[], augmentRerolls=1,
                     augmentOffer=list(CHOICE_OPTIONS["augment"]), decisions=[],
                     health=dict.fromkeys(SEATS, 8), eliminated=[], camera="overview",
                     inspect=None, ping=None, scoreboard=False)
    if scenario == OPENING_SCENARIO:
        state.update(seed=seed, phase="loading", phaseTicks=1, round=0, gold=0,
                     offers=[None] * len(OFFERS[0]), offerIds=[None] * len(OFFERS[0]),
                     offerRevision=0, stars={unit: 1 for unit in state["cells"].values()})
    return state


def snapshot(state, scenario=SCENARIO):
    view = state["view"]
    if view != HOME and scenario != LEGACY_SCENARIO:
        # Keep private player state out of both the renderer and recorded
        # scout frames. Only the selected fixture board is projected.
        visible = {"view": view, "revision": state["revision"],
                   "visibleCells": dict(SEATS[view].units), "visibleEquipped": {}}
        if scenario in MATCH_SCENARIOS:
            visible.update({key: deepcopy(state[key]) for key in ("camera", "inspect", "ping")})
        return visible
    result = deepcopy(state)
    result["visibleCells"] = deepcopy(state["cells"]) if view == HOME else dict(SEATS[view].units)
    result["visibleEquipped"] = deepcopy(state["equipped"]) if view == HOME else {}
    return result


def require_home(state, target):
    require(state["view"] == HOME, "scouting_read_only")
    require(target.get("board") == HOME, "wrong_board")
    require(state["phase"] == "planning", "planning_required")


def free_bench(state):
    return next((slot for slot in BENCH if slot not in state["cells"]), None)


def refresh_shop(state):
    state["shopIndex"] += 1
    offset = state.get("seed", DEFAULT_SEED) - DEFAULT_SEED
    state["offers"] = list(OFFERS[(state["shopIndex"] + offset) % len(OFFERS)])
    if "seed" in state:
        state["offerRevision"] += 1
        state["offerIds"] = [f"{state['seed']}:{state['offerRevision']}:{slot}"
                             for slot in range(1, len(state["offers"]) + 1)]


def grant_unit(state, name, slot):
    state["serial"] += 1
    unit = f"{name}-{state['serial']}"
    if "stars" in state:
        copies = [position for position in SLOTS if (owned := state["cells"].get(position))
                  and owned.rsplit("-", 1)[0] == name and state["stars"][owned] == 1]
        if len(copies) >= 2:
            survivor = state["cells"][copies[0]]
            consumed = state["cells"].pop(copies[1])
            state["stars"][survivor] = 2
            del state["stars"][consumed]
            state["gear"] += int(bool(state["equipped"].pop(consumed, None)))
            return
        require(slot is not None, "bench_full")
        state["stars"][unit] = 1
    state["cells"][slot] = unit


def choose_offer(state, target):
    require(state["view"] == HOME and target.get("board") == HOME, "wrong_board")
    require(state["phase"] == "choice" and state["choices"], "choice_unavailable")
    category = state["choices"][0]
    options = state["augmentOffer"] if category == "augment" else CHOICE_OPTIONS[category]
    choice = target.get("choice")
    require(target.get("category") == category and choice in options, "unknown_choice")
    if category == "carousel":
        free = free_bench(state)
        require(free is not None, "bench_full")
        grant_unit(state, choice, free)
    elif choice == "trade":
        require(state["gold"] >= 1, "insufficient_gold")
        state["gold"] -= 1
        state["gear"] += 1
    elif choice != "skip":
        key, amount = {"coin": ("gold", 3), "gear": ("gear", 1), "tonic": ("items", 1)}[choice]
        state[key] += amount
    state["decisions"].append({"round": state["round"], "category": category, "choice": choice})
    state["choices"].pop(0)
    if not state["choices"]:
        state["phase"] = "planning"


def advance_match(state, target, *, free_view=False):
    require((state["view"] == HOME or free_view) and target.get("board") == HOME, "wrong_board")
    require(state["phase"] in ("planning", "combat"), "choice_required")
    if state["phase"] == "planning":
        state["phase"] = "combat"
        return
    for seat, loss in SEAT_LOSS.items():
        if state["health"][seat]:
            state["health"][seat] = max(0, state["health"][seat] - loss)
            if not state["health"][seat]:
                state["eliminated"].append(seat)
    if state["round"] == 5 or not state["health"][HOME]:
        state["phase"] = "results"
        state["scoreboard"] = True
        return
    state["round"] += 1
    state["gold"] += 3
    state["loot"] += 1
    if not state["shopLocked"]:
        refresh_shop(state)
    state["choices"] = list(ROUND_CHOICES.get(state["round"], ()))
    state["phase"] = "choice" if state["choices"] else "planning"


def advance_fixture_clock(state):
    require(state["phase"] in ("loading", "pve", "planning", "combat"), "clock_paused")
    state["phaseTicks"] -= 1
    if state["phaseTicks"]:
        return "tick"
    if state["phase"] == "loading":
        state.update(phase="pve", phaseTicks=1)
        return "loaded"
    if state["phase"] == "pve":
        state.update(phase="planning", phaseTicks=2, round=1, gold=12, loot=1, shopIndex=-1)
        refresh_shop(state)
        return "pve_reward"
    # The fixture advances independently of the seat the player is viewing.
    advance_match(state, {"board": HOME}, free_view=True)
    state["phaseTicks"] = {"planning": 2, "combat": 1}.get(state["phase"], 0)
    return "phase_transition"


def apply_match_action(state, kind, target):
    if kind == "wait":
        require("phaseTicks" not in state, "use_fixture_clock")
        advance_match(state, target)
    elif kind == "finish":
        require(state["view"] == HOME and target.get("board") == HOME, "wrong_board")
        require(state["phase"] == "results", "results_required")
        state["phase"] = "ended"
    elif kind == "choice":
        choose_offer(state, target)
    elif kind == "augment_reroll":
        require(state["view"] == HOME and target.get("board") == HOME, "wrong_board")
        require(state["phase"] == "choice" and state["choices"][0] == "augment", "choice_unavailable")
        require(state["augmentRerolls"] > 0, "reroll_limit")
        state["augmentRerolls"] -= 1
        state["augmentOffer"] = ["coin", "tonic"]
    elif kind == "scoreboard":
        require(state["view"] == HOME and target.get("board") == HOME, "wrong_board")
        state["scoreboard"] = not state["scoreboard"]
    elif kind in ("camera", "inspect", "ping"):
        require(target.get("board") == state["view"], "wrong_board")
        if kind == "camera":
            camera = target.get("mode")
            require(camera in ("overview", "detail"), "invalid_camera")
            state["camera"] = camera
        else:
            slot = target.get("slot")
            cells = state["cells"] if state["view"] == HOME else dict(SEATS[state["view"]].units)
            require(slot in (SLOTS if state["view"] == HOME else BOARD), "wrong_slot")
            require(kind == "ping" or slot in cells, "empty_source")
            state[kind] = slot
    elif kind in ("lock", "pickup", "use_item", "unequip", "cancel_drag", "roll"):
        require_home(state, target)
        if kind == "lock":
            state["shopLocked"] = not state["shopLocked"]
        elif kind == "pickup":
            require(state["loot"] > 0, "no_loot")
            state["loot"] -= 1
            state["items"] += 1
        elif kind == "use_item":
            require(state["items"] > 0, "no_item")
            state["items"] -= 1
            state["gold"] += 2
        elif kind == "unequip":
            unit = state["cells"].get(target.get("slot"))
            require(unit in state["equipped"], "gear_unavailable")
            del state["equipped"][unit]
            state["gear"] += 1
        elif kind == "cancel_drag":
            require(target.get("from") in state["cells"], "empty_source")
        elif kind == "roll":
            require(state["gold"] >= 2, "insufficient_gold")
            state["gold"] -= 2
            state["rolls"] += 1
            refresh_shop(state)
    else:
        return False
    return True


def apply_action(state, kind, target, scenario):
    require(state["phase"] != "ended", "match_ended")
    full = scenario in MATCH_SCENARIOS
    opening = scenario == OPENING_SCENARIO
    if opening:
        require(state["phase"] != "loading", "loading")
        require(state["phase"] != "pve", "pve_locked")
    if full and apply_match_action(state, kind, target):
        if opening and kind == "choice" and state["phase"] == "planning":
            state["phaseTicks"] = 2
        state["revision"] += 1
        return
    if kind in ("scout", "return"):
        board = target.get("board")
        seats = LEGACY_OPPONENTS if scenario == LEGACY_SCENARIO else SEATS
        require(isinstance(board, str) and (board != HOME and board in seats if kind == "scout" else board == HOME),
                "wrong_board")
        require(state["view"] != board, "already_viewing")
        if full:
            require(board not in state["eliminated"], "seat_eliminated")
            state.update(inspect=None, ping=None, scoreboard=False)
        state["view"] = board
    elif kind in ("move", "sell", "equip", "buy", "roll", "xp"):
        require_home(state, target)
        cells = state["cells"]
        if kind == "move":
            source, destination = target.get("from"), target.get("slot")
            require(source in SLOTS and destination in SLOTS and source != destination, "wrong_slot")
            require(source in cells, "empty_source")
            if full and source in BENCH and destination in BOARD and destination not in cells:
                require(sum(slot in cells for slot in BOARD) < state["level"], "board_full")
            unit = cells.pop(source)
            displaced = cells.get(destination)
            cells[destination] = unit
            if displaced is not None:
                cells[source] = displaced
        elif kind == "sell":
            slot = target.get("slot")
            require(slot in SLOTS and slot in cells, "empty_source")
            sold = cells.pop(slot)
            state["gear"] += int(bool(state["equipped"].pop(sold, None)))
            if opening:
                del state["stars"][sold]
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
            free = free_bench(state)
            if opening:
                require(unit is not None, "sold_out")
                require(type(target.get("offerRevision")) is int
                        and target["offerRevision"] == state["offerRevision"] and target.get("offerId") is not None
                        and target["offerId"] == state["offerIds"][index - 1], "stale_offer")
                require(state["gold"] >= 2, "insufficient_gold")
                grant_unit(state, unit, free)
                state["gold"] -= 2
                state["offers"][index - 1] = None
                state["offerIds"][index - 1] = None
                state["revision"] += 1
                return
            if full:
                require(free is not None, "bench_full")
                require(bool(unit), "sold_out")
                require(state["gold"] >= 2, "insufficient_gold")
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
            if full:
                require(state["level"] < 4, "level_cap")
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
    def __init__(self, frame, scenario=SCENARIO, seed=DEFAULT_SEED):
        if scenario == OPENING_SCENARIO:
            require(type(seed) is int and 0 <= seed <= 999999, "wrong_seed")
        self.state = initial_state(scenario, seed)
        self.scenario = scenario
        self.frame = frame
        self.rows = []
        self.seen = set()
        self.origin = time.monotonic_ns()
        rules = {"patch": MATCH_PATCH, "mode": MATCH_MODE} if scenario in MATCH_SCENARIOS else {}
        if scenario == OPENING_SCENARIO:
            rules["seed"] = seed
        self.record("session", 0, schemaVersion=SCHEMA, scenario=scenario, live="NOT_RUN", **rules)

    def now(self):
        return (time.monotonic_ns() - self.origin) // 1000

    def record(self, event, t_us, **data):
        self.rows.append({"source": "synthetic", "seq": len(self.rows), "tUs": t_us, "type": event, **data})
        return self.rows[-1]

    def timestamp(self, t_us):
        require(self.rows[-1]["type"] != "outcome", "session_closed")
        t_us = max(self.now(), self.rows[-1]["tUs"]) if t_us is None else t_us
        require(type(t_us) is int and t_us >= self.rows[-1]["tUs"], "clock_reversed")
        return t_us

    def perform(self, intent, t_us=None):
        t_us = self.timestamp(t_us)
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
        return self.commit(identity, changed, t_us)

    def tick(self, t_us=None):
        require(self.scenario == OPENING_SCENARIO, "clock_unavailable")
        t_us = self.timestamp(t_us)
        identity = {"id": f"clock-{len(self.rows)}", "actor": "fixture", "kind": "clock", "target": {"board": HOME}}
        self.record("fixture_clock", t_us, **identity)
        changed = deepcopy(self.state)
        try:
            transition = advance_fixture_clock(changed)
        except Rejected as error:
            return self.record("rejected", t_us, **identity, verdict="not_dispatched", reason=str(error))
        changed["revision"] += 1
        return self.commit(identity, changed, t_us, event="effect", transition=transition)

    def commit(self, identity, changed, t_us, event="dispatch", **effect):
        before = self.capture(t_us, identity, "before")
        self.record(event, t_us, **identity, revision=changed["revision"], **effect)
        self.state = changed
        after = self.capture(t_us, identity, "after")
        verdict, reason = observe(identity["kind"], identity["target"], before and before["state"],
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


def verify_replay(rows, *, reference_errors=None):
    session = rows[0]
    scenario = session.get("scenario")
    require(session.get("schemaVersion") == SCHEMA and scenario in (SCENARIO, LEGACY_SCENARIO, *MATCH_SCENARIOS),
            "wrong_schema")
    frames = {row["seq"]: row["state"] for row in rows if row["type"] == "frame"}

    def check_frame(expected, index):
        if index not in frames:
            return None
        require(frames[index] == expected, "frame_state_mismatch")
        return expected

    replay = PlayerSession(check_frame, scenario, session.get("seed"))
    for row in rows[1:]:
        if row["type"] == "intent":
            intent = {key: row[key] for key in ("id", "actor", "kind", "target", "revision", "deadlineUs")}
            replay.perform(intent, row["tUs"])
        elif row["type"] == "fixture_clock":
            replay.tick(row["tUs"])
        elif row["type"] == "outcome":
            replay.record("outcome", row["tUs"], reason=row["reason"], live="NOT_RUN")
    require(len(replay.rows) == len(rows), "timeline_mismatch")
    for recorded, expected in zip(rows, replay.rows):
        if reference_errors is not None and expected["type"] == recorded["type"] == "observed":
            refs = {key: expected[key] for key in ("before", "after")}
            if any(type(recorded.get(key)) is not type(value) or recorded[key] != value
                   for key, value in refs.items()):
                reference_errors.add(expected["seq"])
                recorded = {**recorded, **refs}
        require(recorded == expected, "timeline_mismatch")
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
            try:
                frame_hashes[image] = hashlib.sha256((path / image).read_bytes()).hexdigest()
            except FileNotFoundError:
                continue
    manifest = {"schemaVersion": SCHEMA, "scenario": rows[0]["scenario"], "source": "synthetic", "live": "NOT_RUN",
                "dispatches": sum(row["type"] == "dispatch" for row in rows),
                "timelineSha256": hashlib.sha256(timeline.read_bytes()).hexdigest(),
                "frames": frame_hashes, "replay": "verified", "finalState": replayed}
    if rows[0]["scenario"] in MATCH_SCENARIOS:
        manifest.update(patch=MATCH_PATCH, mode=MATCH_MODE)
    if rows[0]["scenario"] == OPENING_SCENARIO:
        manifest["seed"] = rows[0]["seed"]
    (path / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def frame_integrity(path, digest, state, scenario):
    from PIL import Image, ImageChops
    from player_table import HEIGHT, WIDTH, draw_frame

    try:
        data = path.read_bytes()
    except OSError:
        return "missing_frame"
    if digest != hashlib.sha256(data).hexdigest():
        return "frame_hash_mismatch"
    try:
        with Image.open(BytesIO(data), formats=("PNG",)) as image:
            if image.size != (WIDTH, HEIGHT):
                return "frame_state_mismatch"
            image.load()
            pixels = image.convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return "frame_decode_failed"
    with draw_frame(state, scenario) as expected:
        if ImageChops.difference(pixels, expected.convert("RGBA")).getbbox(alpha_only=False):
            return "frame_state_mismatch"
    return None


def audit_evidence(path):
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    data = (path / "timeline.jsonl").read_bytes()
    require(manifest["schemaVersion"] == SCHEMA and manifest["source"] == "synthetic"
            and manifest["timelineSha256"] == hashlib.sha256(data).hexdigest(), "timeline_hash_mismatch")
    rows = [json.loads(line) for line in data.splitlines()]
    scenario = rows[0]["scenario"]
    reference_errors = set()
    require(manifest["scenario"] == scenario
            and manifest["finalState"] == verify_replay(rows, reference_errors=reference_errors),
            "manifest_replay_mismatch")
    dispatches = sum(row["type"] == "dispatch" for row in rows)
    require(manifest["dispatches"] == dispatches, "manifest_dispatch_mismatch")
    if scenario in MATCH_SCENARIOS:
        require(manifest.get("patch") == MATCH_PATCH and manifest.get("mode") == MATCH_MODE,
                "manifest_rules_mismatch")
    if scenario == OPENING_SCENARIO:
        require(type(manifest.get("seed")) is int and manifest["seed"] == rows[0]["seed"], "manifest_seed_mismatch")
    errors = {}
    for row in rows:
        if row["type"] != "frame":
            continue
        index = row["seq"]
        image = f"frames/{index:04d}.png"
        problem = frame_integrity(path / image, manifest["frames"].get(image), row["state"], scenario)
        if problem:
            errors[index] = problem
    integrity_errors = [{"seq": seq, "reason": reason} for seq, reason in errors.items()]
    integrity_errors.extend({"seq": seq, "reason": "frame_reference_mismatch"} for seq in sorted(reference_errors))
    results = []
    for row in rows:
        if row["type"] not in ("observed", "rejected"):
            continue
        verdict, reason = row["verdict"], row["reason"]
        if row["seq"] in reference_errors:
            verdict, reason = "unknown", "frame_reference_mismatch"
        elif row["type"] == "observed":
            invalid = [errors.get(row[key], "missing_frame" if row[key] is None else None)
                       for key in ("before", "after")]
            if any(invalid):
                verdict, reason = "unknown", next(error for error in invalid if error)
        results.append({**{key: row[key] for key in ("seq", "id", "actor", "kind", "target")},
                        "recordedVerdict": row["verdict"], "verdict": verdict, "reason": reason})
    return {"source": "synthetic", "live": "NOT_RUN", "dispatches": dispatches,
            "replay": "observation_reference_mismatch" if reference_errors else "verified",
            "integrityErrors": integrity_errors, "results": results}
