"""Deterministic macro and combat-aware TFT coach search."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from .belief_search import VALID_EVIDENCE_KINDS, evaluate_macro_actions
from .opponent_tracker import OpponentTracker


_SCHEMA = "tft.sim.hybrid_coach_search.v1"
_ACTIONS = ("hold_econ", "roll_stabilize", "level_up", "pivot_line")


def _finite_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        return isinstance(value, (int, float)) and math.isfinite(float(value))
    except (OverflowError, TypeError, ValueError):
        return False


def _combat_prediction(
    evaluator: Any,
    state: Mapping[str, Any],
    tracker: OpponentTracker | None,
    evidence_kind: str,
) -> Any:
    combat_input = state.get("combat_features") or state
    try:
        predict = getattr(evaluator, "predict", None)
        if callable(predict):
            return predict(combat_input, evidence_kind=evidence_kind)
        if callable(evaluator):
            return evaluator(state, tracker=tracker, evidence_kind=evidence_kind)
    except Exception as exc:
        return {
            "abstained": True,
            "missing_fields": ["combat_evaluator_error"],
            "error": f"{type(exc).__name__}: {exc}",
        }
    return None


def evaluate_hybrid_coach_decision(
    state: Mapping[str, Any],
    tracker: OpponentTracker | None = None,
    *,
    combat_evaluator: Any = None,
    self_player: str = "self",
    now_s: float = 0.0,
    rollouts: int = 128,
    seed: int = 42,
    evidence_kind: str = "unknown",
) -> dict[str, Any]:
    """Evaluate macro actions and optionally adjust them with combat evidence."""
    if evidence_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"evidence_kind must be one of {sorted(VALID_EVIDENCE_KINDS)}")

    base = evaluate_macro_actions(
        state,
        tracker=tracker,
        self_player=self_player,
        now_s=now_s,
        rollouts=rollouts,
        seed=seed,
        evidence_kind=evidence_kind,
    )
    if base.get("abstained") is True:
        return {
            "schema": _SCHEMA,
            "evidence_kind": evidence_kind,
            "unknown_policy": "unknown != 0",
            "abstained": True,
            "best_action": "hold_unknown",
            "action_values": {},
            "combat_assessment": None,
            "combat_unknown": True,
            "rationale": ["missing_required_macro_state"],
            "base_macro_result": base,
            "missing_fields": list(base.get("missing_fields") or []),
            "recommended_scout_targets": list(base.get("recommended_scout_targets") or []),
            "next_opponent_probs": dict(base.get("next_opponent_probs") or {}),
            "value_of_information": base.get("value_of_information"),
        }

    action_values = dict(base["action_values"])
    rationale: list[str] = []
    assessment: dict[str, Any] | None = None
    combat_unknown = True
    adjusted = False

    if combat_evaluator is not None:
        raw_assessment = _combat_prediction(combat_evaluator, state, tracker, evidence_kind)
        if isinstance(raw_assessment, Mapping):
            missing_fields = raw_assessment.get("missing_fields")
            assessment = {
                "abstained": bool(raw_assessment.get("abstained", False)),
                "missing_fields": list(missing_fields) if isinstance(missing_fields, (list, tuple)) else [],
            }
            if isinstance(raw_assessment.get("error"), str):
                assessment["error"] = raw_assessment["error"]

            win_prob = raw_assessment.get("win_prob")
            expected_hp_loss = raw_assessment.get("expected_hp_loss")
            if _finite_number(win_prob):
                assessment["win_prob"] = float(win_prob)
            elif "win_prob" in raw_assessment and raw_assessment.get("win_prob") is None:
                assessment["win_prob"] = None
            if _finite_number(expected_hp_loss):
                assessment["expected_hp_loss"] = float(expected_hp_loss)
            elif "expected_hp_loss" in raw_assessment and raw_assessment.get("expected_hp_loss") is None:
                assessment["expected_hp_loss"] = None

            hp_raw = state.get("hp")
            valid = (
                not bool(raw_assessment.get("abstained", False))
                and _finite_number(hp_raw)
                and _finite_number(win_prob)
                and 0.0 <= float(win_prob) <= 1.0
                and _finite_number(expected_hp_loss)
                and float(expected_hp_loss) >= 0.0
            )
            if valid:
                combat_unknown = False
                win_prob_f = float(win_prob)
                expected_hp_loss_f = float(expected_hp_loss)
                hp = max(0.0, float(hp_raw))
                lethal_risk = max(0.0, min(1.0, expected_hp_loss_f / max(1.0, hp)))

                if win_prob_f < 0.42 or lethal_risk >= 0.25:
                    boost = (1.0 - win_prob_f) * 2.5 + lethal_risk * 4.5
                    if hp <= 35:
                        boost *= 1.5
                    penalty = (1.0 - win_prob_f) * 1.5 + lethal_risk * 3.5
                    action_values["roll_stabilize"] += boost
                    action_values["hold_econ"] -= penalty
                    adjusted = True
                    if lethal_risk >= 0.25:
                        rationale.append("stabilize_lethal_pressure")
                    if win_prob_f < 0.42:
                        rationale.append("weak_board_roll_signal")

                if win_prob_f >= 0.72 and hp >= 40:
                    action_values["hold_econ"] += (win_prob_f - 0.5) * 2.4
                    action_values["level_up"] += (win_prob_f - 0.5) * 1.8
                    adjusted = True
                    rationale.append("strong_board_preserve_econ")

                if not adjusted:
                    rationale.append("neutral_combat_pressure")

    if combat_unknown:
        rationale.append("combat_unknown_macro_only")
        best_action = base["best_action"]
    elif not adjusted:
        best_action = base["best_action"]
    else:
        best_action = max(_ACTIONS, key=action_values.__getitem__)

    return {
        "schema": _SCHEMA,
        "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0",
        "abstained": False,
        "best_action": best_action,
        "action_values": action_values,
        "base_macro_result": base,
        "combat_assessment": assessment,
        "combat_unknown": combat_unknown,
        "missing_fields": list(assessment.get("missing_fields") or []) if assessment else [],
        "value_of_information": base.get("value_of_information"),
        "recommended_scout_targets": list(base.get("recommended_scout_targets") or []),
        "next_opponent_probs": dict(base.get("next_opponent_probs") or {}),
        "rationale": rationale,
    }
