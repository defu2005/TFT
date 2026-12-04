# Handoff: ChatGPT Extra High VOD benchmark

- Branch: `codex/vod-chatgpt-benchmark`
- Base SHA: `29658d1b2757cda7f690065cb9b45fc4d8f6fa33`
- PR #14 head reviewed: `f0c3c29b97a27a1d04c8d0f43e4cf4ab2f18c447`
- Issue: #15, open
- Role: dev
- Status: preparation in progress; no benchmark acceptance claim

## Prepared

- Added a standalone regular ChatGPT Extra High prompt with attachment requirements, visible-pixel checks, ownership rules, coverage/abstention requirements, output contract, and a small JSON example at `.agents/skills/tft-set19-vod-labeling/references/chatgpt-extra-high-prompt.md`.
- Added a detailed benchmark registration and execution protocol at `.agents/skills/tft-set19-vod-labeling/references/benchmark-protocol.md`.
- Linked both from the Codex skill at `.agents/skills/tft-set19-vod-labeling/SKILL.md`.
- Official `skill-creator` quick validator passed. Internal skill Markdown links resolve.

## Exact source/package identifiers

- Base branch revision: `29658d1b2757cda7f690065cb9b45fc4d8f6fa33`.
- PR #14 candidate head: `f0c3c29b97a27a1d04c8d0f43e4cf4ab2f18c447`.
- Source Set 19 20-second scout TS: `a42769ee126f2c7cfd9b6534247ebedad69ed90eb75822f4e1b99a991e0e82f9`.
- MP4 transport: `b85745708d94084ac2482c1ba08471183d14d6c9882452ba5e29899695b3ea18`.
- Shared frame-map A/B: `98297bc9a2107717d8df086759d3a821a86b2795698fe8f0f79a1be8ab85fe91`.
- Self-contained Extra High prompt: `5c585563ab9903c4adf59494f451b00fa8d33feb83b65c6142eb9c280c6a5939`.
- Benchmark protocol: `56ad7acb9ccef5cd1b0ac8d86fb3af66b7d80458b9f2c118fa5064cf31d9eac2`.
- Pinned Coach schema: `ca7bc49b033bcc32ef0b67ca0f0a4e96797a2e1ba3ce3da4b878e7b098a2a203`.

## Rights and blockers

- Local repo, scratch, terminal and unrestricted egress are available in this Cloud. Dependency work can use the declared requirements and existing environment.
- The PO approved upload to ChatGPT Business, private cross-Cloud transfer and pushing the dev branch. The specific shared store path and the second Cloud's ability to read it still need verification. Keep raw answers and sealed gold in separate private directories.
- Whole-match candidate `twitch/2947165302`: midpoint sampling showed round 3-2. The first capture moves from loading at local 210 s to round 1-1 at 215 s and ends in 5-2. The extension shows combat at 6-5 at local 595 s and first place on the result screen at 630 s. Approximate VOD bounds are 1705–1710 s for match start and 3881–3916 s for the ending transition. These are seek anchors, not native PTS. Retrieve a contiguous source and verify exact boundaries and transport mapping before registering this holdout.
- Existing PBE candidate `twitch/2930356089` remains unqualified because its Set/patch and PBE build are unverified.
- The existing A/B pilot and fixture tests predate this frozen protocol. They are exploratory and cannot satisfy the registered benchmark acceptance condition.

## Next steps

1. Register a dataset revision with qualified, VOD-disjoint development and holdout matches, exact field/frame denominators, independent gold annotations, adjudication log, and sealed key outside public Git and all model chats.
2. Make a separate PO request for each fresh A/B chat with a unique request ID, exact prompt text/hash, authorized input references and hashes, Extra High mode, and required three JSON outputs.
3. Collect raw results unchanged, score every run with preflight, strict companion validation and scorer, and report each domain separately.
4. Use an independently authorized Cloud and verify all hashes before reproducing scores.
5. Update this handoff with the next commit SHA and any remaining failures. Do not mark the goal complete before every frozen per-domain criterion is met.

## Full-match source checkpoint

- Retrieved the contiguous 720p60 source envelope for Twitch VOD `2947165302`. Concatenated 223 ordered HLS TS segments covering VOD seconds `[1686.783, 3938.900)`. Source SHA-256 is `95c529eadaafa5423e523423e153fa146c4642c4d663d06043ba04a7e8e67499`. Kept the source and segment hash inventory in private scratch.
- Visually confirmed loading at source PTS `159373440`, round 1-1 at `159640470`, post-combat transition at `356663970`, and first place with a displayed duration of 37:02 at `357203970`. These are evidence anchors. Native-frame boundary review is still required before freezing the match core.
- Remuxed the envelope to 13 numbered H.264 MP4 parts with FFmpeg 7.1.5. The largest is 70,601,256 bytes. All parts and their SHA-256 values are prepared locally. The byte target is an internal packaging target. Actual ChatGPT upload and MP4 pixel access remain untested for this match.
- FFprobe packet comparison and a separate decoded-frame comparison each matched all 135,127 PTS values across the 13 parts using one exact rational offset per part. Source time base is `1/90000`. The average across the decoded source is 60 fps, with variable frame PTS deltas. The source envelope frame map SHA-256 is `b6ea74fe61e3855a63cfa3008800baf562a180421b68b79a540f306add5380c9`.
- Candidate scoring core is `[1378, 133208)` in zero-based source presentation order. It contains 131,830 decoded frames, from the first playable 1-1 frame at PTS `159460470` through the settled result screen at `357203970` inclusive. The prior loading frame is at `159458940`. The first legible placement banner is at `356732910`. Native source images and evidence hashes are in private scratch. The verified transport manifest SHA-256 is `5b88559ebc69fbe4f60df03a55d469764edbad61102faf1920b5bfc593b4abcf`. The roster and scoring rubric still require separate review before the match can be registered.
- Twitch served the 720p60 and 1080p60 playlists for Setsuko `2947013412`, Scarra `2946515910`, and Dokhy `2930356089` with HTTP 200. The playlists establish availability at the time checked. Complete match boundaries and Set/patch need visual verification on those sources.
- Scarra `2946515910` is a development candidate. Its 720p60 source envelope spans VOD seconds `[670,2080)` across 141 consecutive HLS segments. SHA-256 is `c02f2dc939a5bd2628b4fce42bba62a7968680a883a77c5726e54c5d2c2f4491`. A first read verified the opening and placement banner on consecutive native frames. The Team Planner provides a case where the lobby health display remains readable while the modal covers the board and replaces the shop. The HUD has traits consistent with Set 19. Exact patch and independent review are pending.
- Setsuko `2947013412` is a separate holdout candidate. The 720p60 source envelope spans `[1958.133,4381.333)` across 241 consecutive HLS segments with SHA-256 `a55862f5921da935308a226d0338ceaa6b97fd903b14ea4d509a18c3ab061a41`. It decoded 145,392 strictly increasing PTS values on a `1/90000` time base. A first read found the round 1-1 opening, a 7-1 end-of-combat scene, and an explicit in-game placement banner before the lobby. Exact evidence and proposed bounds are in private scratch for independent review.
- PO requests `SET19-ATTACH-PROBE-01-A` and `SET19-ATTACH-PROBE-01-B` use a synthetic six-second MP4 to test video upload and pixel access separately from PNG access. The prompt and attachment hashes are in the private handoff. These requests are outside the scored benchmark.

## Combat-action development handoff

See [the continuation handoff](vod-combat-actions.md) for schema decisions, short-clip evidence, fresh-chat results and commands.
