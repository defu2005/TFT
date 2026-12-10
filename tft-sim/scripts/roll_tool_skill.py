"""Learn and exercise the roll-to-upgrade tool skill in controlled synthetic planning phases."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from random import Random

import numpy as np
from tft_goat.env.state import BoardUnit
from tool_student import arena_input, copies, new_env, observe, outcome, tools_for
if __name__ == "__main__":  # chi cai khi chay thanh script; import khong cai chan cho ca tien trinh
    from tft_sim.equip_guard import install_equip_guard  # chan EQUIP vo tac dung (M3)
    install_equip_guard()


def fixture(seed, hp, gold):
    env = new_env()
    env.reset(seed=seed)
    s = env._state
    p = s.players["player_0"]
    target, other = Random(seed).sample(s.pool.champions_of_cost(1), 2)
    p.level, p.gold, p.hp = 2, gold, hp
    p.board = [BoardUnit(target,on_board=True),BoardUnit(other,on_board=True)]
    p.bench = [BoardUnit(target)]
    for unit in p.all_units():
        assert s.pool.take(unit.champion_api)
    p.shop = [other]*5
    return env,p.agent_id,target


def matrix(o, calls):
    counts = Counter(u[0] for u in o.bench+o.board if u[1]==1)
    x = []
    for c in calls.values():
        row = np.zeros((5,5))
        group = ("pass","xp","reroll","buy","field").index(c.name)
        owned = counts[c.target[0]] if c.name=="buy" else 0
        row[group] = [1, o.hp/100, o.gold/40, float(owned==2), float(2 in counts.values())]
        x.append(row.ravel())
    return np.array(x)


def fit():
    data = []
    for seed in range(932000,932064):
        rng = Random(seed)
        for mode in ("roll","hold","xp"):
            hp = rng.randint(13,31) if mode=="roll" else rng.randint(71,93)
            gold = rng.randint(9,16) if mode=="hold" else rng.randint(21,38)
            env,seat,target = fixture(seed,hp,gold)
            p = env._state.players[seat]
            # Teach target selection at all shop indices as well as economy decisions.
            for hit in (False,True):
                if hit:
                    p.shop[rng.randrange(5)] = target
                o = observe(env._state,seat)
                calls = tools_for(o)
                action = next((a for a,c in calls.items() if c.name=="buy" and c.target[0]==target),
                              {"roll":1,"hold":0,"xp":2}[mode])
                data.append((matrix(o,calls),list(calls).index(action)))
    w = np.zeros(25)
    rng = np.random.default_rng(71)
    for _ in range(24):
        for idx in rng.permutation(len(data)):
            x,y = data[idx]
            z = x@w
            probs = np.exp(z-z.max())
            probs /= probs.sum()
            probs[y] -= 1
            w -= .12*(probs@x)
    return w


def choose(o,w):
    calls = tools_for(o)
    return list(calls.values())[int(np.argmax(matrix(o,calls)@w))]


def step(env,seat,call,before):
    action = arena_input(call,before,observe(env._state,seat))
    assert action is not None
    # Leave one other seat planning, so settlement does not mask the transaction.
    acts = {a:0 for a in env.agents}
    other = env._state.players["player_1"]
    if not other.passed and other.gold>=2:
        acts["player_1"]=1
    acts[seat]=action
    env.step(acts)
    return observe(env._state,seat)


def evaluate(seed,w):
    result = {}
    for name,hp,gold in (("roll",22,26),("hold",82,12),("xp",82,26)):
        env,seat,target=fixture(seed,hp,gold)
        before=observe(env._state,seat)
        assert {0,1,2}.issubset(tools_for(before))
        first=choose(before,w)
        after=step(env,seat,first,before)
        row=dict(action=first.name,status=outcome(first,before,after),gold=[before.gold,after.gold])
        result[name]=row
        if name!="roll" or first.name!="reroll":
            continue
        row["target_offered"]=any(slot and slot[0]==target for slot in after.shop)
        if row["target_offered"]:
            buy=choose(after,w)
            end=step(env,seat,buy,after)
            row.update(next_action=buy.name,slot=buy.slot,target=target,shop=after.shop,
                       bought=buy.target,gold_after=end.gold,copies=[copies(after,target),copies(end,target)])
            row["success"]=(row["status"]=="confirmed" and before.shop!=after.shop and buy.name=="buy"
                            and buy.target==after.shop[buy.slot] and buy.target[0]==target
                            and outcome(buy,after,end)=="confirmed" and row["copies"]==[2,3])
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",required=True,type=Path)
    folder=parser.parse_args().directory
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/"roll-skill.npz"
    np.savez(path,w=fit())
    with np.load(path,allow_pickle=False) as saved:
        runs=[dict(seed=s,**evaluate(s,saved["w"])) for s in range(933000,933024)]
    report=dict(environment="synthetic controlled fixtures",training_seeds=[932000,932063],
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),runs=runs)
    (folder/"acceptance.json").write_text(json.dumps(report,indent=2))
    offers=sum(r["roll"].get("target_offered",False) for r in runs)
    successes=sum(r["roll"].get("success",False) for r in runs)
    controls=sum(r[k]["action"]==k.replace("hold","pass") and r[k]["status"]=="confirmed"
                 for r in runs for k in ("hold","xp"))
    print("offered",offers,"confirmed chains",successes,"controls",controls)
    if not (0<successes==offers and controls==2*len(runs)
            and all(r["roll"]["action"]=="reroll" for r in runs)):
        raise SystemExit("Acceptance gate failed")
