# M1/1B · Economy action evidence from allowed unsealed VOD scratch

## Result

Inspected the only explicitly named unsealed frame directory in [`set19-m0-fidelity.md`](set19-m0-fidelity.md): `match_chunks_w26_9Fp0_late`, for clip `youtube-9Fp0ANW4xhk-late60s`. This is a W26-labeled source, not evidence that the clip was recorded on the current patch. The fidelity document explicitly says patch/hotfix is unresolved. No sealed media or other scratch directories were opened.

| Action | Label | Evidence |
|---|---|---|
| Roll | **Unknown** (probable candidate) | At 53s, stage 6-3, HUD shows 55 gold, a five-unit shop, the pointer over the `Reroll` control, and its tooltip says refreshes the shop for 2 gold. At 57s, HUD shows 53 gold and a different five-unit shop. This is consistent with one 2-gold roll. The sampled frames do not show a click or the intervening action; shop refresh/round transition and other unobserved events prevent a definitive event label. |
| Buy | **Unknown** | Gold/shop snapshots change elsewhere, but no sampled frame pair shows a unit moving from shop to board/bench or a continuous purchase. Gold deltas alone cannot distinguish purchases from rolls, interest, income, or other effects. |
| Buy XP | **Unknown / not observed** | The 4s HUD shows level 10 and a `Buy XP` control with cost 4. No sampled before/after level or XP change attributes a purchase to that control. |

The roll candidate is the strongest available economy evidence because the exact 2-gold decrease matches the displayed reroll price and all five offers change between adjacent samples. It is useful for selecting a segment for closer frame/video review, not for training as a confirmed roll label. Preserve the label as unknown unless continuous footage or an event source resolves the action. The 4-second sampling interval limits all action claims.

## Provenance and reproducibility

- Source scope: the W26 source segment referenced by the M0 fidelity document; source identity in scratch `chunks_manifest.json`: `youtube-9Fp0ANW4xhk-late60s`, 1920×1080, nominal 60 seconds.
- Inspected frames at 4-second intervals via the four contact sheets in `active_sheets_cb9869bece`, then checked the strongest candidate in the original 49s, 53s and 57s PNGs. The 4s and 8s original frames were also checked against the hashes already recorded in the M0 document.
- Strongest-candidate source frame SHA-256 (matched to `chunks_manifest.json`):
  - 49s `chunk_04_f02_t049s.png`: `ea3e4b280facc029d0213c4f165e2e6430bb53727c19b94382bb6956d45977b7`
  - 53s `chunk_04_f03_t053s.png`: `61e9778db4e2a4487c538f8d22e22325cb00e1f9e5bc337c7aa1a7f4dce4e593`
  - 57s `chunk_04_f04_t057s.png`: `10057f1b487739e41bc8a59c6b6ed89a208ffaa5e83c7d3bb56997d0a8319574`
- Selection rule: inspect allowed labeled frames for readable shop, gold, level/XP HUD and action controls; prioritize an adjacent pair with both a visible economy delta and a changed action-relevant state. Treat price-consistent deltas as candidates only when the action itself is not captured. Do not infer buys or XP from balance changes alone.
- The M0 fidelity document’s ruleset baseline says reroll costs 2 gold and Buy XP costs 4. This clip’s HUD has Set 10 traits and cannot establish Set 19 applicability. Patch, hotfix, exact action count, and intervening income/interest/purchases remain unknown.


## Reproduce the candidate inspection

The W26 extraction log uses a 60-second clip beginning at 480s in [the source video](https://www.youtube.com/watch?v=9Fp0ANW4xhk&t=529s). Clip-relative 49s, 53s and 57s correspond to 08:49, 08:53 and 08:57 in that source. Inspect the continuous interval to adjudicate the action. The frame-only result above remains unknown.

To reproduce the historical PNGs from the same input, use the cached 60-second MP4 (SHA-256 024d924efd4e8adb15ce8e3a0910b80740aa6bac8e17f25842989832d7181728) or obtain the source interval with the original selection below. Run outside Git in a fresh directory. YouTube re-encodes may change byte hashes; check the MP4 checksum first.

~~~powershell
yt-dlp -f 'bestvideo[height<=1080][ext=mp4]/best[height<=1080]/best' --download-sections '*480-540' --force-keyframes-at-cuts -o clip.mp4 'https://www.youtube.com/watch?v=9Fp0ANW4xhk'
foreach ($sec in 49,53,57) {
    ffmpeg -loglevel error -ss $sec -i clip.mp4 -frames:v 1 -vf 'scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2' "frame-$sec.png"
    Get-FileHash "frame-$sec.png"
}
~~~
