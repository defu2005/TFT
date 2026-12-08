"""Pure Python combat outcome features and prediction for TFT VOD frames."""

from __future__ import annotations

import math
import random
import re
from typing import Any, Mapping

VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})
UNKNOWN_POLICY = "unknown != 0"
_SCHEMA = "tft.sim.combat_prediction.v1"
_FEATURES = (
    "self_unit_count", "enemy_unit_count", "self_star_sum", "enemy_star_sum",
    "self_item_count", "enemy_item_count", "self_trait_count", "self_level",
    "stage_num", "round_num", "hp_before",
)
_STAGE_RE = re.compile(r"^\s*(\d+)\s*[-/]\s*(\d+)\s*$")


def _validate_evidence(evidence_kind: str) -> None:
    if not isinstance(evidence_kind, str) or evidence_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"evidence_kind must be one of {sorted(VALID_EVIDENCE_KINDS)}")


def _guard_source_strings(value: Any) -> None:
    if isinstance(value, str):
        _guard_source_string(value)
    elif isinstance(value, (bytes, bytearray)):
        _guard_source_string(value.decode("utf-8", errors="ignore"))
    elif isinstance(value, Mapping):
        for key, item in value.items():
            _guard_source_strings(key)
            _guard_source_strings(item)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            _guard_source_strings(item)
    elif hasattr(value, "__fspath__"):
        _guard_source_string(str(value))


def _guard_source_string(value: Any) -> None:
    if value is None:
        return
    text = str(value) if (isinstance(value, str) or hasattr(value, "__fspath__")) else None
    if text is not None and re.search(r"holdout[-_]sealed", text, re.IGNORECASE):
        raise ValueError("holdout-sealed sources are not permitted")


