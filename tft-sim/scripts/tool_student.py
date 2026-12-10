"""Train a small public-observation tool policy and play it in the synthetic arena."""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from random import Random
import sys

import numpy as np

from local_arena_pilot import new_env
from tft_sim.public_policy import observe, candidates, tempo_public, random_public, play_public
from tft_sim.tftgoat import MAX_STEPS

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tools/swarm-factory"))
from web_gateway_client import complete
sys.path.insert(0, str(ROOT/'tools/windows-coach'))
from client_gesture import plan_gesture
if __name__ == "__main__":  # chi cai khi chay thanh script; import khong cai chan cho ca tien trinh
    from tft_sim.equip_guard import install_equip_guard  # chan EQUIP vo tac dung (M3)
    install_equip_guard()


@dataclass(frozen=True)
class Tool:
    name: str
    slot: int = -1
    target: tuple = ()


def tools_for(o):
    calls = {}
    for a in candidates(o):
        if a in (0, 1, 2):
            calls[a] = Tool(("pass", "reroll", "xp")[a])
        elif 3 <= a <= 7:
            calls[a] = Tool("buy", a-3, o.shop[a-3])
        elif 17 <= a <= 25:
            calls[a] = Tool("field", a-17, o.bench[a-17])
    return calls


def resolve(call, original, fresh):
    if original != fresh:
        return None
    return next((a for a,c in tools_for(fresh).items() if c == call), None)


def arena_input(call, original, fresh):
    """Translate simulated mouse events on a fixture layout back to arena controls."""
    action = resolve(call, original, fresh)
    if action is None or call.name == "pass":
        return action
    controls = {"control:reroll": 1, "control:xp": 2}
    controls.update({f"shop:{i}": 3+i for i in range(5)})
    controls.update({f"bench:{i}": 17+i for i in range(9)})
    points = {name: [i+1, 1] for i,name in enumerate(controls)}
    # Arena FIELD has a single destination; the engine places the unit automatically.
    points["hex:auto"] = [1,2]
    layout = {"size": [32,4], "targets": points}
    if call.name == "field":
        plan = plan_gesture(layout,"position",f"bench:{call.slot}","hex:auto")
    elif call.name == "buy":
        plan = plan_gesture(layout,"buy",f"shop:{call.slot}")
    else:
        key = "control:xp" if call.name == "xp" else "control:reroll"
        plan = plan_gesture(layout,"buy-xp" if call.name == "xp" else "reroll",key)
    events = plan["events"]
    down, up = events[0], events[-1]
    if down["event"] != "down" or up["event"] != "up":
        return None
    point = down["at"]
    expected_end = points["hex:auto"] if call.name == "field" else point
    if up["at"] != expected_end:
        return None
    return next((controls[n] for n in controls if points[n] == point), None)


