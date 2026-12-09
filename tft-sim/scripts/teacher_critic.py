"""Collect a blind critic opinion before joining frozen teacher predictions."""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "swarm-factory"))
from web_gateway_client import complete
from active_learning_labeler import _strip_json

from teacher_vod_compare import decision
from tft_sim.teacher_context import available_choices, teacher_prompt


def gateway_query(endpoint, prompt):
    reply = complete(prompt=prompt, base_url=endpoint, thinking_mode="extra_high", timeout_s=300)
    if not reply["ok"]:
        raise ValueError("GPT Web gateway returned unsuccessful response")
    applied = reply["applied"]
    if applied.get("thinking_mode") != "extra_high" or not applied.get("thinking_verified") or not applied.get("requested_verified") or applied.get("thinking_fallback"):
        raise ValueError("Extra High not verified by the gateway")
    answer = reply["text"].strip().removeprefix("```json").removesuffix("```").strip()
    parsed = _strip_json(answer)
    if parsed is None:
        raise ValueError("Gateway response contains no JSON decision")
    return {"output": parsed, "usage": None}


def opinions(data, model, cache, cache_only=False):
    events = [e for e in data["events"] if e["match_id"] == data["match_id"] and e["seat"] == data["seat"]]
    cache.mkdir(parents=True, exist_ok=True)

    def ask(seq):
        visible = {e["seq"]: e["observation"] for e in events if e["seq"] <= seq}
        choices = available_choices(visible[seq])
        prompt = teacher_prompt(data["match_id"], data["seat"], events, seq, choices, critic=True)
        record = decision(model, prompt, cache, set(visible), cutoff=seq, visible=visible,
                          backend=gateway_query, namespace="gpt-web-critic-xhigh-v1", cache_only=cache_only)
        return seq, record

    with ThreadPoolExecutor(max_workers=3) as workers:
        return dict(workers.map(ask, data["decision_seqs"]))


def compare(raw, teacher, critic):
    data = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    if teacher["input_sha256"] != digest or teacher["match_id"] != data["match_id"]:
        raise ValueError("Wrong teacher timeline")
    seqs = data["decision_seqs"]
    pairs = {p["seq"]: p for p in teacher["comparisons"]}
    if sorted(seqs) != sorted(critic) or set(seqs) != set(pairs) or len(pairs) != len(teacher["comparisons"]):
        raise ValueError("Incomplete decisions")
    rows = []
    for seq in seqs:
        baseline = pairs[seq]["history"]["output"]
        action = critic[seq]["output"]["action"]
        rows.append(dict(seq=seq, teacher_action=baseline["action"], critic=critic[seq],
                         agreement=action == baseline["action"], teacher_alternative=baseline["alternative"]))
    return dict(input_sha256=digest, match_id=data["match_id"], teacher_model=teacher["model"],
                decisions=rows, disagreements=sum(not row["agreement"] for row in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("timeline", "teacher", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--gateway", default="http://127.0.0.1:3030")
    parser.add_argument("--cache-only", action="store_true")
    args = parser.parse_args()
    raw = args.timeline.read_bytes()
    answers = opinions(json.loads(raw), args.gateway, args.cache, args.cache_only)
    report = compare(raw, json.loads(args.teacher.read_bytes()), answers)
    report["critic_backend"] = "GPT Web gateway / verified extra_high"
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print(len(answers), "decisions,", report["disagreements"], "disagreements")
