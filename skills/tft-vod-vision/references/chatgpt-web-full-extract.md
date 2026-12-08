# ChatGPT Web Full-Extract Contract (`tft.vod.active_learning.v2`)

Use this guide when extracting **complete 16-domain TFT match timelines** via ChatGPT Web (`GPT-6.2 Sol` `extra_high`) across continuous 60-second segments (`4` sequential `1920x1080` `2x2` JPEG sheets per session).

## 1. Visual Sheet & Hex Coordinate Grid Standard

- Resolution: `1920x1080` JPEG (`960x540` per panel, `quality=88`), preserving `F01..F16` and exact timestamps `t=XX.Xs`.
- Faint board/bench coordinate overlay (`R0C0..R3C6` across the 4x7 self hex grid + `B1..B9` across the 9 bench slots) is enabled by default in `tools/swarm-factory/active_learning_labeler.py` (`--no-hex-grid` to disable) so Vision extracts exact `(row, col)` hexes without guessing raw pixels.

## 2. Standardized 16-Domain Frame Schema

Every frame `F01..F16` must report **all** of these domains, keeping `unknown` as `null` (never coerce missing/occluded values to `0`):

- **View & HUD**: `hud_visible` (`bool`), `view_mode` (`self|scout|combat|carousel|augment|loading|other|null`), `stage`, `gold`, `level`, `xp`, `hp`, `combat_phase` (`planning|combat|carousel|other|null`), `board_unit_count` (`int|null`).
- **Shop**: `shop_slots` (`5` items `{slot, champion, price, purchased}` or `null`).
- **3D Board Units**: `board_units` list of `{owner: "self"|"opponent"|null, champion, star: 1..3|null, hex: {row: 0..3, col: 0..6}|null, items: [str], bbox_norm: [x1,y1,x2,y2]|null}` or `null`.
- **Bench, Items, Traits, Augments, Lobby**: `bench_units` (`{slot: 1..9, champion, star, items}`), `item_bench` (`[str]`), `traits` (`[{name, count, tier}]`), `augments` (`{chosen, offered}`), `lobby_hp` (`[{player, hp, is_self}]`).
- **Hidden/Non-Visible Guard**: Whenever `hud_visible` is `false` or `null`, all HUD, shop, board, bench, item rack, traits, augments, and lobby fields must resolve to `null`.

## 3. Standardized Event Schema

`events` lists chronological actions and combat casts:
`{t_sec, type, actor_champion, actor_owner, actor_hex: {row, col}|null, target_champions: [str], target_hexes: [{row, col}], summary}`
Supported event `type` values: `combat_start`, `attack`, `cast`, `impact`, `kill`, `buy`, `sell`, `reroll`, `level_up`, `equip`, `augment_pick`, `phase_change`.

## 4. Execution Workflow

```powershell
$env:GPT_WEB_GATEWAY_API_KEY = "<gateway-key>"
python tools/swarm-factory/active_learning_labeler.py --manifests "<clip>/chunks_manifest.json" --endpoints http://127.0.0.1:3030 --out run_v2.json
```

Before promoting outputs to canonical datasets, validate with `scripts/canonicalize_vod_output.py --strict` and `scripts/check_consistency.py --strict`.
