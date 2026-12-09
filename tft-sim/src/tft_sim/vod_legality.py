"""Retrospective POV audit. Never feed post-action frames to the policy."""
import re


def _number(n):
    return type(n) is int and n >= 0


def check(action, obs):
    """Check only visible preconditions. A local block is not proof of a game rule."""
    if obs.get("view_mode") != "self" or obs.get("combat_phase") != "planning":
        return "unknown", "need_self_planning_frame"
    if action in ("hold", "scout"):
        return "allowed", "no_spend_required"
    bench = obs.get("bench_count")
    if action == "field_unit":
        count, cap = obs.get("board_unit_count"), obs.get("board_capacity")
        if not all(map(_number, (bench, count, cap))):
            return "unknown", "missing_board_or_bench"
        if not bench or count >= cap:
            return "blocked", "no_direct_deployment_check_swap_or_sale"
        return "allowed", "bench_and_open_slot"
    gold = obs.get("gold")
    if not _number(gold):
        return "unknown", "missing_gold"
    slot = re.fullmatch(r"buy_([1-5])", action)
    if slot:
        index = int(slot[1]) - 1
        shop = obs.get("shop") or []
        if index >= len(shop) or not isinstance(shop[index], list) or len(shop[index]) != 2:
            return "unknown", "shop_slot_unverified"
        if not _number(bench) or bench >= 9:
            return "unknown", "check_merge_or_bench_space"
        cost = shop[index][1]
    elif action == "roll":
        cost = obs.get("reroll_price")
    elif action == "buy_xp":
        cost = obs.get("xp_price")
    elif action == "level":
        xp = re.fullmatch(r"(\d+)/(\d+)", str(obs.get("xp")))
        if not xp or int(xp[1]) >= int(xp[2]):
            return "unknown", "missing_xp_threshold"
        cost = 4 * ((int(xp[2]) - int(xp[1]) + 3) // 4)
    else:
        return "unknown", "unsupported_action"
    if not _number(cost):
        return "unknown", "missing_effective_price"
    return ("allowed", "affordable") if gold >= cost else ("blocked", "insufficient_gold")


def _effect(action, before, after):
    """Evidence consistent with a macro, not proof of the exact click order."""
    gold, end = before.get("gold"), after.get("gold")
    if action == "level":
        return _number(before.get("level")) and after.get("level") == before["level"] + 1
    if action == "field_unit":
        return (_number(before.get("board_unit_count"))
                and after.get("board_unit_count") == before["board_unit_count"] + 1)
    if action == "scout":
        return after.get("view_mode") == "other" and bool(after.get("opponent"))
    if not (_number(gold) and _number(end)):
        return False
    if action == "roll":
        return (after.get("shop_changed") is True and _number(before.get("reroll_price"))
                and gold - end == before["reroll_price"])
    if action == "hold":
        return (gold == end and after.get("shop_changed") is False
                and bool(before.get("xp")) and before["xp"] == after.get("xp"))
    if action == "buy_xp":
        return (gold - end == before.get("xp_price") and after.get("xp_increased") is True)
    slot = re.fullmatch(r"buy_([1-5])", action)
    if slot:
        index = int(slot[1]) - 1
        shop = before.get("shop") or []
        return (index < len(shop) and isinstance(shop[index], list) and len(shop[index]) == 2
                and after.get("emptied_slot") == index + 1 and gold - end == shop[index][1])
    return False


def _hypothesis(action, before, follow):
    """Falsifiable interpretations, only after observing a compatible transition."""
    if action == "roll":
        if (_number(before.get("board_unit_count")) and _number(before.get("board_capacity"))
                and before["board_unit_count"] < before["board_capacity"]):
            filled = follow.get("board_unit_count") == before["board_capacity"]
            return ("Tìm quân trước khi lấp ô trống", "Có thể đã quên đưa quân vào sân",
                    "Kiểm tra số quân trước giao tranh", "supported" if filled else "unresolved")
        if before.get("players_alive") == 2:
            return ("Tìm nâng cấp cho trận đấu cuối", "Có thể roll theo thói quen",
                    "Kiểm tra quân mua, nâng sao và vị trí sau roll", "unresolved")
        if follow.get("emptied_slot"):
            return ("Tìm quân để mua ngay", "Có thể chỉ mua quân giữ tạm",
                    "Xem quân vừa mua có được dùng hoặc ghép sao", "supported")
        return ("Chi vàng để củng cố bàn", "Có thể roll quá sớm",
                "Kiểm tra các lượt mua, ghép sao và sức bàn sau roll", "unresolved")
    if re.fullmatch(r"buy_[1-5]", action):
        item = before["shop"][int(action[-1]) - 1][0]
        return (f"Giữ lựa chọn với {item} trước khi shop thay đổi", "Có thể chỉ mua để giữ tạm hoặc bán lại",
                "Kiểm tra quân được đưa vào sân, ghép sao hay bán lại", "unresolved")
    if action == "level":
        return ("Mở thêm ô đội hình", "Có thể chỉ muốn đổi tỉ lệ shop",
                "Kiểm tra quân được thêm và lượt roll tiếp theo", "unresolved")
    if action == "hold":
        return ("Giữ mốc lãi", "Có thể đang chỉnh vị trí hoặc chưa kịp thao tác",
                "Kiểm tra vàng khi khóa giao tranh", "unresolved")
    return ("Chưa xác định mục tiêu", "Có thể là thao tác ngoài ý muốn",
            "Đối chiếu bàn, shop và ghế sau thao tác", "unresolved")


def audit(anchor, case, teacher=None):
    """Each supplied frame is a separate observation. Do not forward-fill stale fields."""
    action, before, after = case["action"], case.get("before", anchor), case["after"]
    follow = case.get("follow", {})
    if not anchor["t_sec"] <= before["t_sec"] < after["t_sec"] or (
            follow and follow["t_sec"] <= after["t_sec"]):
        raise ValueError("Invalid evidence order")
    path = [anchor]
    for mid in case.get("intermediate", []):
        if (not path[-1]["t_sec"] < mid["t_sec"] < before["t_sec"]
                or mid.get("stage") != anchor.get("stage")):
            raise ValueError("Intermediate frame outside the same pre-action window")
        path.append(mid)
    if before["t_sec"] > anchor["t_sec"]:
        path.append(before)
    elif before != anchor:
        raise ValueError("Conflicting observations at same timestamp")
    path.append(after)
    initial, initial_reason = check(action, anchor)
    status, reason = check(action, before)
    same = bool(anchor.get("stage")) and anchor["stage"] == before.get("stage") == after.get("stage")
    effect = same and _effect(action, before, after)
    rejected = case.get("client_rejected") is True
    blocked = status == "blocked" or case.get("mask_allowed") is False
    if not same:
        verdict = "insufficient_evidence"
    elif effect and (blocked or rejected):
        verdict = "rule_conflict"
    elif rejected and case.get("mask_allowed") is True:
        verdict = "rule_conflict"
    elif rejected and blocked:
        verdict = "rejected_attempt"
    elif not effect or status != "allowed":
        verdict = "insufficient_evidence"
    elif initial == "blocked":
        verdict = "resolved_by_new_frame"
    else:
        verdict = "consistent"
    hypothesis = None
    if verdict in ("consistent", "resolved_by_new_frame"):
        if follow.get("stage") != before.get("stage"):
            follow = {}
        hypothesis = dict(zip(("possible_goal", "alternative", "verify", "support"),
                              _hypothesis(action, before, follow)))
    review = {
        "consistent": "Observed transition fits the tested preconditions. Intent remains uncertain.",
        "resolved_by_new_frame": "The earlier state was stale. Use the last frame before the action.",
        "insufficient_evidence": "Review phase, POV, edits, simultaneous purchases and effective price.",
        "rule_conflict": "Check patch, modifiers, ordered inputs and mask alignment before changing rules.",
        "rejected_attempt": "Review the rejected input separately from successful moves.",
    }[verdict]
    frames = case.get("income_frames", [])
    if any(f.get("stage") != anchor["stage"] or not anchor["t_sec"] <= f["t_sec"] <= after["t_sec"]
           for f in frames):
        raise ValueError("Reward evidence outside the audited window")
    return dict(action=action, initial=initial, initial_reason=initial_reason,
                income_events=income_events(frames),
                gold_path=[f.get("gold") for f in path], frame_seconds=[f["t_sec"] for f in path],
                review=review,
                precondition=status, reason=reason, effect_matches=effect, verdict=verdict,
                teacher=teacher, agreement=None if teacher is None else
                ("same" if teacher == action else "different"), hypothesis=hypothesis,
                intent_confirmed=None, training_approved=False)


def income_events(frames):
    """Review hand-labelled, contiguous POV frames. Never credit inferred gold to a policy."""
    rows = []
    contact_at = None
    for a, b in zip(frames, frames[1:]):
        start, end = a["t_sec"], b["t_sec"]
        if end <= start:
            raise ValueError("Unordered reward frames")
        if (not a.get("stage") or a.get("stage") != b.get("stage")
                or a.get("view_mode") != "self" or b.get("view_mode") != "self"
                or b.get("cut")):
            contact_at = None
            continue

        def delta(field):
            if _number(a.get(field)) and _number(b.get(field)):
                return b[field] - a[field]
            return None

        gold, bench, items = map(delta, ("gold", "bench_count", "item_count"))
        # Short windows are conservative review heuristics, not game mechanics.
        contact = (end - start <= 1 and a.get("loot_visible") is True
                   and b.get("loot_visible") is False and b.get("contact") is True)
        if contact:
            contact_at = end
        gain = gold is not None and gold > 0
        delayed = (contact_at is not None and end - contact_at <= 2 and gain
                   and (a.get("coins_on_board") is True or b.get("coins_on_board") is True))
        sale = (end - start <= 1 and gain and bench is not None and bench < 0
                and b.get("cursor_on_removed_unit") is True)
        pickup = contact or delayed
        if not gain and not pickup:
            continue
        if sale and pickup:
            source = "ambiguous"
        elif sale:
            source = "sale_candidate"
        elif pickup:
            source = "pickup_candidate"
        else:
            source = "unknown"
        rows.append(dict(start=start, end=end, source=source, net_gold=gold, bench_delta=bench,
                         item_delta=items, contact_at=contact_at if pickup else None,
                         confirmed=False))
    return rows
