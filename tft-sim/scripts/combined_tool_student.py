"""Bundle the frozen base and roll skill, then evaluate the combined policy in full lobbies."""
import argparse
from collections import Counter
import json
from pathlib import Path
import numpy as np
from roll_tool_skill import choose
from tool_student import match


def combined(o, base, skill):
    singles = Counter(u[0] for u in o.board+o.bench if u[1]==1)
    pairs = {name for name,n in singles.items() if n==2}
    offered = any(slot and slot[0] in pairs and slot[1]<=o.gold for slot in o.shop)
    if pairs and (offered or (len(o.board)>=o.level and o.hp<=31 and o.gold>=6)):
        return choose(o,skill)
    return base


if __name__=="__main__":
    from tft_sim.equip_guard import install_equip_guard  # M3: chan EQUIP cho ca tool_student
    install_equip_guard()
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("base","skill","output"):
        p.add_argument("--"+arg,type=Path,required=True)
    args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    checkpoint=args.output/"combined-student.npz"
    with np.load(args.base,allow_pickle=False) as base, np.load(args.skill,allow_pickle=False) as skill:
        np.savez(checkpoint,w=base["w"],v=base["v"],skill=skill["w"])
    with np.load(checkpoint,allow_pickle=False) as model:
        w,v,skill=(model[k] for k in ("w","v","skill"))
    runs = {}
    for arm,selector in (("base",None),("combined",lambda o,b:combined(o,b,skill))):
        games=[match(seed,w,v,True,select_tool=selector) for seed in range(939000,939008)]
        runs[arm]=games
        print(arm, [g["placement"] for g in games],sum(len(g["roll_buys"]) for g in games))
    (args.output/"arena.json").write_text(json.dumps(runs,indent=2))
