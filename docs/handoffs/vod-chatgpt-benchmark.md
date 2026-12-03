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
- Self-contained Extra High prompt: `eb9962324c0f77a2f7864f2f1e88193c45da078916ed211d3e99ff4873be917f`.
- Benchmark protocol: `e125f4bf03e8bf14147f3cf0cf27c04ef11edc0b9e3a8194af906841b4727e63`.
- Pinned Coach schema: `ca7bc49b033bcc32ef0b67ca0f0a4e96797a2e1ba3ce3da4b878e7b098a2a203`.

## Rights and blockers

- Local repo, scratch, terminal and unrestricted egress are available in this Cloud. Dependency work can use the declared requirements and existing environment.
- Permission to upload the real VOD and image pack to PO-managed ChatGPT Business Extra High has been requested and is pending. The public VOD URL and Twitch terms link do not establish this benchmark's upload rights.
- No approved cross-Cloud private artifact store is identified. `/workspace/scratch` is local only. Raw answers and sealed gold stay there until PO identifies an approved private handoff store.
- Permission to push a new branch has been requested and is pending. Do not push or open a PR before approval. No merge permission is requested.
- Existing PBE candidate `twitch/2930356089` remains unqualified because its Set/patch and PBE build are unverified.
- The existing A/B pilot and fixture tests predate this frozen protocol. They are exploratory and cannot satisfy the registered benchmark acceptance condition.

## Next steps after approvals

1. Register a dataset revision with qualified, VOD-disjoint development and holdout matches, exact field/frame denominators, independent gold annotations, adjudication log, and sealed key outside public Git and all model chats.
2. Make a separate PO request for each fresh A/B chat with a unique request ID, exact prompt text/hash, authorized input references and hashes, Extra High mode, and required three JSON outputs.
3. Collect raw results unchanged, score every run with preflight, strict companion validation and scorer, and report each domain separately.
4. Use an independently authorized Cloud and verify all hashes before reproducing scores.
5. Update this handoff with the next commit SHA and any remaining failures. Do not mark the goal complete before every frozen per-domain criterion is met.