def _finite_number(value: Any, *, min_val: float | None = None, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("value must be a finite number")
    try:
        out = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("value must be a finite number") from exc
    if not math.isfinite(out):
        raise ValueError("value must be a finite number")
    if positive and out <= 0.0:
        raise ValueError("value must be positive")
    if min_val is not None and out < min_val:
        raise ValueError(f"value must be >= {min_val}")
    return out


def _pos_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _stage_parts(value: Any) -> tuple[int, int] | None:
    if not isinstance(value, str):
        return None
    match = _STAGE_RE.match(value)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _owner(unit: Mapping[str, Any]) -> str:
    return str(unit.get("owner", "self")).strip().casefold()


def _unit_summary(units: list[Any], *, raw_empty_ok: bool = False) -> tuple[int, int | None, int | None]:
    if not units:
        return (0, 0, 0) if raw_empty_ok else (0, None, None)
    stars: list[int] = []
    items = 0
    star_known = True
    items_known = True
    for unit in units:
        if not isinstance(unit, Mapping):
            star_known = False
            items_known = False
            continue
        star = _int_or_none(unit.get("star"))
        if star is None:
            star_known = False
        else:
            stars.append(star)
        raw_items = unit.get("items")
        if isinstance(raw_items, (list, tuple)):
            items += len(raw_items)
        else:
            items_known = False
    return len(units), sum(stars) if star_known else None, items if items_known else None


def extract_combat_features(frame: Mapping[str, Any]) -> dict[str, Any]:
    """Extract observable values without replacing unknowns with numeric zero."""
    if not isinstance(frame, Mapping):
        raise TypeError("frame must be a mapping")
    _guard_source_strings(frame)
    raw_board = frame.get("board_units")
    board_is_list = isinstance(raw_board, list)
    board = raw_board if board_is_list else []
    self_units = [u for u in board if isinstance(u, Mapping) and _owner(u) == "self"]
    enemy_units_from_board = [u for u in board if isinstance(u, Mapping) and _owner(u) != "self"]
    self_count, self_stars, self_items = _unit_summary(self_units)

    enemy_raw = frame.get("enemy_units", frame.get("enemy_board_units"))
    if enemy_units_from_board:
        enemy_units = enemy_units_from_board
        has_enemy_units = True
    elif isinstance(enemy_raw, list):
        enemy_units = [u for u in enemy_raw if isinstance(u, Mapping)]
        has_enemy_units = True
    else:
        enemy_units = []
        has_enemy_units = False

    if has_enemy_units:
        enemy_count, enemy_stars, enemy_items = _unit_summary(enemy_units)
    else:
        enemy_count = enemy_stars = enemy_items = None

    stage = _stage_parts(frame.get("stage"))
    level = _int_or_none(frame.get("level"))
    hp = _int_or_none(frame.get("hp"))
    traits = frame.get("traits")
    if isinstance(traits, (list, tuple, set, dict)):
        trait_count = len(traits)
    else:
        trait_count = None
    features: dict[str, Any] = {
        "self_unit_count": self_count if board_is_list else None,
        "enemy_unit_count": enemy_count if has_enemy_units else None,
        "self_star_sum": self_stars if board_is_list else None,
        "enemy_star_sum": enemy_stars if has_enemy_units else None,
        "self_item_count": self_items if board_is_list else None,
        "enemy_item_count": enemy_items if has_enemy_units else None,
        "self_trait_count": trait_count,
        "self_level": level,
        "stage_num": stage[0] if stage else None,
        "round_num": stage[1] if stage else None,
        "hp_before": hp,
    }
    missing = [name for name in _FEATURES if features[name] is None]
    known = len(_FEATURES) - len(missing)
    return {
        "features": features,
        "missing_fields": missing,
        "known_count": known,
        "total_fields": len(_FEATURES),
        "known_ratio": known / len(_FEATURES),
    }


def _frame_outcome(frame: Mapping[str, Any]) -> str | None:
    outcome = str(frame.get("combat_outcome", "")).strip().casefold()
    if outcome in {"win", "round_win"}:
        return "win"
    if outcome in {"loss", "round_loss"}:
        return "loss"
    events = frame.get("events", [])
    if isinstance(events, list):
        for event in events:
            if isinstance(event, str):
                value = event.casefold()
            elif isinstance(event, Mapping):
                value = str(event.get("type", event.get("event", event.get("name", "")))).casefold()
            else:
                continue
            if value in {"round_win", "win"}:
                return "win"
            if value in {"round_loss", "loss"}:
                return "loss"
    return None


def _frame_time(frame: Mapping[str, Any]) -> Any:
    for key in ("t_sec", "t", "timestamp", "time_s", "time"):
        if key in frame:
            return frame.get(key)
    return None


def _frame_groups(payload: Mapping[str, Any]) -> list[list[Mapping[str, Any]]]:
    summary = payload.get("summary")
    if isinstance(summary, Mapping) and isinstance(summary.get("consensus_frames"), list):
        return [[frame for frame in summary["consensus_frames"] if isinstance(frame, Mapping)]]
    if isinstance(payload.get("consensus_frames"), list):
        return [[frame for frame in payload["consensus_frames"] if isinstance(frame, Mapping)]]
    if isinstance(payload.get("frames"), list):
        return [[frame for frame in payload["frames"] if isinstance(frame, Mapping)]]
    groups: list[list[Mapping[str, Any]]] = []
    if isinstance(payload.get("segments"), list):
        for seg in payload["segments"]:
            if isinstance(seg, Mapping):
                groups.extend(_frame_groups(seg))
    if isinstance(payload.get("runs"), list):
        for run in payload["runs"]:
            if isinstance(run, Mapping):
                groups.extend(_frame_groups(run))
    return groups


def _phase_of(frame: Mapping[str, Any]) -> str | None:
    raw = frame.get("combat_phase", frame.get("phase"))
    return str(raw).strip().casefold() if isinstance(raw, str) and raw.strip() else None


def extract_combat_samples_from_vod(
    vod_payload: Mapping[str, Any], *, evidence_kind: str = "real", source_id: str | None = None,
) -> list[dict[str, Any]]:
    """Pair ordered VOD frames into labeled combat outcome samples."""
    _validate_evidence(evidence_kind)
    _guard_source_string(source_id)
    if not isinstance(vod_payload, Mapping):
        raise TypeError("vod_payload must be a mapping")
    _guard_source_strings(vod_payload)
    groups = _frame_groups(vod_payload)
    samples: list[dict[str, Any]] = []
    pair_index = 0
    for frames in groups:
        for prev, cur in zip(frames, frames[1:]):
            index = pair_index
            pair_index += 1
            prev_hp, cur_hp = _int_or_none(prev.get("hp")), _int_or_none(cur.get("hp"))
            if prev_hp is None or cur_hp is None:
                continue
            prev_stage, cur_stage = _stage_parts(prev.get("stage")), _stage_parts(cur.get("stage"))
            stage_advanced = prev_stage is not None and cur_stage is not None and cur_stage > prev_stage
            prev_phase, cur_phase = _phase_of(prev), _phase_of(cur)
            combat_ended = prev_phase == "combat" and cur_phase == "planning"
            explicit = _frame_outcome(cur) or _frame_outcome(prev)
            transition = stage_advanced or combat_ended or cur_hp != prev_hp or explicit is not None
            if not transition:
                continue
            if cur_hp < prev_hp:
                outcome, hp_delta, hp_loss = "loss", cur_hp - prev_hp, prev_hp - cur_hp
            elif explicit == "loss":
                outcome, hp_delta, hp_loss = "loss", cur_hp - prev_hp, max(0, prev_hp - cur_hp)
            elif explicit == "win" or (cur_hp == prev_hp and (combat_ended or stage_advanced)):
                outcome, hp_delta, hp_loss = "win", 0, 0
            else:
                continue
            extracted = extract_combat_features(prev)
            samples.append({
                "sample_id": f"{source_id or vod_payload.get('source_id') or 'vod'}:{index}",
                "stage": prev.get("stage"), "t_prev": _frame_time(prev), "t_cur": _frame_time(cur),
                "evidence_kind": evidence_kind, "features": extracted["features"],
                "missing_fields": extracted["missing_fields"], "outcome": outcome,
                "hp_delta": hp_delta, "hp_loss": hp_loss,
            })
    return samples


class CombatOutcomeModel:
    """One-hidden-layer deterministic MLP with standardized presence-aware inputs."""

    def __init__(self) -> None:
        self.is_fitted = False
        self.feature_names = list(_FEATURES)
        self.means: list[float] = []
        self.stds: list[float] = []
        self.hidden_w: list[list[float]] = []
        self.hidden_b: list[float] = []
        self.win_w: list[float] = []
        self.win_b = 0.0
        self.loss_w: list[float] = []
        self.loss_b = 0.0

    @staticmethod
    def _features(value: Mapping[str, Any]) -> Mapping[str, Any]:
        nested = value.get("features")
        return nested if isinstance(nested, Mapping) else value

    @staticmethod
    def _sigmoid(value: float) -> float:
        if value >= 0:
            z = math.exp(-min(value, 700.0))
            return 1.0 / (1.0 + z)
        z = math.exp(max(value, -700.0))
        return z / (1.0 + z)

    @staticmethod
    def _softplus(value: float) -> float:
        return max(value, 0.0) + math.log1p(math.exp(-abs(value)))

    def _inputs(self, values: Mapping[str, Any]) -> list[float]:
        result: list[float] = []
        for i, name in enumerate(self.feature_names):
            value = _int_or_none(values.get(name))
            present = value is not None
            result.append((float(value) - self.means[i]) / self.stds[i] if present else 0.0)
            result.append(1.0 if present else 0.0)
        return result

    def _forward(self, x: list[float]) -> tuple[list[float], float, float]:
        hidden = [math.tanh(sum(wi * xi for wi, xi in zip(weights, x)) + bias)
                  for weights, bias in zip(self.hidden_w, self.hidden_b)]
        win = self._sigmoid(sum(w * h for w, h in zip(self.win_w, hidden)) + self.win_b)
        loss = self._softplus(sum(w * h for w, h in zip(self.loss_w, hidden)) + self.loss_b)
        return hidden, win, loss

    def fit(
        self, samples: list[Mapping[str, Any]], *, epochs: int = 100, lr: float = 0.04,
        hidden_dim: int = 8, l2: float = 1e-3, seed: int = 42,
        evidence_kind: str = "synthetic",
    ) -> dict[str, Any]:
        _validate_evidence(evidence_kind)
        if not samples:
            raise ValueError("samples must not be empty")
        epochs = _pos_int(epochs, "epochs")
        hidden_dim = _pos_int(hidden_dim, "hidden_dim")
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError("seed must be an integer")
        lr = _finite_number(lr, positive=True)
        l2 = _finite_number(l2, min_val=0.0)
        rows: list[Mapping[str, Any]] = []
        labels: list[float] = []
        losses: list[float] = []
        for sample in samples:
            if not isinstance(sample, Mapping):
                raise ValueError("each sample must be a mapping")
            _guard_source_strings(sample)
            _validate_evidence(str(sample.get("evidence_kind", evidence_kind)))
            values = self._features(sample)
            outcome = str(sample.get("outcome", "")).casefold()
            if outcome not in {"win", "loss"}:
                raise ValueError("sample outcome must be 'win' or 'loss'")
            if "hp_loss" not in sample or sample["hp_loss"] is None:
                if outcome == "loss":
                    raise ValueError("loss sample requires finite non-negative hp_loss")
                hp_loss = 0.0
            else:
                hp_loss = _finite_number(sample["hp_loss"], min_val=0.0)
            rows.append(values)
            labels.append(1.0 if outcome == "win" else 0.0)
            losses.append(hp_loss)
        self.means = []
        self.stds = []
        for name in self.feature_names:
            vals = [float(v) for row in rows if (v := _int_or_none(row.get(name))) is not None]
            mean = sum(vals) / len(vals) if vals else 0.0
            std = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals)) if vals else 1.0
            self.means.append(mean)
            self.stds.append(std if std > 1e-12 else 1.0)
        xs = [self._inputs(row) for row in rows]
        rng = random.Random(seed)
        input_dim = len(xs[0])
        self.hidden_w = [[rng.uniform(-0.15, 0.15) for _ in range(input_dim)] for _ in range(hidden_dim)]
        self.hidden_b = [0.0] * hidden_dim
        self.win_w = [rng.uniform(-0.15, 0.15) for _ in range(hidden_dim)]
        self.win_b = 0.0
        self.loss_w = [rng.uniform(-0.15, 0.15) for _ in range(hidden_dim)]
        self.loss_b = -0.5

        params: list[list[float]] = []
        params.extend(self.hidden_w)
        params.extend([self.hidden_b, self.win_w, [self.win_b], self.loss_w, [self.loss_b]])
        win_bias_index = hidden_dim + 2
        loss_bias_index = hidden_dim + 4
        adam_m = [[0.0] * len(p) for p in params]
        adam_v = [[0.0] * len(p) for p in params]
        step = 0
        for _epoch in range(epochs):
            order = list(range(len(xs)))
            rng.shuffle(order)
            for sample_index in order:
                x = xs[sample_index]
                hidden, win, predicted_loss = self._forward(x)
                target, loss_target = labels[sample_index], losses[sample_index]
                loss_logit = sum(w * h for w, h in zip(self.loss_w, hidden)) + self.loss_b
                grad_win = win - target
                grad_loss = (predicted_loss - loss_target) * self._sigmoid(loss_logit)
                grad_hidden = [grad_win * self.win_w[j] + grad_loss * self.loss_w[j]
                               for j in range(hidden_dim)]
                gradients: list[list[float]] = []
                for j in range(hidden_dim):
                    dz = grad_hidden[j] * (1.0 - hidden[j] * hidden[j])
                    gradients.append([dz * xi + l2 * wi for xi, wi in zip(x, self.hidden_w[j])])
                gradients.append([grad_hidden[j] * (1.0 - hidden[j] ** 2) for j in range(hidden_dim)])
                gradients.append([grad_win * h + l2 * w for h, w in zip(hidden, self.win_w)])
                gradients.append([grad_win])
                gradients.append([grad_loss * h + l2 * w for h, w in zip(hidden, self.loss_w)])
                gradients.append([grad_loss])
                step += 1
                for pi, (parameter, gradient) in enumerate(zip(params, gradients)):
                    for j, grad in enumerate(gradient):
                        adam_m[pi][j] = 0.9 * adam_m[pi][j] + 0.1 * grad
                        adam_v[pi][j] = 0.999 * adam_v[pi][j] + 0.001 * grad * grad
                        mhat = adam_m[pi][j] / (1.0 - 0.9 ** step)
                        vhat = adam_v[pi][j] / (1.0 - 0.999 ** step)
                        parameter[j] -= lr * mhat / (math.sqrt(vhat) + 1e-8)
                self.win_b, self.loss_b = params[win_bias_index][0], params[loss_bias_index][0]
        self.win_b, self.loss_b = params[win_bias_index][0], params[loss_bias_index][0]
        self.is_fitted = True
        accuracy = sum((self._forward(x)[1] >= 0.5) == bool(label) for x, label in zip(xs, labels)) / len(xs)
        return {"train_accuracy": accuracy, "sample_count": len(xs), "epochs": epochs,
                "evidence_kind": evidence_kind, "unknown_policy": UNKNOWN_POLICY}

    def predict(self, frame_or_features: Mapping[str, Any], *, evidence_kind: str = "unknown") -> dict[str, Any]:
        _validate_evidence(evidence_kind)
        if not isinstance(frame_or_features, Mapping):
            raise TypeError("frame_or_features must be a mapping")
        _guard_source_strings(frame_or_features)
        if isinstance(frame_or_features.get("features"), Mapping):
            extracted = frame_or_features
        elif all(name in frame_or_features for name in _FEATURES):
            extracted = frame_or_features
        elif any(key in frame_or_features for key in ("board_units", "stage", "hp", "level", "traits")):
            extracted = extract_combat_features(frame_or_features)
        else:
            extracted = frame_or_features
        values = self._features(extracted)
        missing_core: list[str] = []
        if _int_or_none(values.get("stage_num")) is None:
            missing_core.append("stage_num")
        if _int_or_none(values.get("self_unit_count")) is None and _int_or_none(values.get("self_level")) is None:
            missing_core.extend(["self_unit_count", "self_level"])
        if not self.is_fitted or missing_core:
            missing = (["model"] if not self.is_fitted else []) + missing_core
            return {"schema": _SCHEMA, "evidence_kind": evidence_kind, "unknown_policy": UNKNOWN_POLICY,
                    "abstained": True, "win_prob": None, "expected_hp_loss": None,
                    "confidence": None, "missing_fields": missing}
        hidden, win, expected_loss = self._forward(self._inputs(values))
        if not (math.isfinite(win) and math.isfinite(expected_loss)):
            return {"schema": _SCHEMA, "evidence_kind": evidence_kind, "unknown_policy": UNKNOWN_POLICY,
                    "abstained": True, "win_prob": None, "expected_hp_loss": None,
                    "confidence": None, "missing_fields": ["non_finite_prediction"]}
        # Confidence combines distance from an even prediction with observed input coverage.
        present = sum(_int_or_none(values.get(name)) is not None for name in self.feature_names)
        coverage = present / len(self.feature_names)
        confidence = max(0.0, min(1.0, (abs(win - 0.5) * 2.0) * (0.5 + 0.5 * coverage)))
        return {"schema": _SCHEMA, "evidence_kind": evidence_kind, "unknown_policy": UNKNOWN_POLICY,
                "abstained": False, "win_prob": min(1.0, max(0.0, win)),
                "expected_hp_loss": max(0.0, expected_loss), "confidence": confidence, "missing_fields": []}

    def to_dict(self) -> dict[str, Any]:
        return {"schema": _SCHEMA, "is_fitted": self.is_fitted, "feature_names": list(self.feature_names),
                "means": list(self.means), "stds": list(self.stds), "hidden_w": [list(row) for row in self.hidden_w],
                "hidden_b": list(self.hidden_b), "win_w": list(self.win_w), "win_b": self.win_b,
                "loss_w": list(self.loss_w), "loss_b": self.loss_b, "unknown_policy": UNKNOWN_POLICY}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "CombatOutcomeModel":
        if not isinstance(payload, Mapping) or payload.get("schema") != _SCHEMA:
            raise ValueError("invalid combat prediction model payload")
        _guard_source_strings(payload)
        model = cls()
        raw_fitted = payload.get("is_fitted")
        if not isinstance(raw_fitted, bool):
            raise ValueError("is_fitted must be a boolean")
        model.is_fitted = raw_fitted
        raw_fn = payload.get("feature_names", _FEATURES)
        if not isinstance(raw_fn, (list, tuple)) or not all(isinstance(x, str) and x for x in raw_fn):
            raise ValueError("feature_names must be a sequence of non-empty strings")
        model.feature_names = list(raw_fn)
        model.means = [_finite_number(x) for x in payload.get("means", [])]
        model.stds = [_finite_number(x, positive=True) for x in payload.get("stds", [])]
        model.hidden_w = [[_finite_number(x) for x in row] for row in payload.get("hidden_w", [])]
        model.hidden_b = [_finite_number(x) for x in payload.get("hidden_b", [])]
        model.win_w = [_finite_number(x) for x in payload.get("win_w", [])]
        model.win_b = _finite_number(payload.get("win_b", 0.0))
        model.loss_w = [_finite_number(x) for x in payload.get("loss_w", [])]
        model.loss_b = _finite_number(payload.get("loss_b", 0.0))
        if model.is_fitted:
            expected_in = 2 * len(model.feature_names)
            hidden_dim = len(model.hidden_b)
            if (
                hidden_dim < 1
                or len(model.means) != len(model.feature_names)
                or len(model.stds) != len(model.feature_names)
                or len(model.hidden_w) != hidden_dim
                or any(len(row) != expected_in for row in model.hidden_w)
                or len(model.win_w) != hidden_dim
                or len(model.loss_w) != hidden_dim
            ):
                raise ValueError("invalid fitted combat prediction model weight shapes")
        return model
