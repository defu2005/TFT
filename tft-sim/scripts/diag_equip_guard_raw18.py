"""Do EQUIP vo tac dung tren Set 18 THO (CDragon 18.7, 20 thanh phan), co va khong co lop chan.
Can TFT_CDRAGON_JSON tro toi cdragon_tft_en_us.json. Ket qua ghi o reports (M3)."""
import sys, time, itertools
sys.path.insert(0, "src"); sys.path.insert(0, "scripts")
from tft_goat.env import actions as acts
from tft_goat.env.items import components_and_recipes
from tft_sim.real_content import build_real
from tft_sim.tftgoat import make_env, scripted_policy, play, _play_impl
content = build_real("TFTSet18")
comps, _ = components_and_recipes(content)
comps = sorted(comps)
pairs = list(itertools.combinations(comps, 2))
missing = [(a, b) for a, b in pairs if acts.combine_components(a, b, content) is None and acts.combine_components(b, a, content) is None]
print("components", len(comps), "pairs", len(pairs), "pairs_without_recipe", len(missing), f"{len(missing)/len(pairs):.1%}")
counter = {"noop": 0, "equip": 0}
orig = acts._equip
def counting(state, player):
    before = len(player.components); held = len(player.held_items)
    if before >= 2 and not held:
        counter["equip"] += 1
    orig(state, player)
    if before >= 2 and not held and len(player.components) == before:
        counter["noop"] += 1
acts._equip = counting
seeds = list(range(193000, 193004))
def run(fn):
    counter["noop"] = 0; counter["equip"] = 0
    t0 = time.perf_counter()
    for s in seeds:
        fn(make_env(content), s, scripted_policy, scripted_policy)
    return {"noop": counter["noop"], "equip_no_held": counter["equip"], "s": round(time.perf_counter()-t0, 1)}
print("unguarded", run(_play_impl))
print("guarded", run(play))
