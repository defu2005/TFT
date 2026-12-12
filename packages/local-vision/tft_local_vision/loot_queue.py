"""Multi-target loot pickup queue: pure decisions over per-frame loot observations.

The queue does not capture frames, move the mouse or read window-student state. Dispatch permission comes only from
the registry's dispatch flag; shadow classes are tracked for logs and never take the in-flight slot.
"""

import copy
from math import dist

REFERENCE_WIDTH = 1920
WEIGHTS = {"prismatic": 1.0, "gold": .9, "blue": .8, "white_gray": .7, "component": .6, "loose_coin": .5}
# Off-centre click offsets at 1920 scale, same waypoints as window-student's loot_walk_point.
RELOCATIONS = ((0, 0), (0, 24), (26, 12), (-26, 12))
BOUNDS = (460, 220, 1320, 680)  # left, top, right, bottom at 1920 scale


def default_config(**overrides):
    config = dict(receipt_timeout_ms=3000, id_radius=12, merge_radius=9, tomb_ms=4000, stale_ms=6000,
                  max_candidates=8, max_attempts=3, max_skips=4, width=REFERENCE_WIDTH)
    unknown = set(overrides) - set(config)
    if unknown:
        raise ValueError(f"Unknown loot queue option: {sorted(unknown)[0]}")
    config.update(overrides)
    if not (0 < config["max_attempts"] <= len(RELOCATIONS) and config["receipt_timeout_ms"] > 0
            and config["id_radius"] > config["merge_radius"] > 0 and config["max_skips"] >= 1):
        raise ValueError("Invalid loot queue configuration")
    return config


def new_state(config=None):
    return {"config": default_config(**(config or {})), "tracks": {}, "tombs": [], "next": 1, "flight": None,
            "t": None, "log": []}


def enumerate_candidates(registry, frame, *, limit=8, merge_radius=9):
    """List every calibrated loot peak in one frame, or None when any class cannot be read.

    Uses LootTemplate.observe with allow_multiple=True and excludes each accepted point before searching again. Peaks
    closer than merge_radius (1920 scale) to a kept peak are duplicates of the same glyph and are dropped.
    """
    scale = frame.width / REFERENCE_WIDTH
    found = []
    for template, enabled in registry.templates:
        if frame.size != template.size:
            return None
        points, kept = [], []
        for _ in range(3 * limit):
            if len(kept) >= limit:
                break
            state, candidate = template.observe(frame, allow_multiple=True, excluded=tuple(points))
            if state == "unknown":
                return None
            if state != "visible":
                break
            points.append(candidate["point"])
            if any(dist(candidate["point"], item["point"]) <= merge_radius * scale for item in kept):
                continue
            kept.append(dict(candidate, kind=template.kind, dispatchable=bool(enabled)))
        found.extend(kept)
    return found


def observation(registry, frame, hud, *, t, same_round=True, inventory=None, limit=8):
    """Build one observation record from a frame and its HUD reading."""
    candidates = enumerate_candidates(registry, frame, limit=limit)
    clear = candidates is not None
    return dict(t=t, view="clear" if clear else "unclear", candidates=candidates or [], hud=hud or {},
                sameRound=same_round, inventory=None if inventory is None else tuple(inventory), width=frame.width)


def advance(state, obs, receipts=None):
    """Return (state, decision) after one observation. The input state is not modified."""
    state = copy.deepcopy(state)
    cfg, t = state["config"], obs["t"]
    if state["t"] is not None and t < state["t"]:
        raise ValueError("Loot observation time went backwards")
    state["t"] = t
    settled = []
    flight = state["flight"]
    for ack in receipts or ():
        if flight and ack.get("track") == flight["track"] and flight["acked"] is None:
            flight["acked"] = ack["t"]
    if obs.get("sameRound") is False:
        if state["flight"]:
            _settle(state, "ambiguous_round", settled, retire=False)
        state["tracks"].clear()
        return state, dict(type="wait", reason="round_changed", settled=settled)
    if obs["view"] != "clear":
        flight = state["flight"]
        if flight and t - flight["sent"] >= 2 * cfg["receipt_timeout_ms"]:
            _settle(state, "uncertain_timeout", settled, retire=False)
        return state, dict(type="wait", reason="view_unclear", settled=settled)
    scale = obs.get("width", cfg["width"]) / REFERENCE_WIDTH
    hud = obs.get("hud") or {}
    _associate(state, obs["candidates"], t, scale)
    if state["flight"]:
        _check_flight(state, obs, hud, t, settled)
    if state["flight"]:
        return state, dict(type="wait", reason="in_flight", settled=settled)
    if settled:
        # One action per frame: a frame that settles a pickup does not also dispatch the next one.
        return state, dict(type="wait", reason="settled", settled=settled)
    decision = _dispatch(state, obs, hud, t, scale)
    decision["settled"] = settled
    return state, decision


