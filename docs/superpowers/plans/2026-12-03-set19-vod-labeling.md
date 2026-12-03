# Set 19 VOD labeling implementation plan

> Implementation uses the existing Cloud checkout on a dedicated branch. Run the tests for each deliverable before committing.

**Goal.** Send a blind pilot to the user's open Extra High chat and prepare reproducible video and image inputs, validation, and scoring for ordinary chats.

**Architecture.** Keep Coach's v1 schema pinned to the existing Set 19 contract. Add companion files for region ownership, planning cells, combat tracks and declared coverage. Use original frame PTS as the common key. Keep locked answers outside upload directories and full-size media outside Git.

**Steps**

- [ ] Recover the existing Set 19 scout clip and verify its SHA-256, frame count and PTS. Exercise MP4 and image attachments in Extra High. Record media acceptance separately from semantic reading.
- [ ] Add a standalone v1 validator with media metadata, authoritative frame PTS, evidence provenance, event detail requirements and future-snapshot checks. Test the upstream example and targeted invalid variants.
- [ ] Add companion contracts, an image-pack builder with deterministic native-frame decoding and a scorer for field status, per-region owner, planning cells, combat tracks and event intervals. Exercise origin mismatches and invisible-state gaps.
- [ ] Document the labeling skill, prompt, case matrix, and two isolated pilot inputs. Score actual responses only. Use two independent readings for unlocked answers and reserve a fresh clip for acceptance.
- [ ] Assemble the full match when there is verified footage and labeled chunks. Resolve overlap by source frame with explicit unknown gaps and publish current coverage and limits on the feature branch.

**Review focus.** A correct value under the wrong owner scores as incorrect. Missing footage and unread regions remain unknown. A later frame is never a pre-action feature. Native decoding or pixel scoring never claims semantic review. Frame PTS cannot be reconstructed from constant FPS when source timestamps disagree.
