"""Read-only opponent lobby and scouting summaries for TFT decisions.

All unknown information stays explicit. In particular, an unknown star level
contributes a conservative one-copy lower bound and is never treated as zero.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def _key(value: str) -> str:
    return value.strip().casefold()


def _player_label(value: str) -> str:
    return value.strip()


def _unit_champion(unit: dict[str, Any]) -> Any:
    if "champion" in unit:
        return unit.get("champion")
    return unit.get("champion_id")


def _star_copies(star: Any) -> tuple[int, bool]:
    if star is None or isinstance(star, bool):
        return 1, True
    try:
        level = int(star)
    except (TypeError, ValueError):
        return 1, True
    return ({1: 1, 2: 3, 3: 9}.get(level, 1), level not in (1, 2, 3))


def _trait_name(trait: Any) -> str | None:
    if isinstance(trait, str):
        value = trait
    elif isinstance(trait, dict):
        value = trait.get("trait", trait.get("name", trait.get("trait_id")))
    else:
        return None
    if value is None:
        return None
    return str(value).strip()


def predict_next_opponents(
    self_player: str,
    recent_opponents: Sequence[str],
    alive_players: Sequence[str],
) -> dict[str, float]:
    """Return a deterministic uniform estimate over eligible next opponents.

    TFT's recent-opponent exclusion leaves two choices at four alive players,
    one at three, and one or more at five or more. With five or more alive,
    exclude up to the last three distinct recent opponents, but always leave at
    least one candidate. At four or three alive, exclude only the last distinct
    opponent; at two alive there is no exclusion. If history names every
    candidate, the same leave-one rule applies, so the result is never empty
    when another player is alive. Duplicate and differently-cased history
    entries do not consume extra exclusion slots. Probabilities are uniform.
    """
    self_key = _key(self_player)
    seen_candidates: set[str] = set()
    candidates: list[str] = []
    seen_alive: set[str] = set()
    for player in alive_players:
        pkey = _key(player)
        if not pkey or pkey in seen_alive:
            continue
        seen_alive.add(pkey)
        if pkey != self_key and pkey not in seen_candidates:
            seen_candidates.add(pkey)
            candidates.append(player)
    if not candidates:
        return {}

    n_alive = len(seen_alive)
    if n_alive <= 2:
        max_exclude = 0
    elif n_alive <= 4:
        max_exclude = 1
    else:
        max_exclude = min(3, len(candidates) - 1)

    candidate_keys = {_key(p) for p in candidates}
    excluded: set[str] = set()
    for opponent in reversed(recent_opponents):
        opponent_key = _key(opponent)
        if opponent_key in candidate_keys and opponent_key not in excluded:
            if len(excluded) >= max_exclude:
                break
            excluded.add(opponent_key)
    eligible = [p for p in candidates if _key(p) not in excluded]
    if not eligible:
        eligible = candidates[:1]
    probability = 1.0 / len(eligible)
    return {p: probability for p in eligible}


class OpponentTracker:
    """Keep advisory-only lobby, scouting, and combat observations."""

    def __init__(self) -> None:
        self.players: dict[str, dict[str, Any]] = {}
        self.recent_opponents: list[str] = []

    def _state(self, player: str) -> dict[str, Any]:
        key = _key(player)
        if key not in self.players:
            self.players[key] = {
                "player": _player_label(player),
                "hp": None,
                "eliminated": False,
                "is_self": False,
                "last_lobby_seen_s": None,
                "last_scouted_s": None,
                "stage": None,
                "units": [],
                "bench_units": [],
                "traits": [],
                "combat_history": [],
            }
        return self.players[key]

    def ingest_lobby_hp(
        self,
        lobby_hp: list[dict[str, Any]],
        *,
        t_sec: float,
        stage: str | None = None,
    ) -> None:
        """Update HP and self identity from a lobby snapshot."""
        for entry in lobby_hp:
            player = entry.get(
                "player",
                entry.get("player_name", entry.get("name", entry.get("player_id", entry.get("id")))),
            )
            if player is None:
                continue
            label = str(player)
            state = self._state(label)
            raw_hp = entry.get("hp")
            hp: int | None
            if raw_hp is None or isinstance(raw_hp, bool):
                hp = None
            else:
                try:
                    hp = int(raw_hp)
                except (TypeError, ValueError):
                    hp = None
            state["hp"] = hp
            if hp is not None:
                state["eliminated"] = hp <= 0
            if "is_self" in entry:
                state["is_self"] = bool(entry["is_self"])
            state["last_lobby_seen_s"] = float(t_sec)
            if stage is not None:
                state["stage"] = stage

    def ingest_scout_observation(
        self,
        player: str,
        *,
        t_sec: float,
        stage: str | None = None,
        units: list[dict[str, Any]] | None = None,
        traits: list[dict[str, Any]] | None = None,
        bench_units: list[dict[str, Any]] | None = None,
    ) -> None:
        """Replace the last scouted board and bench snapshot for a player."""
        state = self._state(player)
        state["units"] = [dict(unit) for unit in (units or [])]
        state["bench_units"] = [dict(unit) for unit in (bench_units or [])]
        state["traits"] = [dict(trait) if isinstance(trait, dict) else trait for trait in (traits or [])]
        state["last_scouted_s"] = float(t_sec)
        if stage is not None:
            state["stage"] = stage

    def record_combat(
        self,
        opponent: str,
        *,
        t_sec: float,
        stage: str | None = None,
        outcome: str | None = None,
    ) -> None:
        """Append a faced opponent to this tracker's combat history."""
        label = _player_label(opponent)
        state = self._state(label)
        record = {"opponent": label, "t_sec": float(t_sec), "stage": stage, "outcome": outcome}
        self.recent_opponents.append(label)
        state["combat_history"].append(record)

    def get_contested_counts(
        self,
        champion_id: str,
        *,
        now_s: float,
        max_staleness_s: float = 120.0,
        include_self: bool = False,
        self_player: str | None = None,
    ) -> dict[str, Any]:
        """Count known copies and conservative lower bounds for one champion."""
        target = champion_id.strip().casefold()
        self_key = _key(self_player) if self_player is not None else None
        known_copies = 0
        min_total_copies = 0
        star_unknown_count = 0
        holders: list[dict[str, Any]] = []
        stale_players: list[str] = []

        for key, state in self.players.items():
            is_self_row = state["is_self"] or (self_key is not None and key == self_key)
            if state["eliminated"] or (is_self_row and not include_self):
                continue
            seen = state["last_scouted_s"]
            if seen is None or float(now_s) - seen > max_staleness_s:
                stale_players.append(state["player"])
                continue
            player_copies = 0
            player_unknown = 0
            matching_units = 0
            for unit in [*state["units"], *state["bench_units"]]:
                champion = _unit_champion(unit)
                if champion is None or str(champion).strip().casefold() != target:
                    continue
                copies, unknown = _star_copies(unit.get("star"))
                player_copies += copies
                matching_units += 1
                if unknown:
                    player_unknown += 1
            if matching_units:
                estimated_exact = player_copies if player_unknown == 0 else None
                known_for_player = player_copies if player_unknown == 0 else player_copies - player_unknown
                known_copies += known_for_player
                min_total_copies += player_copies
                star_unknown_count += player_unknown
                holders.append({
                    "player": state["player"],
                    "copies": player_copies,
                    "known_copies": known_for_player,
                    "star_unknown_count": player_unknown,
                    "exact_known": player_unknown == 0,
                    "units": matching_units,
                    "estimated_exact_copies": estimated_exact,
                })

        return {
            "champion": champion_id,
            "known_copies": known_copies,
            "min_total_copies": min_total_copies,
            "star_unknown_count": star_unknown_count,
            "exact_known": star_unknown_count == 0,
            "holders": holders,
            "stale_excluded": len(stale_players),
            "stale_players": sorted(stale_players, key=str.casefold),
            "unknown_policy": "unknown != 0",
        }

    def predict_next_opponents(
        self,
        self_player: str,
        recent_opponents: Sequence[str],
        alive_players: Sequence[str],
    ) -> dict[str, float]:
        """Method form of :func:`predict_next_opponents`."""
        return predict_next_opponents(self_player, recent_opponents, alive_players)

    def summarize_lobby_pressure(
        self,
        self_player: str,
        self_traits: Sequence[str] | Sequence[dict[str, Any]],
        self_targets: Sequence[str],
        *,
        now_s: float,
        max_staleness_s: float = 120.0,
    ) -> dict[str, Any]:
        """Summarize contest risk, trait overlap, and useful scouting choices."""
        self_key = _key(self_player)
        alive = [state["player"] for key, state in self.players.items()
                 if not state["eliminated"] and not state["is_self"] and key != self_key]
        alive_with_self = [self_player] + alive
        probabilities = self.predict_next_opponents(
            self_player,
            self.recent_opponents,
            alive_with_self,
        )

        target_counts = [
            self.get_contested_counts(
                target,
                now_s=now_s,
                max_staleness_s=max_staleness_s,
                include_self=False,
                self_player=self_player,
            )
            for target in self_targets
        ]
        target_holder_keys: set[str] = set()
        for result in target_counts:
            target_holder_keys.update(_key(holder["player"]) for holder in result["holders"])
        if len(target_holder_keys) >= 2:
            contested_risk = "high"
        elif target_holder_keys:
            contested_risk = "medium"
        else:
            contested_risk = "low"

        own_traits = {_key(name) for item in self_traits if (name := _trait_name(item))}
        trait_overlap: list[dict[str, Any]] = []
        for key, state in self.players.items():
            if key == self_key or state["is_self"] or state["eliminated"]:
                continue
            seen = state["last_scouted_s"]
            if seen is None or float(now_s) - seen > max_staleness_s:
                continue
            opponent_traits = {
                _key(name) for item in state["traits"] if (name := _trait_name(item))
            }
            shared = sorted(own_traits & opponent_traits)
            if shared:
                trait_overlap.append({"player": state["player"], "traits": shared})

        ranked_alive = [
            (key, state) for key, state in self.players.items()
            if key != self_key and not state["is_self"] and not state["eliminated"]
        ]

        def scout_rank(item: tuple[str, dict[str, Any]]) -> tuple[float, float, float, str]:
            key, state = item
            seen = state["last_scouted_s"]
            unscouted = seen is None
            age = float("inf") if unscouted else max(0.0, float(now_s) - seen)
            probability = probabilities.get(state["player"], 0.0)
            return (0.0 if unscouted else 1.0, -age, -probability, key)

        ranked_alive.sort(key=scout_rank)
        return {
            "contested_risk": contested_risk,
            "contested_counts": target_counts,
            "trait_overlap": sorted(trait_overlap, key=lambda item: _key(item["player"])),
            "next_opponent_probs": probabilities,
            "recommended_scout_targets": [state["player"] for _, state in ranked_alive],
        }