def _associate(state, candidates, t, scale):
    cfg, tracks = state["config"], state["tracks"]
    radius = cfg["id_radius"] * scale
    near = {tid: [i for i, c in enumerate(candidates) if c["kind"] == tr["kind"]
                  and dist(c["point"], tr["point"]) <= radius] for tid, tr in tracks.items()}
    claimed = {}
    for tid, indexes in near.items():
        for i in indexes:
            claimed.setdefault(i, []).append(tid)
    flight_track = state["flight"]["track"] if state["flight"] else None
    for tid, tr in list(tracks.items()):
        indexes = near[tid]
        tr["ambiguous"] = len(indexes) > 1 or any(len(claimed[i]) > 1 for i in indexes)
        if tr["ambiguous"]:
            continue
        if indexes:
            tr["point"] = candidates[indexes[0]]["point"]
            tr["visible"] += 1
            tr["absent"] = 0
            tr["seen"] = t
        else:
            tr["visible"] = 0
            tr["absent"] += 1
    for i, c in enumerate(candidates):
        if i in claimed or _tombstoned(state, c, radius, t):
            continue
        tid = f"t{state['next']}"
        state["next"] += 1
        tracks[tid] = dict(id=tid, kind=c["kind"], point=list(c["point"]), dispatchable=c["dispatchable"], first=t,
                           seen=t, last_pick=None, attempts=0, skips=0, visible=1, absent=0, ambiguous=False)
    for tid, tr in list(tracks.items()):
        if tid != flight_track and tr["absent"] >= 3 and t - tr["seen"] > cfg["stale_ms"]:
            _retire(state, tr, t, reason="stale")


def _tombstoned(state, candidate, radius, t):
    return any(tb["kind"] == candidate["kind"] and tb["until"] > t and dist(tb["point"], candidate["point"]) <= radius
               for tb in state["tombs"])


def _retire(state, tr, t, *, reason):
    state["tracks"].pop(tr["id"], None)
    state["tombs"] = [tb for tb in state["tombs"] if tb["until"] > t]
    state["tombs"].append(dict(kind=tr["kind"], point=list(tr["point"]), until=t + state["config"]["tomb_ms"]))
    state["log"].append(dict(track=tr["id"], retired=reason, t=t))


def _settle(state, status, settled, *, retire, **extra):
    flight = state["flight"]
    tr = state["tracks"].get(flight["track"])
    event = dict(track=flight["track"], status=status, sent=flight["sent"], t=state["t"], **extra)
    if tr is not None and retire:
        _retire(state, tr, state["t"], reason=status)
    state["flight"] = None
    settled.append(event)
    state["log"].append(event)


