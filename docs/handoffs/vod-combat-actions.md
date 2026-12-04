# TFT VOD labeling handoff

## Where to resume

Work on `codex/vod-chatgpt-benchmark` in `defu2005/TFT`. Start with the [portable skill](../../.agents/skills/tft-set19-vod-labeling/SKILL.md), [output contract](../../.agents/skills/tft-set19-vod-labeling/references/contract.md), [benchmark protocol](../../.agents/skills/tft-set19-vod-labeling/references/benchmark-protocol.md), and [prior full-match handoff](vod-chatgpt-benchmark.md). The earlier implementation context includes the [preflight branch](https://github.com/defu2005/TFT/tree/codex/set19-vod-labeling-preflight), [PR #14](https://github.com/defu2005/TFT/pull/14) and [issue #15](https://github.com/defu2005/TFT/issues/15).

A fresh ordinary ChatGPT chat only has its attachments and prompt. Keep that prompt self-contained. Test skill changes in two fresh Extra High chats before handoff. Upload the same pinned prompt, schema, authorized media and frame map to both. Explicitly forbid installed skills, old chats and web search in prompt-only regressions. The UI has previously auto-invoked an installed skill when the prompt lacked that instruction. Record pixel-access evidence from actual extracted images and preserve raw JSON. Model explanations and visible evidence are useful for diagnosis. Keep the audit tied to output and source data.

| Revision | What changed |
| --- | --- |
| `76c4d14100f06e9f69dc7a9fa282406a0b10fb67` | Treat the Combat banner and clock reset as HUD events. Retain board evidence for active fighting. |
| `005a82f53e3613ffc00dd68ed5493d865caf8c08` | Added evidence-based champion identity and rank inference, normalized phase names and fixed recognizable banner onset. |
| `692eff8` | Documented the champion bar's left metal badge. Bronze means one star, silver two, gold three in that HUD layout. |
| `12d86ec` | Defined first confirmed hit at target-side contact. Exact observed hits use the same frame for both endpoints. |
| `b7c7a0385832bbed32e477cbe875b02902971a9b` | Added optional per-attempt `combat_action` records in `labels.json`, labels-only validation, alternate output profile guidance and the fresh-chat regression requirement. |

## Decisions and evidence

- Keep the pinned Coach v1 schema and legacy outputs usable. Put new detailed event records in `labels.json`. When a run supplies an alternate schema or label registry, pin its version or hash and use its declared keys, enums, timing and validator. Report any projection loss. Default validation does not certify an unrelated schema.
- Key each attack or cast by an action-instance ID and a stable actor track. Keep preparation, execution and finish as separate phases. Log target impacts separately, since a projectile or persistent ability can land after the actor finishes. Record inferred or ambiguous bounds when pixels only support an interval. Keep overlapping-window action IDs unique and reconcile duplicates at the owning core.
- Distinguish a first visible hit from the first action of a round. When an input starts mid-fight, a first confirmed hit is bounded to that input's declared scope unless earlier reviewed context establishes the whole-fight onset. Cropped or occluded footage can leave a boundary unresolved.
- Read HUD elements with the correct subject. A champion's rank badge follows the champion bar. The boxed number beside a tactician name, health-bar fill color and particles left on the board are separate cues. Attribute a team trait to a single unit only when the board or tooltip supports that link.
- Treat identity agreement as agreement. On the short clip two independent chats inferred Sett after a prompt revision, but on the 15-second extension one inferred Sett and the other K'Sante for the same unit. Both used plausible model and trait cues. There is no locked name for this development case. Seek a linked tooltip, portrait/card plus track continuity, or qualified Set/patch reference before adjudicating it. Do not tune the rule to force either answer.
- On the 7-second Scarra development clip, the visual Combat chevron first becomes recognizable at clip frame 105, the timer resets at 284, and frame 333 first shows a linked orange 40 and enemy HP loss. Before the hit definition, one chat widened the first-action interval to 330–333 by including the strike motion. With the new definition, both chats on the 15-second pilot recorded clip 333/source 2323/PTS 69367410 as the first confirmed hit.
- The same 15-second pilot used source frames `[1990,2890)`, 900 frames, 1280×720, 60 fps transport, source ticks `1/90000`. Both raw chat outputs passed the labels-only validator and returned six attacks with exact matching contact frames `333,433,531,632,732,832`. Crops of the adjacent source images show the target response at each mark. Both read the bronze badge as one star at clip frames 0, 160 and 340. Animation phases still differed. Neither chat supported a distinct ability cast in this clip, so this is a live basic-attack regression and not a test of positive cast recognition.

## Reproduce or continue

Source is Twitch Scarra `2946515910` development capture, SHA-256 `c02f2dc939a5bd2628b4fce42bba62a7968680a883a77c5726e54c5d2c2f4491`. The prior handoff records the authorized source envelope and pending patch verification. In the original Cloud, the private device artifacts were under `/workspace/shared/downloads/set19-vod-pilot/`: `short-chat-comparison/`, `combat-actions-pilot/results.zip` and `tft-set19-vod-labeling-b7c7a03.zip`. These paths are pointers for authorized collaborators. They are not repo assets or proof another Cloud can access them. The results bundle contains exact hashes, prompt/schema, source mapping, raw outputs and local audit crops. Keep media, raw chat records and unpublished answer keys out of Git.

For a continuation, make the next core start at source frame 2890 with the original PTS table. Verify decoded transport frames and any overlap before upload. Preserve original source frame/PTS, even if the clip starts at timestamp zero. Do not label a clipped windup or finish from unseen context. Compare attempts by source actor/target and impact order, then compare phases and statuses separately. The following validation commands use the files extracted beside their trusted map and its evidence assets:

```bash
PYTHONPATH=vod-labeling python -m unittest discover -s vod-labeling/tests
python vod-labeling/preflight.py RUN --frame-map RUN/pack/frame-map.json
python vod-labeling/companions.py RUN --frame-map RUN/pack/frame-map.json
python vod-labeling/companions.py RUN/chat-1 --frame-map RUN/inputs/frame-map.json --labels-only
python vod-labeling/companions.py RUN/chat-2 --frame-map RUN/inputs/frame-map.json --labels-only
```

At `b7c7a03`, 53 local tests passed, including a cast fixture with an impact after finish, and the bundled legacy Coach example passed preflight and strict comparison. Fixture coverage establishes validation behavior only. A continued real-video cast case should include a verified caster, visible release and target-side effects, plus a contrasting interruption or occlusion. Track precision/recall and boundary error only after independent adjudication. The dev clips tested so far do not satisfy the registered whole-match benchmark, positive cast coverage, independent reproduction or locked-gold requirements.
