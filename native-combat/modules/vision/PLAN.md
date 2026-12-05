# A02 prototype implementation plan

Approved task A02 is the scope; this is a local implementation plan, not a shared contract. Work from master 013450a6d57ad766401660e6999fa92f99cceb42; read native baseline 6536691da6d5f6b3810454b05938f1968756df29 only. No shared changes.

- [ ] RED: synthetic scenes drawn independently from detector, hand-labelled bounding boxes, fractions and digit text; required tests for occlusion, crossings, popup overlap and original PTS.
- [ ] GREEN: strict frames.v1 manifest reader, calibrated RGB rectangular anchor detector, separate bar crop reader, slot calibration, conservative one-to-one track association, strict template popup OCR with abstention and visible-only timing; local versioned observations.
- [ ] Evaluate frozen synthetic labels by frame/field/bbox; report precision/recall/abstention, unmatched predictions, gallery. Explicit real-data blocker and source hashes.
- [ ] Verify fresh tests, inspect diff, publish only owned files on A02 branch with expected HEAD; independently read back and compare blob hashes. No merge/PR.

Alternatives: neural detection needs labeled real footage (unavailable); per-frame manually assigned crops alone do not exercise tracking/detection. Chosen conservative pixel/template prototype is deterministic and supports externally calibrated profiles but not established as TFT vision. No automatic board calibration or real UI OCR quality claim. Pixel confidence is a heuristic acceptance score, not a calibrated probability. Popup observations are samples, never damage events. Treat hidden/unobservable facts as null.
