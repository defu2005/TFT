"""Conservative temporal and trait-based champion recovery for VOD frames."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from itertools import combinations_with_replacement
from typing import Any, Mapping, Sequence

SCHEMA_BOARD_SOLVER = "tft.vod.board_solver.v1"
VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})

_MAX_TRAIT_CANDIDATES = 120
_MAX_TRAIT_ASSIGNMENTS = 200_000


def _is_named(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _norm_champ_key(value: str) -> str:
    return value.strip().casefold()


def _phase(frame: Mapping[str, Any]) -> Any:
    return frame.get("combat_phase", frame.get("phase"))


def _sorted_frame_pairs(frames: list[dict[str, Any]]) -> list[tuple[int, dict[str, Any]]]:
    """Order frames by monotonic t_sec if all valid, else global_idx if all valid, else list order."""
    indexed = list(enumerate(frames))
    if all(
        isinstance(f.get("t_sec"), (int, float)) and not isinstance(f.get("t_sec"), bool)
        for f in frames
    ):
        return sorted(indexed, key=lambda pair: (float(pair[1]["t_sec"]), pair[0]))
    if all(
        isinstance(f.get("global_idx"), int) and not isinstance(f.get("global_idx"), bool)
        for f in frames
    ):
        return sorted(indexed, key=lambda pair: (pair[1]["global_idx"], pair[0]))
    return indexed


def _hex(unit: Mapping[str, Any]) -> tuple[int, int] | None:
    location = unit.get("hex")
    if not isinstance(location, Mapping):
        return None
    row, col = location.get("row"), location.get("col")
    if isinstance(row, bool) or isinstance(col, bool) or not isinstance(row, int) or not isinstance(col, int):
        return None
    return row, col


def _board_key(unit: Mapping[str, Any]) -> tuple[Any, int, int] | None:
    location = _hex(unit)
    if location is None:
        return None
    return unit.get("owner"), location[0], location[1]


def _unit_arrays(frame: Mapping[str, Any], field: str) -> list[dict[str, Any]]:
    value = frame.get(field)
    if not isinstance(value, list):
        return []
    return [unit for unit in value if isinstance(unit, dict)]


def _valid_bench_slot(unit: Mapping[str, Any]) -> int | None:
    slot = unit.get("slot")
    if isinstance(slot, bool) or not isinstance(slot, int):
        return None
    return slot


def _temporal_propagation(frames: list[dict[str, Any]]) -> int:
    solved = 0
    ordered = _sorted_frame_pairs(frames)
    for (_, previous), (_, current) in zip(ordered, ordered[1:]):
        prev_phase = _phase(previous)
        cur_phase = _phase(current)
        previous_board = _unit_arrays(previous, "board_units")
        current_board = _unit_arrays(current, "board_units")

        previous_by_key: dict[tuple[Any, int, int], list[dict[str, Any]]] = {}
        current_by_key: dict[tuple[Any, int, int], list[dict[str, Any]]] = {}
        for unit in previous_board:
            key = _board_key(unit)
            if key is not None:
                previous_by_key.setdefault(key, []).append(unit)
        for unit in current_board:
            key = _board_key(unit)
            if key is not None:
                current_by_key.setdefault(key, []).append(unit)

        # Propagate board hex identities only inside stationary phases with unique prior occupancy.
        same_stationary_phase = (
            prev_phase == cur_phase and cur_phase not in ("combat", "carousel")
        )
        if same_stationary_phase:
            for unit in current_board:
                if _is_named(unit.get("champion")):
                    continue
                key = _board_key(unit)
                if key is None:
                    continue
                prior = previous_by_key.get(key, [])
                named = [item for item in prior if _is_named(item.get("champion"))]
                if len(prior) == 1 and len(named) == 1:
                    unit["champion"] = named[0]["champion"]
                    unit["provenance"] = "temporal_track"
                    unit["confidence"] = 0.85
                    solved += 1

            # Adjacent step tracking only allowed if the current hex was PREVIOUSLY EMPTY
            # and the source hex is NOW EMPTY (prevents duplicating stationary/sold neighbors).
            remaining = [
                unit for unit in current_board
                if not _is_named(unit.get("champion"))
                and _board_key(unit) is not None
                and _board_key(unit) not in previous_by_key
            ]
            departed_named = [
                old for old in previous_board
                if _is_named(old.get("champion"))
                and _board_key(old) is not None
                and _board_key(old) not in current_by_key
            ]
            candidates: dict[int, list[dict[str, Any]]] = {}
            for unit in remaining:
                owner, row, col = _board_key(unit)  # type: ignore[misc]
                nearby = [
                    old for old in departed_named
                    if old.get("owner") == owner
                    and (old_hex := _hex(old)) is not None
                    and abs(old_hex[0] - row) + abs(old_hex[1] - col) == 1
                ]
                if len(nearby) == 1:
                    candidates[id(unit)] = nearby
            for unit in remaining:
                prior = candidates.get(id(unit), [])
                if len(prior) != 1:
                    continue
                old = prior[0]
                other_targets = [
                    candidate for candidate in remaining
                    if candidate is not unit and old in candidates.get(id(candidate), [])
                ]
                if not other_targets:
                    unit["champion"] = old["champion"]
                    unit["provenance"] = "temporal_track"
                    unit["confidence"] = 0.85
                    solved += 1

        # Unique bench slot propagation across frames (requires unique non-None slot occupancy).
        previous_bench_by_slot: dict[int, list[dict[str, Any]]] = {}
        for unit in _unit_arrays(previous, "bench_units"):
            slot = _valid_bench_slot(unit)
            if slot is not None:
                previous_bench_by_slot.setdefault(slot, []).append(unit)

        for unit in _unit_arrays(current, "bench_units"):
            if _is_named(unit.get("champion")):
                continue
            slot = _valid_bench_slot(unit)
            if slot is None:
                continue
            prior_slot_units = previous_bench_by_slot.get(slot, [])
            if len(prior_slot_units) == 1 and _is_named(prior_slot_units[0].get("champion")):
                unit["champion"] = prior_slot_units[0]["champion"]
                unit["provenance"] = "temporal_track"
                unit["confidence"] = 0.85
                solved += 1

        # Unambiguous single shop purchase -> single newly occupied non-None bench/board slot.
        previous_shops = {slot.get("slot"): slot for slot in _unit_arrays(previous, "shop_slots") if slot.get("slot") is not None}
        new_purchases: list[dict[str, Any]] = []
        for slot in _unit_arrays(current, "shop_slots"):
            old = previous_shops.get(slot.get("slot"))
            if slot.get("purchased") is True and (old is None or old.get("purchased") is not True):
                if _is_named(slot.get("champion")):
                    new_purchases.append(slot)

        if len(new_purchases) == 1:
            old_bench_slots = {_valid_bench_slot(u) for u in _unit_arrays(previous, "bench_units") if _valid_bench_slot(u) is not None}
            new_unnamed: list[dict[str, Any]] = [
                unit for unit in _unit_arrays(current, "bench_units")
                if (_valid_bench_slot(unit) is not None)
                and _valid_bench_slot(unit) not in old_bench_slots
                and not _is_named(unit.get("champion"))
            ]
            old_board_keys = {_board_key(u) for u in previous_board if _board_key(u) is not None}
            new_unnamed.extend(
                unit for unit in current_board
                if unit.get("owner") == "self"
                and _board_key(unit) is not None
                and _board_key(unit) not in old_board_keys
                and not _is_named(unit.get("champion"))
            )
            if len(new_unnamed) == 1:
                new_unnamed[0]["champion"] = new_purchases[0]["champion"]
                new_unnamed[0]["provenance"] = "shop_purchase_track"
                new_unnamed[0]["confidence"] = 0.90
                solved += 1
    return solved


def _normalized_trait_map(
    champion_traits: Mapping[str, Sequence[str]],
) -> tuple[dict[str, frozenset[str]], dict[str, str]]:
    """Return (casefold_champ -> trait_set, casefold_champ -> canonical_display_name)."""
    trait_map: dict[str, frozenset[str]] = {}
    display_map: dict[str, str] = {}
    for champion, traits in champion_traits.items():
        if not isinstance(champion, str) or not champion.strip() or isinstance(traits, (str, bytes)):
            continue
        key = _norm_champ_key(champion)
        try:
            trait_map[key] = frozenset(
                trait.strip().casefold() for trait in traits
                if isinstance(trait, str) and trait.strip()
            )
            display_map[key] = champion.strip()
        except TypeError:
            continue
    return trait_map, display_map


def _trait_propagation(
    frames: list[dict[str, Any]],
    champion_traits: Mapping[str, Sequence[str]],
) -> int:
    trait_map, display_map = _normalized_trait_map(champion_traits)
    solved = 0
    for frame in frames:
        board = _unit_arrays(frame, "board_units")
        trait_rows = frame.get("traits")
        if not board or not isinstance(trait_rows, list):
            continue
        observed: dict[str, int] = {}
        for trait in trait_rows:
            if not isinstance(trait, Mapping):
                continue
            name, count = trait.get("name"), trait.get("count")
            if isinstance(name, str) and isinstance(count, int) and not isinstance(count, bool) and count > 0:
                observed[name.strip().casefold()] = count
        if not observed:
            continue

        self_units = [unit for unit in board if unit.get("owner") == "self"]
        unknown = [unit for unit in self_units if not _is_named(unit.get("champion"))]
        if not unknown:
            continue

        # Only consider candidates sharing observed traits AND not introducing extra unknown traits
        # beyond already-known species + observed trait set (closed-world consistency).
        known_species_keys = {_norm_champ_key(unit["champion"]) for unit in self_units if _is_named(unit.get("champion"))}
        allowed_traits = set(observed)
        for kkey in known_species_keys:
            allowed_traits.update(trait_map.get(kkey, frozenset()))

        candidates = sorted(
            ckey for ckey, traits in trait_map.items()
            if traits.intersection(observed) and traits.issubset(allowed_traits)
        )
        candidate_display = [display_map[c] for c in candidates]
        if not candidates or len(unknown) > 6 or len(candidates) > _MAX_TRAIT_CANDIDATES:
            for unit in unknown:
                unit["candidate_champions"] = candidate_display
            continue

        # Enumerate unordered multisets (much faster than ordered Cartesian product!).
        k = len(unknown)
        # Rough upper bound check C(n+k-1, k)
        n = len(candidates)
        comb_count = 1
        for i in range(1, k + 1):
            comb_count = comb_count * (n + k - i) // i
            if comb_count > _MAX_TRAIT_ASSIGNMENTS:
                break
        if comb_count > _MAX_TRAIT_ASSIGNMENTS:
            for unit in unknown:
                unit["candidate_champions"] = candidate_display
            continue

        valid_multisets: list[tuple[str, ...]] = []
        for assignment in combinations_with_replacement(candidates, k):
            species = known_species_keys.union(assignment)
            counts = Counter(trait for name in species for trait in trait_map.get(name, frozenset()))
            if all(counts.get(trait, 0) == count for trait, count in observed.items()):
                valid_multisets.append(assignment)

        if not valid_multisets:
            for unit in unknown:
                unit["candidate_champions"] = candidate_display
            continue

        all_possible = sorted({display_map[c] for sol in valid_multisets for c in sol})
        for unit in unknown:
            unit["candidate_champions"] = all_possible

        # Unambiguous per-unit assignment holds ONLY when there is 1 unknown slot OR
        # every valid multiset consists purely of identical clones of the same champion!
        if len(valid_multisets) == 1 and len(set(valid_multisets[0])) == 1:
            unique_name = display_map[valid_multisets[0][0]]
            for unit in unknown:
                unit["champion"] = unique_name
                unit["provenance"] = "trait_csp"
                unit["confidence"] = 0.92
                solved += 1
    return solved


def solve_board_champions(
    frames: Sequence[Mapping[str, Any]],
    *,
    champion_traits: Mapping[str, Sequence[str]] | None = None,
    evidence_kind: str = "unknown",
) -> dict[str, Any]:
    """Return a deep-copied frame set enriched only by unambiguous evidence."""
    if evidence_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"evidence_kind must be one of {sorted(VALID_EVIDENCE_KINDS)}")
    enriched = [dict(frame) for frame in deepcopy(list(frames))]

    units_before = [
        unit for frame in enriched
        for field in ("board_units", "bench_units")
        for unit in _unit_arrays(frame, field)
    ]
    originally_named = sum(_is_named(unit.get("champion")) for unit in units_before)
    solved_temporal = _temporal_propagation(enriched)
    solved_traits = _trait_propagation(enriched, champion_traits) if champion_traits is not None else 0
    units_after = [
        unit for frame in enriched
        for field in ("board_units", "bench_units")
        for unit in _unit_arrays(frame, field)
    ]
    total = len(units_after)
    named_after = sum(_is_named(unit.get("champion")) for unit in units_after)
    before_rate = originally_named / total if total else None
    after_rate = named_after / total if total else None
    return {
        "schema": SCHEMA_BOARD_SOLVER,
        "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0",
        "stats": {
            "total_units": total,
            "originally_named": originally_named,
            "solved_by_temporal": solved_temporal,
            "solved_by_trait_csp": solved_traits,
            "remaining_unknown": total - named_after,
            "named_rate_before": before_rate,
            "named_rate_after": after_rate,
        },
        "frames": enriched,
    }
