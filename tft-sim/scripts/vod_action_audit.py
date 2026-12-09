"""Audit time-aligned, manually labelled VOD transitions separately from online inputs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from tft_sim.vod_legality import audit


def evaluate(raw, report, evidence):
    data = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    if any(x["input_sha256"] != digest or x["match_id"] != data["match_id"] for x in (report, evidence)):
        raise ValueError("Wrong VOD or timeline digest")
    if evidence["seat"] != data["seat"]:
        raise ValueError("Wrong seat")
    def index(rows):
        result = {}
        for row in rows:
            seq = row["seq"]
            if type(seq) is not int or seq in result:
                raise ValueError("Ambiguous sequence")
            result[seq] = row
        return result
    events = index(e for e in data["events"] if e["match_id"] == data["match_id"]
                   and e["seat"] == data["seat"])
    teachers = index(report["comparisons"])
    if set(teachers) != set(data["decision_seqs"]):
        raise ValueError("Wrong teacher decisions")
    rows = []
    seen = set()
    for case in evidence["cases"]:
        seq = case["seq"]
        if seq not in events:
            raise ValueError("Unknown anchor")
        obs = events[seq]["observation"]
        anchor = {**obs, **case.get("anchor_extra", {})}
        if any(anchor[k] != v for k, v in obs.items()):
            raise ValueError("Cannot overwrite source observation")
        start = case.get("before", anchor)["t_sec"]
        key = (seq, start, case["after"]["t_sec"])
        if key in seen:
            raise ValueError("Duplicate action window")
        seen.add(key)
        # Only the first transition at the original timestamp is a teacher comparison.
        answer = teachers[seq]["history"]["output"] if start == obs["t_sec"] and seq in teachers else None
        result = audit(anchor, case, answer["action"] if answer else None)
        result.update(seq=seq, stage=obs["stage"], t_sec=start, after_sec=case["after"]["t_sec"],
                      matches_alternative=case["action"] == answer["alternative"] if answer else None)
        rows.append(result)
    return dict(schema="vod-action-audit-v1", match_id=data["match_id"], seat=data["seat"],
                input_sha256=digest, source=data.get("source"), verdicts=dict(Counter(r["verdict"] for r in rows)),
                comparisons=dict(Counter(r["agreement"] for r in rows if r["agreement"])), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("timeline", "teacher", "evidence", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = evaluate(args.timeline.read_bytes(), json.loads(args.teacher.read_bytes()),
                      json.loads(args.evidence.read_bytes()))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(result["verdicts"], result["comparisons"])
