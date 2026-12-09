"""Compare immediate economic exposure of two teacher choices on paired VOD observations."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def action_proxy(action, observation):
    buy = re.fullmatch(r"buy_([1-5])", action)
    if not buy and action not in {"field_unit", "hold", "roll", "level", "scout", "abstain"}:
        raise ValueError(f"Unexpected teacher action: {action!r}")
    result = {"action": action}
    if action == "abstain":
        return {**result, "status": "abstained"}
    if observation.get("view_mode") != "self" or observation.get("combat_phase") != "planning":
        return {**result, "status": "requires_self_planning_view"}
    gold = observation.get("gold")
    if type(gold) is not int or gold < 0:
        return {**result, "status": "gold_unobserved"}
    if buy:
        shop = observation.get("shop") or []
        index = int(buy.group(1)) - 1
        slot = shop[index] if index < len(shop) else None
        if not isinstance(slot, list) or len(slot) != 2 or type(slot[1]) is not int or slot[1] < 0:
            return {**result, "status": "unknown_shop_price"}
        cost = slot[1]
    elif action == "roll":
        cost = observation.get("reroll_price", 2)
        if type(cost) is not int or cost < 0:
            return {**result, "status": "unknown_reroll_price"}
    elif action == "level":
        # Interpret the macro as buying enough XP to reach the next level now.
        xp = re.fullmatch(r"(\d+)/(\d+)", str(observation.get("xp")))
        if not xp:
            return {**result, "status": "xp_unobserved"}
        current, target = map(int, xp.groups())
        if current >= target:
            return {**result, "status": "xp_threshold_unusable"}
        cost = 4 * ((target - current + 3) // 4)
    else:
        cost = 0
    result["immediate_cost"] = cost
    if cost > gold:
        return {**result, "status": "unaffordable_under_scenario"}
    after = gold - cost
    return {**result, "status": "priced", "gold_after": after,
            "interest_tier_after": min(5, after // 10)}


def evaluate(timeline_bytes, report):
    timeline = json.loads(timeline_bytes.decode("utf-8-sig"))
    if report["input_sha256"] != hashlib.sha256(timeline_bytes).hexdigest():
        raise ValueError("Teacher report does not match the timeline bytes")
    match, seat = timeline["match_id"], timeline["seat"]
    if report["match_id"] != match:
        raise ValueError("Match mismatch")
    observations = {}
    for event in timeline["events"]:
        if event["match_id"] == match and event["seat"] == seat:
            seq = event["seq"]
            if type(seq) is not int or seq in observations:
                raise ValueError("Invalid or duplicate observation sequence")
            observations[seq] = event["observation"]
    seqs = timeline["decision_seqs"]
    report_seqs = [r["seq"] for r in report["comparisons"]]
    if (len(set(seqs)) != len(seqs) or sorted(seqs) != sorted(report_seqs)
            or not set(seqs).issubset(observations)):
        raise ValueError("Invalid or incomplete decision sequence coverage")
    rows = []
    for pair in report["comparisons"]:
        seq = pair["seq"]
        row = {"seq": seq}
        for mode in ("snapshot", "history"):
            row[mode] = action_proxy(pair[mode]["output"]["action"], observations[seq])
        delta = None
        if all(row[m]["status"] == "priced" for m in ("snapshot", "history")):
            delta = row["history"]["gold_after"] - row["snapshot"]["gold_after"]
        row["gold_after_history_minus_snapshot"] = delta
        rows.append(row)
    return {
        "match_id": match, "input_sha256": report["input_sha256"],
        "evidence_kind": "synthetic", "input_source": timeline.get("source"),
        "metric": "hypothetical immediate economy on recorded observations",
        "assumptions": {
            "buy_N": "displayed price of one shop slot",
            "hold_field_and_scout": "no immediate spend; scouting value is unmeasured",
            "roll": "one refresh only; assume cost 2 unless observed; no shop purchases",
            "level": "reach next displayed XP threshold immediately; 4 gold per 4 XP",
            "interest": "normal floor(gold/10) capped at 5 before other income",
            "exceptions": "ordinary pricing scenario; patch, modifiers and client legality unverified",
        },
        "placement_or_combat_value": None,
        "decisions": len(rows),
        "priced_pairs": sum(r["gold_after_history_minus_snapshot"] is not None for r in rows),
        "comparisons": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("teacher_report", type=Path)
    args = parser.parse_args()
    report = json.loads(args.teacher_report.read_text("utf-8-sig"))
    print(json.dumps(evaluate(args.timeline.read_bytes(), report), indent=2, ensure_ascii=False))