def encode(o, economy=False):
    # Public economics plus target-specific price, duplicate count, and bench strength.
    x = [1, o.gold/50, o.hp/100, o.level/10, (o.level-len(o.board))/10, len(o.bench)/9]
    owned = Counter(u[0] for u in o.board+o.bench)
    for slot in o.shop:
        x.extend((slot[1]/5, owned[slot[0]]/9) if slot else (0,0))
    for i in range(9):
        x.extend((o.bench[i][1]/3, o.bench[i][2]/3) if i<len(o.bench) else (0,0))
    if economy:
        x.extend((float(o.gold>=14), min(o.gold//10,5)/5, float(len(o.board)<o.level),
                  float(bool(o.bench)), o.xp/60))
    return x


def examples(economy=False):
    rows, sample = [], []
    for seed in range(918010,918014):
        pool = []
        def record(o, legal, memory, stream):
            act = tempo_public(o, legal, memory, stream)
            calls = tools_for(o)
            if not o.passed and act in calls and len(calls)>1:
                rows.append((encode(o,economy), list(calls), act))
                pool.append((len(rows)-1, dict(gold=o.gold,hp=o.hp,level=o.level,shop=o.shop,
                    board=o.board,bench=o.bench,choices={a:c.name for a,c in calls.items()})))
            return act
        play_public(new_env(),seed,record,random_public,policy_seed=21)
        sample.extend(Random(seed).sample(pool,3))
    return rows,sample


def teach(sample, folder):
    prompt = ("TFT synthetic arena. Select one legal action per row to maximize placement. "
              "buy ids 3..7 select shop slots left to right, field 17..25 selects bench order. "
              "pass ends planning. Return only JSON object with picks array of integer action ids in row order. "
              + json.dumps([q for _,q in sample]))
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    path = folder/(digest+".json")
    if path.exists():
        picks = json.loads(path.read_text())
    else:
        r = complete(prompt,thinking_mode="extra_high",timeout_s=300)
        applied = r["applied"]
        if not (r["ok"] and r["verified"] and applied.get("requested_verified") and
                applied.get("thinking_mode")=="extra_high" and not applied.get("thinking_fallback")):
            raise ValueError("Unverified teacher")
        raw = r["text"]
        picks = json.loads(raw[raw.index("{"):raw.rindex("}")+1])["picks"]
    if len(picks)!=len(sample) or any(type(a) is not int or a not in q["choices"] for a,(_,q) in zip(picks,sample)):
        raise ValueError("Teacher supplied invalid action")
    if not path.exists():
        path.write_text(json.dumps(picks))
    return picks


def train(rows, sample, picks):
    # Add one equally weighted example per teacher annotation.
    data = rows+[(rows[i][0],rows[i][1],a) for (i,_),a in zip(sample,picks)]
    x = np.array([r[0] for r in data])
    masks = np.zeros((len(data),26),dtype=bool)
    y = np.array([r[2] for r in data])
    for i,r in enumerate(data):
        masks[i,r[1]] = True
    rng = np.random.default_rng(19)
    w = rng.normal(0,0.15,(x.shape[1],32))
    v = rng.normal(0,0.15,(32,26))
    for _ in range(20):
        for ids in np.array_split(rng.permutation(len(x)),max(1,len(x)//64)):
            h = np.tanh(x[ids]@w)
            logits = np.where(masks[ids],h@v,-np.inf)
            p = np.exp(logits-logits.max(axis=1,keepdims=True))
            p /= p.sum(axis=1,keepdims=True)
            p[np.arange(len(ids)),y[ids]] -= 1
            p /= len(ids)
            dw = x[ids].T@((p@v.T)*(1-h*h))
            v -= .25*h.T@p
            w -= .25*dw
    return w,v



def copies(o, unit):
    return sum(3**(u[1]-1) for u in o.bench+o.board if u[0]==unit)


def outcome(call, before, after):
    if after.round_index != before.round_index:
        return "transition"
    if call.name == "buy":
        unit, price = call.target
        ok = (after.gold == before.gold-price and after.shop[call.slot] is None and
              copies(after,unit)==copies(before,unit)+1)
    elif call.name == "field":
        ok = (before.board.count(call.target)+1 == after.board.count(call.target)
              and len(after.bench)==len(before.bench)-1)
    elif call.name == "xp":
        ok = after.gold == before.gold-4 and (after.level,after.xp)>(before.level,before.xp)
    elif call.name == "reroll":
        ok = after.gold == before.gold-2
    else:
        ok = after.passed
    return "confirmed" if ok else "unconfirmed"


def match(seed, w, v, economy=False, *, select_tool=None):
    env = new_env()
    _,infos = env.reset(seed=seed)
    seat = env.possible_agents[seed%8]
    stats, checks = Counter(),Counter()
    traces = {}
    blocked_round = None
    previous_roll = None
    roll_buys = []
    for step in range(MAX_STEPS):
        if not env.agents:
            break
        acts = {}
        sent = None
        for who in env.agents:
            o = observe(env._state,who)
            legal = candidates(o)
            if who != seat or o.passed:
                act = tempo_public(o,legal,{},None)
            else:
                calls = tools_for(o)
                if not calls:
                    act = legal[0]
                    stats["scripted_choice"] += 1
                elif blocked_round == o.round_index:
                    act = 0
                    stats["stop_after_uncertainty"] += 1
                else:
                    scores = np.tanh(np.asarray(encode(o,economy))@w)@v
                    call = calls[max(calls,key=lambda a:scores[a])]
                    if select_tool is not None:
                        call = select_tool(o,call)
                    act = arena_input(call,o,observe(env._state,who))
                    if act is None or not infos[who]["action_mask"][act]:
                        act = 0
                        blocked_round = o.round_index
                        stats["replan"] += 1
                    else:
                        sent = (call,o)
                        stats[call.name] += 1
            if not infos[who]["action_mask"][act]:
                act = int(np.flatnonzero(infos[who]["action_mask"])[0])
            acts[who] = act
        _,_,_,_,infos = env.step(acts)
        if sent is not None:
            call,before = sent
            after = observe(env._state,seat)
            verdict = outcome(call,before,after)
            checks[call.name+"/"+verdict] += 1
            if call.name=="buy" and verdict=="confirmed" and previous_roll is not None:
                round_id, roll_step, gold_before, old_shop = previous_roll
                unit = call.target[0]
                if (before.round_index==round_id and roll_step+1==step and before.shop!=old_shop
                        and copies(before,unit)==2 and copies(after,unit)==3):
                    roll_buys.append(dict(step=step,unit=unit,slot=call.slot,
                                          gold=[gold_before,before.gold,after.gold]))
            previous_roll = ((before.round_index,step,before.gold,before.shop)
                             if call.name=="reroll" and verdict=="confirmed" else None)
            if verdict=="unconfirmed":
                blocked_round = before.round_index
            traces.setdefault(call.name, dict(tool=call.name,slot=call.slot,target=call.target,
                                              gold=[before.gold,after.gold],step=step,status=verdict))
    places = [p.placement for p in env._state.players.values()]
    if env.agents or sorted(places)!=list(range(1,9)):
        raise RuntimeError("Incomplete lobby")
    return dict(seed=seed,seat=seat,placement=env._state.players[seat].placement,
                counts=dict(stats),checks=dict(checks),examples=traces,roll_buys=roll_buys)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--economy",action="store_true")
    parser.add_argument("--eval-seed",type=int,default=918100)
    args = parser.parse_args()
    folder = args.directory
    folder.mkdir(parents=True,exist_ok=True)
    rows,sample = examples(args.economy)
    picks = teach(sample,folder)
    w,v = train(rows,sample,picks)
    tag = "economy" if args.economy else "base"
    checkpoint = folder/f"tool-student-{tag}.npz"
    np.savez(checkpoint,w=w,v=v)
    with np.load(checkpoint,allow_pickle=False) as model:
        games = [match(seed,model["w"],model["v"],args.economy) for seed in range(args.eval_seed,args.eval_seed+8)]
        replay = match(args.eval_seed,model["w"],model["v"],args.economy)
    if games[0]!=replay:
        raise RuntimeError("Replay mismatch")
    report = dict(environment="synthetic",demo_examples=len(rows),gpt_examples=len(sample),
                  train_seeds=list(range(918010,918014)),teacher_mode="extra_high",replay_equal=True,
                  checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),games=games)
    (folder/f"report-{tag}-{args.eval_seed}.json").write_text(json.dumps(report,indent=2)+"\n")
    print([g["placement"] for g in games])
