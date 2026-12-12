"""Bộ điều phối mua ngoại tuyến: chuỗi mua ô shop hoặc mua XP, từng bước một.

Thuần và chỉ dùng thư viện chuẩn. Không phát lệnh thật, không gọi client, không đọc tệp,
không nối chuột. Mọi đầu vào là khung HUD và biên nhận dựng sẵn. Tên hành động, trường HUD
và biên nhận lấy từ nhánh gốc f03b77612e và bài giao diện của Claude trên chat.

Quy tắc chính:
- Một bước chờ tại một thời điểm. Mỗi (ý định, bước) chỉ phát một lần.
- Biên nhận mua phải mang đúng ô của bước; biên nhận XP không mang ô.
- Bước được xác nhận khi có biên nhận ok trong hạn và khung HUD mới hơn biên nhận cho thấy
  đúng thay đổi. Hạn mặc định 3000 ms; biên nhận tại hoặc sau hạn không được tính, và HUD
  chụp tại hoặc sau hạn cũng không được tính.
- XP: mỗi lượt trừ 4 vàng và cộng 4 XP; khi vượt ngưỡng thì lên một cấp, phần dư là tổng
  trừ ngưỡng cũ, theo compare_control. Lô dừng ngay khi lên cấp (trạng thái stop, lý do level_up).
- Lỗi dừng (view, pha, vòng, vàng, chỗ trống, ô shop, giá, trần cấp) hủy ý định. Bước chưa
  giải quyết được giữ trong state.pending để biên nhận trễ được ghi lại. Lỗi tạm chỉ chờ khung mới.
- Không bao giờ phát lại lệnh.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json

SHOP_SLOTS = 5
PHASE_OK = "chuan_bi"
RECEIPT_TIMEOUT_MS = 3000  # trùng --shop-feedback-ms mặc định của scripts/window-student.py
XP_PER_BUY = 4
XP_PRICE = 4  # compare_control trong tft-sim/scripts/replay_hud_purchase.py yêu cầu xpPrice == 4
BUY_ACTIONS = tuple(f"buy_{n}" for n in range(1, SHOP_SLOTS + 1))
XP_ACTION = "level"
RECEIPT_STATUSES = ("ok", "failed")


@dataclass(frozen=True, slots=True)
class Step:
    action: str
    price: int
    offer_id: str | None = None


@dataclass(frozen=True, slots=True)
class Intent:
    intent_id: str
    round_id: str
    steps: tuple
    level_cap: int | None = None


@dataclass(frozen=True, slots=True)
class Frame:
    capture_ms: int
    round_id: str
    phase: str | None
    home: bool | None
    hud: dict | None
    bench_free: tuple | None
    roster_verified: bool | None


@dataclass(frozen=True, slots=True)
class Receipt:
    intent_id: str
    round_id: str
    step: int
    action: str
    slot: int | None
    status: str
    received_ms: int


@dataclass(frozen=True, slots=True)
class Pending:
    step: int
    issued_ms: int
    gold_before: int
    xp_before: int
    level_before: int
    shop_before: tuple
    xp_needed_before: int = -1
    receipt_ok: bool = False
    receipt_ms: int = -1


@dataclass(frozen=True, slots=True)
class State:
    intent: Intent
    next_index: int
    shop: tuple
    pending: Pending | None = None
    last_ms: int | None = None
    closed: str | None = None
    issued: tuple = ()
    trace: tuple = ()


@dataclass(frozen=True, slots=True)
class Decision:
    status: str
    action: str | None
    step: int | None
    reason: str


def _check_intent(intent: Intent) -> None:
    if not isinstance(intent.intent_id, str) or not intent.intent_id.strip():
        raise ValueError("intent_id")
    if not isinstance(intent.round_id, str) or not intent.round_id.strip():
        raise ValueError("round_id")
    if not isinstance(intent.steps, tuple) or not intent.steps:
        raise ValueError("steps")
    kinds = set()
    used_slots = set()
    for s in intent.steps:
        if type(s) is not Step or type(s.price) is not int or s.price <= 0:
            raise ValueError("step")
        if s.action in BUY_ACTIONS:
            kinds.add("buy")
            slot = BUY_ACTIONS.index(s.action)
            if not isinstance(s.offer_id, str) or slot in used_slots:
                raise ValueError("buy_step")
            used_slots.add(slot)
        elif s.action == XP_ACTION:
            kinds.add("xp")
            if s.offer_id is not None or s.price != XP_PRICE:
                raise ValueError("xp_step")
            if type(intent.level_cap) is not int or intent.level_cap < 0:
                raise ValueError("level_cap")
        else:
            raise ValueError("action")
    if len(kinds) > 1:
        raise ValueError("mixed_steps")


def _shop_view(hud: dict) -> tuple | None:
    slots = hud.get("shopSlots")
    if not isinstance(slots, list) or len(slots) != SHOP_SLOTS:
        return None
    out = []
    for s in slots:
        if isinstance(s, dict) and s.get("kind") == "empty" and "id" not in s:
            out.append(("empty",))
        elif isinstance(s, dict) and isinstance(s.get("id"), str) and type(s.get("price")) is int:
            out.append(("card", s["id"], s["price"]))
        else:
            return None
    return tuple(out)


def _hud_problem(frame: Frame) -> str | None:
    hud = frame.hud
    if not isinstance(hud, dict) or hud.get("hudDetected") is not True:
        return "hud_unavailable"
    for key in ("gold", "level", "xp", "xpPrice", "shopSlots"):
        if key not in hud:
            return "hud_incomplete"
    xp = hud["xp"]
    if (type(hud["gold"]) is not int or type(hud["level"]) is not int
            or type(hud["xpPrice"]) is not int or not isinstance(xp, dict)
            or type(xp.get("current")) is not int or type(xp.get("needed")) is not int
            or _shop_view(hud) is None):
        return "hud_incomplete"
    return None


def new_state(intent: Intent, plan_frame: Frame) -> State:
    """Start an intent from a valid planning frame. The shop snapshot is taken here."""
    _check_intent(intent)
    if (_hud_problem(plan_frame) is not None or plan_frame.home is not True
            or plan_frame.phase != PHASE_OK or plan_frame.round_id != intent.round_id):
        raise ValueError("plan_frame_invalid")
    return State(intent=intent, next_index=0, shop=_shop_view(plan_frame.hud),
                 last_ms=plan_frame.capture_ms)


def _valid_receipt(r) -> bool:
    return (type(r) is Receipt and isinstance(r.intent_id, str) and isinstance(r.round_id, str)
            and type(r.step) is int and isinstance(r.action, str)
            and (r.slot is None or type(r.slot) is int)
            and r.status in RECEIPT_STATUSES and type(r.received_ms) is int)


def _finish(state: State, frame: Frame, status: str, reason: str, *, action=None,
            step=None, outcomes=()) -> tuple:
    entry = {"capture_ms": frame.capture_ms, "status": status, "reason": reason,
             "action": action, "step": step, "rx": list(outcomes), "executed": False}
    return replace(state, trace=state.trace + (entry,)), Decision(status, action, step, reason)


def _cancel(state: State, frame: Frame, reason: str, outcomes=()) -> tuple:
    """Close the intent. An unresolved step stays in state.pending so late receipts can be traced."""
    step = state.pending.step if state.pending is not None else None
    new = replace(state, closed=reason, last_ms=frame.capture_ms)
    return _finish(new, frame, "cancel", reason, step=step, outcomes=outcomes)


def _late_outcomes(state: State, receipts) -> list:
    out = []
    for r in receipts:
        p = state.pending
        if (p is not None and _valid_receipt(r) and r.intent_id == state.intent.intent_id
                and r.step == p.step):
            out.append(f"late_{r.status}")
        else:
            out.append("ignored")
    return out


def _apply_receipts(state: State, receipts, receipt_timeout_ms: int) -> tuple:
    """Return (state, cancel_reason, outcomes). Receipts are validated, then applied in time order.

    A receipt that arrives at or after the deadline (issue time + timeout) is not a confirmation:
    it is traced as late_ok or late_failed, and the step ends as receipt_missing.
    """
    if not all(_valid_receipt(r) for r in receipts):
        return state, "receipt_wrong_step", ["malformed"]
    outcomes = []
    pending = state.pending
    steps = state.intent.steps
    ordered = sorted(receipts, key=lambda x: (x.received_ms, x.step, x.action))
    for r in ordered:
        if r.intent_id != state.intent.intent_id or r.round_id != state.intent.round_id:
            outcomes.append("wrong_intent")
            return replace(state, pending=pending), "receipt_wrong_step", outcomes
        if 0 <= r.step < state.next_index:
            outcomes.append("duplicate")
            continue
        if pending is None or r.step != pending.step:
            outcomes.append("wrong_step")
            return replace(state, pending=pending), "receipt_wrong_step", outcomes
        expected = steps[pending.step]
        if expected.action in BUY_ACTIONS:
            slot_ok = r.slot == BUY_ACTIONS.index(expected.action) + 1
        else:
            slot_ok = r.slot is None
        if r.action != expected.action or not slot_ok or r.received_ms < pending.issued_ms:
            outcomes.append("wrong_step")
            return replace(state, pending=pending), "receipt_wrong_step", outcomes
        if not pending.receipt_ok and r.received_ms - pending.issued_ms >= receipt_timeout_ms:
            outcomes.append(f"late_{r.status}")
            return replace(state, pending=pending), "receipt_missing", outcomes
        if r.status == "failed":
            outcomes.append("failed")
            return replace(state, pending=pending), "receipt_failed", outcomes
        if pending.receipt_ok:
            outcomes.append("duplicate")
            continue
        pending = replace(pending, receipt_ok=True, receipt_ms=r.received_ms)
        outcomes.append("ok")
    return replace(state, pending=pending), None, outcomes


def _verdict(pending: Pending, step: Step, hud: dict) -> str:
    """Compare the HUD with the snapshot taken at issue. Returns a verdict, not a decision."""
    shop = _shop_view(hud)
    shop_before = pending.shop_before
    gold, xp, level = hud["gold"], hud["xp"]["current"], hud["level"]
    if step.action in BUY_ACTIONS:
        idx = BUY_ACTIONS.index(step.action)
        if any(shop[j] != shop_before[j] for j in range(SHOP_SLOTS) if j != idx):
            return "shop_changed"
        target = shop[idx]
        if target not in (shop_before[idx], ("empty",)):
            return "shop_changed"
        sold = target == ("empty",)
        if gold == pending.gold_before and not sold:
            return "unchanged"
        if gold == pending.gold_before - step.price and sold:
            return "confirmed"
        return "wrong_change"
    if shop != shop_before:
        return "shop_changed"
    if gold == pending.gold_before and xp == pending.xp_before and level == pending.level_before:
        return "unchanged"
    if gold != pending.gold_before - step.price:
        return "wrong_change"
    total = pending.xp_before + XP_PER_BUY
    if total >= pending.xp_needed_before:
        expected = (pending.level_before + 1, total - pending.xp_needed_before)
    else:
        expected = (pending.level_before, total)
    if (level, xp) != expected:
        return "wrong_change"
    if level == pending.level_before and hud["xp"]["needed"] != pending.xp_needed_before:
        return "wrong_change"
    return "level_up" if level != pending.level_before else "confirmed"


def advance(state: State, frame: Frame, receipts=(), *,
            receipt_timeout_ms: int = RECEIPT_TIMEOUT_MS) -> tuple:
    """Process one captured frame and the receipts known at that moment.

    Returns (new_state, decision). At most one action is issued per call, and only when
    no earlier step is waiting for confirmation.
    """
    if type(frame.capture_ms) is not int or type(receipt_timeout_ms) is not int \
            or receipt_timeout_ms <= 0:
        raise ValueError("frame_or_timeout")
    receipts = tuple(receipts)
    if state.closed is not None:
        return _finish(state, frame, "closed", state.closed,
                       outcomes=_late_outcomes(state, receipts))
    if state.last_ms is not None and frame.capture_ms <= state.last_ms:
        return _finish(state, frame, "stale_frame", "stale_frame",
                       outcomes=["dropped"] * len(receipts))

    steps = state.intent.steps
    not_applied = ["not_applied"] * len(receipts)
    if frame.round_id != state.intent.round_id:
        return _cancel(state, frame, "round_changed", not_applied)
    if frame.home is not True:
        return _cancel(state, frame, "view_unverified", not_applied)
    if frame.phase != PHASE_OK:
        return _cancel(state, frame, "phase_blocked", not_applied)

    state, cancel, outcomes = _apply_receipts(state, receipts, receipt_timeout_ms)
    if cancel is not None:
        return _cancel(state, frame, cancel, outcomes)

    problem = _hud_problem(frame)
    if state.pending is None:
        if problem is not None:
            return _finish(replace(state, last_ms=frame.capture_ms), frame, "blocked", problem,
                           outcomes=outcomes)
        hud = frame.hud
        if _shop_view(hud) != state.shop:
            return _cancel(state, frame, "shop_changed", outcomes)
        if state.next_index >= len(steps):
            new = replace(state, closed="done", last_ms=frame.capture_ms)
            return _finish(new, frame, "done", "done", outcomes=outcomes)
        idx = state.next_index
        step = steps[idx]
        gold, level = hud["gold"], hud["level"]
        if gold < step.price:
            return _cancel(state, frame, "gold_short", outcomes)
        if step.action in BUY_ACTIONS:
            slot = BUY_ACTIONS.index(step.action)
            if state.shop[slot] != ("card", step.offer_id, step.price):
                return _cancel(state, frame, "shop_changed", outcomes)
            if frame.bench_free is None:
                return _finish(replace(state, last_ms=frame.capture_ms), frame, "blocked",
                               "bench_unverified", outcomes=outcomes)
            if len(frame.bench_free) == 0:
                return _cancel(state, frame, "bench_full", outcomes)
            if frame.roster_verified is not True:
                return _finish(replace(state, last_ms=frame.capture_ms), frame, "blocked",
                               "roster_unverified", outcomes=outcomes)
        else:
            if hud["xpPrice"] != step.price:
                return _cancel(state, frame, "price_changed", outcomes)
            if level >= state.intent.level_cap:
                return _cancel(state, frame, "xp_capped", outcomes)
        pending = Pending(step=idx, issued_ms=frame.capture_ms, gold_before=gold,
                          xp_before=hud["xp"]["current"], level_before=level,
                          shop_before=state.shop, xp_needed_before=hud["xp"]["needed"])
        new = replace(state, pending=pending, issued=state.issued + (idx,),
                      last_ms=frame.capture_ms)
        return _finish(new, frame, "issue", "issue", action=step.action, step=idx,
                       outcomes=outcomes)

    # A step is waiting for confirmation: nothing new may be issued.
    pending = state.pending
    step = steps[pending.step]
    verdict = "unchanged" if problem is not None else _verdict(pending, step, frame.hud)
    if verdict == "shop_changed":
        return _cancel(state, frame, "shop_changed", outcomes)
    if verdict == "wrong_change":
        return _cancel(state, frame, "hud_wrong_change", outcomes)
    in_time = frame.capture_ms - pending.issued_ms < receipt_timeout_ms
    if (verdict in ("confirmed", "level_up") and pending.receipt_ok
            and frame.capture_ms > pending.receipt_ms and in_time):
        new = replace(state, pending=None, next_index=state.next_index + 1,
                      shop=_shop_view(frame.hud), last_ms=frame.capture_ms)
        if new.next_index == len(steps):
            new = replace(new, closed="done")
            return _finish(new, frame, "done", "done", step=pending.step, outcomes=outcomes)
        if verdict == "level_up":
            new = replace(new, closed="level_up")
            return _finish(new, frame, "stop", "level_up", step=pending.step, outcomes=outcomes)
        return _finish(new, frame, "confirmed", "confirmed", step=pending.step,
                       outcomes=outcomes)
    if frame.capture_ms - pending.issued_ms >= receipt_timeout_ms:
        reason = "hud_unchanged" if pending.receipt_ok else "receipt_missing"
        return _cancel(state, frame, reason, outcomes)
    if not pending.receipt_ok:
        status = "await_receipt"
    elif verdict in ("confirmed", "level_up"):
        status = "await_newer_hud"
    else:
        status = "await_hud_change"
    return _finish(replace(state, last_ms=frame.capture_ms), frame, status, status,
                   step=pending.step, outcomes=outcomes)


def run(intent: Intent, plan_frame: Frame, frames, receipts_by_frame=None, *,
        receipt_timeout_ms: int = RECEIPT_TIMEOUT_MS) -> tuple:
    """Run a whole intent over fake frames. receipts_by_frame maps frame index to receipts."""
    state = new_state(intent, plan_frame)
    receipts_by_frame = receipts_by_frame or {}
    decisions = []
    for i, frame in enumerate(frames):
        state, decision = advance(state, frame, tuple(receipts_by_frame.get(i, ())),
                                  receipt_timeout_ms=receipt_timeout_ms)
        decisions.append(decision)
    return state, decisions


def trace_hash(state: State) -> str:
    text = json.dumps(state.trace, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
