"""Construct an offline teacher prompt from one seat's chronological observations."""
import json


def teacher_prompt(match_id, seat, events, decision_seq, choices):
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
    return ("You are an offline TFT strategy teacher. Use only this seat's observations "
            "available through the final event. Scout sightings can go stale. Missing facts "
            "are unknown. Return JSON with action, alternative (distinct legal choices), "
            "evidence_seq (sequence IDs supporting the choice), and switch_if. No tools.\n"
            + json.dumps(payload, ensure_ascii=False, sort_keys=True))
