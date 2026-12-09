"""Construct an offline teacher prompt from one seat's chronological observations."""
import json
import re


def teacher_prompt(match_id, seat, events, decision_seq, choices, *, legacy=False, critic=False):
    """seq is the order information became visible to this seat, including the current frame."""
    if type(decision_seq) is not int or decision_seq < 0:
        raise ValueError("Invalid decision sequence")
    timeline = []
    for event in events:
        if event["match_id"] != match_id or event["seat"] != seat:
            continue
        seq = event["seq"]
        if type(seq) is not int or seq < 0:
            raise ValueError("Invalid observation sequence")
        if seq <= decision_seq:
            timeline.append((seq, event["observation"]))
    timeline.sort(key=lambda row: row[0])
    if not timeline or timeline[-1][0] != decision_seq:
        raise ValueError("Missing current observation")
    if len({seq for seq, _ in timeline}) != len(timeline):
        raise ValueError("Ambiguous observation order")
    payload = {"timeline": [{"seq": seq, "observed": obs} for seq, obs in timeline],
               "legal_choices": choices}
    if not legacy:
        instructions = EXPLAIN
        if critic:
            instructions = instructions.replace("Offline TFT teacher.", "Independent offline TFT critic v1.")
            instructions += ("Consider alternative plans and the uncertainty in their opportunity costs. "
                             "Choose your own "
                             "first move and explain its downside. Use only the supplied history.\n")
        return instructions + json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return ("You are an offline TFT strategy teacher. Use only this seat's observations "
            "available through the final event. Scout sightings can go stale. Missing facts "
            "are unknown. Return JSON with action, alternative (distinct legal choices), "
            "evidence_seq (sequence IDs supporting the choice), and switch_if. No tools.\n"
            + json.dumps(payload, ensure_ascii=False, sort_keys=True))


EXPLAIN = """Offline TFT teacher. Use only this POV up to the last observation. No tools.
Choose the next action to maximize placement, balancing tempo, survival and economy.
Earlier boards, shops and scout sightings may be stale. Streak is signed (+win/-loss).
shop is ordered [name, price] or null per slot. buy_N buys slot N counting from 1.
field_unit deploys a bench unit into an open slot. level reaches next level now.
roll refreshes once. Do not invent units, upgrades, items, augments or opponents.
Return ONLY JSON. action and alternative must be distinct strings from legal_choices.
Use concise Vietnamese for each text field: rationale (explain why this beats the
alternative using observed facts), risk (main downside), plan (next move and stop
condition), switch_if (observable trigger to take the alternative).
Include confidence ("low", "medium" or "high"), unknowns (list of missing facts),
facts (1-4 objects each with seq, field and value copied exactly from a non-null
scalar field of observed, including at least one from the last event), and evidence_seq
(unique integer seq IDs used in facts). Cite earlier observations when relevant.
"""


def available_choices(obs):
    """Conservative macro choices under ordinary XP and bench rules."""
    choices = ["hold", "scout", "abstain"]
    bench, count, capacity = (obs.get(k) for k in ("bench_count", "board_unit_count", "board_capacity"))
    if all(type(n) is int for n in (bench, count, capacity)) and bench > 0 and count < capacity:
        choices.append("field_unit")
    gold = obs.get("gold")
    if type(gold) is not int or gold < 0:
        return choices
    price = obs.get("reroll_price", 2)
    if type(price) is int and 0 <= price <= gold:
        choices.append("roll")
    xp = re.fullmatch(r"(\d+)/(\d+)", str(obs.get("xp")))
    if xp:
        current, target = map(int, xp.groups())
        if current < target and 4 * ((target - current + 3) // 4) <= gold:
            choices.append("level")
    if type(bench) is int and 0 <= bench < 9:
        for i, slot in enumerate((obs.get("shop") or [])[:5], 1):
            if (isinstance(slot, list) and len(slot) == 2 and slot[0]
                    and type(slot[1]) is int and 0 <= slot[1] <= gold):
                choices.append(f"buy_{i}")
    return choices


def validate_explanation(answer, visible, cutoff, choices):
    def nonempty(value):
        return isinstance(value, str) and bool(value.strip())

    if (not isinstance(answer, dict) or answer.get("action") not in choices
            or answer.get("alternative") not in choices or answer["action"] == answer["alternative"]
            or not all(nonempty(answer.get(k)) for k in ("rationale", "plan", "risk", "switch_if"))
            or answer.get("confidence") not in ("low", "medium", "high")
            or not isinstance(answer.get("unknowns"), list) or not all(map(nonempty, answer["unknowns"]))):
        raise ValueError("Missing explanation or invalid action")
    facts, refs = answer.get("facts"), answer.get("evidence_seq")
    if (not isinstance(facts, list) or not 1 <= len(facts) <= 4 or not isinstance(refs, list)
            or not all(type(i) is int for i in refs) or len(set(refs)) != len(refs)):
        raise ValueError("Invalid evidence list")
    cited = set()
    for fact in facts:
        if not isinstance(fact, dict):
            raise ValueError("Expected a fact object")
        seq, field, value = (fact.get(k) for k in ("seq", "field", "value"))
        if (type(seq) is not int or seq > cutoff or seq not in visible or not nonempty(field)
                or type(value) not in (int, float, str, bool)
                or type(visible[seq].get(field)) is not type(value) or visible[seq][field] != value):
            raise ValueError("Fact does not match visible observation")
        cited.add(seq)
    if cutoff not in cited or cited != set(refs):
        raise ValueError("Citations must match facts and include current observation")
