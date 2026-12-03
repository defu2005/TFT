# Handoff: TFT Set 19 VOD labeling Codex skill

- Branch: `codex/set19-vod-labeling-preflight`
- Base commit: `fa2355c` (preflight and workflow hardening)
- Skill packaging commit: the current branch HEAD
- Agent: Codex
- Date: 2026-12-04
- Status: complete

## Goal

Package the Set 19 VOD labeling workflow as a project-discoverable Codex skill using the official `skill-creator` initializer and validator. Preserve the existing labeling contract and make the skill tools usable from an extracted standalone package.

## Completed

- Created `.agents/skills/tft-set19-vod-labeling/` with `SKILL.md`, `agents/openai.yaml`, contract and chat prompt references, pinned schema, requirements, and portable copies of the pack, preflight, companion, validator, and scoring scripts.
- Initialized with OpenAI's official `init_skill.py`, generated `agents/openai.yaml`, and passed official `quick_validate.py` (`Skill is valid!`).
- Ran the bundled preflight against the verified transition fixture and native frame map. Result: valid, no event, owner, or coverage-conflict findings.
- Ran the bundled strict companion validator against the fixture and original source media. Result: valid.
- Kept pilot media, answer files, and private scoring data outside the repository.

## Decisions and maintenance

- The installable skill name is `tft-set19-vod-labeling`. It is project-scoped and is available to Codex sessions opened in this repository. The generated default prompt invokes `$tft-set19-vod-labeling`.
- Bundled scripts are a portable snapshot of `vod-labeling/`. Keep both copies synchronized when changing the canonical implementation.
- The previous A/B chat submissions are not relabeled or rewritten by this packaging change. Their raw files and diagnostics remain under `/workspace/scratch/set19-pilot/ab-76db768/results/` and `/workspace/scratch/set19-pilot/preflight-improvement/`.

## Continue

1. Check `git status --short --branch` and the latest commit.
2. Read this file and `vod-labeling/README.md` before updating the skill or its canonical scripts.
3. Validate the skill with `quick_validate.py`, then run the bundled `preflight.py` and `companions.py` against a known frame map before publishing changes.
4. For standalone installation, copy or zip the complete `.agents/skills/tft-set19-vod-labeling/` directory into the Codex skills directory. In-repository discovery needs no separate install.
