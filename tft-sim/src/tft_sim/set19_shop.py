"""Set 19 shop transaction fixture. Other mechanics are intentionally uncalibrated."""
import hashlib
import json
from pathlib import Path

from tft_goat.data.models import Champion, SetContent

ROOT = Path(__file__).resolve().parents[3]


def shop_content():
    rules = json.loads((ROOT / "contracts/rulesets/set19/19.1-live.json").read_bytes())
    raw = (ROOT / rules["lexicon_path"]).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != rules["lexicon_sha256"]:
        raise ValueError("Set 19.1 shop lexicon checksum mismatch")
    if "shop_tier" not in Champion.model_fields:
        raise RuntimeError("Apply tft-goat-shop-tier.patch before running the shop fixture")
    champions = {}
    for row in json.loads(raw)["champions"]:
        champ = Champion(api_name=row["riotId"], name=row["name"], cost=row["basePrice"],
                         shop_tier=row["cost"])
        champions[champ.api_name] = champ
    return SetContent(patch=rules["ruleset_id"]+"-shop-only", set_number=19,
                      champions=champions, items={}, traits={}, augments={})

