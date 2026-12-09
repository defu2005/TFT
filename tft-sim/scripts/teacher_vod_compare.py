"""Compare a real observation timeline with its snapshot-only control, offline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

from tft_sim.teacher_context import teacher_prompt, available_choices, validate_explanation

CHOICES = ["hold", "roll", "level", "scout", "abstain"]


def query(model, prompt):
    cli = shutil.which("codex.cmd") or shutil.which("codex")
    if not cli:
        raise RuntimeError("Codex CLI unavailable")
    run = subprocess.run(
        [cli, "exec", "--ephemeral", "--json", "-s", "read-only", "-m", model, "-"],
        input=prompt, capture_output=True, encoding="utf8", errors="replace", timeout=150)
    run.check_returncode()
    rows = [json.loads(line) for line in run.stdout.splitlines() if line.strip()]
    messages = [r["item"]["text"] for r in rows if r["type"] == "item.completed"
                and r["item"]["type"] == "agent_message"]
    if not messages:
        raise ValueError("No teacher response")
    reply = messages[-1].strip().removeprefix("```json").removesuffix("```").strip()
    usage = next((r.get("usage") for r in reversed(rows) if r["type"] == "turn.completed"), None)
    return {"output": json.loads(reply), "usage": usage}


def decision(model, prompt, cache, allowed_seqs, *, cache_only=False, visible=None, cutoff=None, backend=None, namespace="codex-exec-v1"):
    key = hashlib.sha256(json.dumps([namespace, model, prompt], ensure_ascii=False).encode()).hexdigest()
    path = cache / (key + ".json")
    hit = path.is_file()
    if cache_only and not hit:
        raise FileNotFoundError(f"Missing cached teacher response {key}")
    record = json.loads(path.read_text("utf8")) if hit else (backend or query)(model, prompt)
    answer = record["output"]
    if visible is not None:
        validate_explanation(answer, visible, cutoff, available_choices(visible[cutoff]))
    elif (answer["action"] not in CHOICES or answer["alternative"] not in CHOICES
            or answer["action"] == answer["alternative"] or not isinstance(answer["switch_if"], str)
            or not answer["switch_if"].strip() or not isinstance(answer["evidence_seq"], list)
            or not answer["evidence_seq"] or any(type(i) is not int or i not in allowed_seqs
                                                 for i in answer["evidence_seq"])):
        raise ValueError("Invalid teacher decision")
    if not hit:
        with tempfile.NamedTemporaryFile(dir=cache, delete=False, mode="w", encoding="utf8") as tmp:
            json.dump(record, tmp, ensure_ascii=False)
        os.replace(tmp.name, path)
    return {"cache_key": key, "cache_hit": hit, "output": answer,
            "billed_run_usage": None if hit else record.get("usage")}


def compare(data, model, cache, *, cache_only=False, legacy=False):
    if legacy and not cache_only:
        raise ValueError("Legacy responses can only be replayed")
    cache.mkdir(parents=True, exist_ok=True)
    match, seat = data["match_id"], data["seat"]
    events = [e for e in data["events"] if e["match_id"] == match and e["seat"] == seat]
    def pair(seq):
        selected = [e for e in events if e["seq"] == seq]
        row = {"seq": seq}
        for mode, timeline in [("snapshot", selected), ("history", events)]:
            visible = {e["seq"]: e["observation"] for e in timeline if e["seq"] <= seq}
            if seq not in visible:
                raise ValueError("Missing current observation")
            choices = CHOICES if legacy else available_choices(visible[seq])
            prompt = teacher_prompt(match, seat, timeline, seq, choices, legacy=legacy)
            row[mode] = decision(model, prompt, cache, set(visible), cutoff=seq,
                                 visible=None if legacy else visible,
                                 cache_only=cache_only)
        row["changed"] = row["snapshot"]["output"]["action"] != row["history"]["output"]["action"]
        return row
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(pair, data["decision_seqs"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--model", default="gpt-6.2-sol")
    parser.add_argument("--cache-only", action="store_true", help="Fail on a miss without calling the model")
    parser.add_argument("--legacy", action="store_true", help="Replay archived v1 decisions only")
    args = parser.parse_args()
    if args.legacy and not args.cache_only:
        parser.error("--legacy requires --cache-only")
    raw = args.timeline.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"))
    rows = compare(data, args.model, args.cache, cache_only=args.cache_only, legacy=args.legacy)
    report = dict(schema="v1" if args.legacy else "v2", match_id=data["match_id"], input_sha256=hashlib.sha256(raw).hexdigest(),
                  model=args.model, comparisons=rows, source=data.get("source"))
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print([(r["seq"], r["snapshot"]["output"]["action"], r["history"]["output"]["action"]) for r in rows])