def _check_flight(state, obs, hud, t, settled):
    cfg, flight = state["config"], state["flight"]
    tr = state["tracks"].get(flight["track"])
    if hud.get("hudDetected") is True and type(hud.get("gold")) is int:
        economy = (hud.get("level"), hud.get("xp"))
        if economy != flight["economy"]:
            _settle(state, "ambiguous_reward", settled, retire=True)
            return
        gain = hud["gold"] - flight["gold"] if hud["gold"] > flight["gold"] else None
    else:
        gain = None
    stable_gain = gain is not None and gain == flight["prev_gain"]
    flight["prev_gain"] = gain
    added = _inventory_added(flight, obs.get("inventory"))
    stable_slot = added is not None and added == flight["prev_slot"]
    flight["prev_slot"] = added
    if stable_gain:
        if tr and tr["kind"] == "loose_coin":
            # Same rule as PickupReceipt: a loose coin's gold is observed but not verified as its reward.
            _settle(state, "gold_source_unverified", settled, retire=True, goldObservedDelta=gain)
        else:
            _settle(state, "picked_gold", settled, retire=True, goldDelta=gain)
        return
    if stable_slot:
        _settle(state, "picked_inventory", settled, retire=True, inventorySlotAdded=added)
        return
    if t < flight["deadline"]:
        return
    if flight["acked"] is None:
        _settle(state, "dispatch_unacknowledged", settled, retire=False)
    elif tr is None or tr["absent"] >= 2:
        _settle(state, "target_disappeared", settled, retire=True)
    elif tr["visible"] >= 2 and not tr["ambiguous"]:
        if tr["attempts"] + 1 < cfg["max_attempts"]:
            tr["attempts"] += 1
            _settle(state, "no_observed_effect", settled, retire=False)
        else:
            _settle(state, "no_effect_exhausted", settled, retire=True)
    elif t - flight["sent"] >= 2 * cfg["receipt_timeout_ms"]:
        # Evidence stayed ambiguous for twice the window; release the slot without counting an attempt.
        _settle(state, "uncertain_timeout", settled, retire=False)


def _inventory_added(flight, inventory):
    if inventory is None or flight["inv_before"] is None:
        return None
    before, after = set(flight["inv_before"]), set(inventory)
    if before <= after and len(after - before) == 1:
        return (after - before).pop()
    return None


def _relocated(point, attempt, scale):
    if attempt == 0:
        # The first click is the tracked centre; only off-centre waypoints are bounded (as in loot_walk_point).
        return [round(point[0]), round(point[1])]
    dx, dy = RELOCATIONS[attempt]
    x, y = point[0] + dx * scale, point[1] + dy * scale
    left, top, right, bottom = (edge * scale for edge in BOUNDS)
    if left <= x <= right and top <= y <= bottom:
        return [round(x), round(y)]
    return None


def _dispatch(state, obs, hud, t, scale):
    cfg = state["config"]
    if hud.get("hudDetected") is not True or type(hud.get("gold")) is not int or type(hud.get("level")) is not int \
            or not isinstance(hud.get("xp"), dict):
        return dict(type="wait", reason="no_hud_baseline")
    eligible = []
    for tr in list(state["tracks"].values()):
        # A target must persist for two consecutive matched frames before it can be clicked.
        if not tr["dispatchable"] or tr["ambiguous"] or tr["absent"] or tr["visible"] < 2 \
                or tr["attempts"] >= cfg["max_attempts"]:
            continue
        point = _relocated(tr["point"], tr["attempts"], scale)
        if point is None:
            continue
        if tr["attempts"] and any(dist(c["point"], point) <= cfg["id_radius"] * scale for c in obs["candidates"]):
            # Another item sits on the off-centre waypoint: do not click it, and do not keep relocating this target.
            _retire(state, tr, t, reason="relocation_blocked")
            continue
        eligible.append((tr, point))
    if not eligible:
        return dict(type="idle")

    def priority(item):
        tr = item[0]
        waited = (t - (tr["last_pick"] if tr["last_pick"] is not None else tr["first"])) / 1000
        return (tr["skips"] >= cfg["max_skips"], WEIGHTS.get(tr["kind"], .5) + .1 * waited, -int(tr["id"][1:]))

    chosen, point = max(eligible, key=priority)
    for tr, _ in eligible:
        if tr is not chosen:
            tr["skips"] += 1
    chosen["skips"] = 0
    chosen["last_pick"] = t
    chosen["visible"] = 0
    chosen["absent"] = 0
    state["flight"] = dict(track=chosen["id"], sent=t, deadline=t + cfg["receipt_timeout_ms"], gold=hud["gold"],
                           economy=(hud["level"], hud["xp"]),
                           inv_before=obs.get("inventory"), prev_gain=None, prev_slot=None, acked=None)
    return dict(type="click", track=chosen["id"], point=point, attempt=chosen["attempts"])
