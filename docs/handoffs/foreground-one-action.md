# Foreground one-action pilot (draft)

Base: `6578e0a9293199eddbeaa35420f17c1043bd189d` (PR 195).
The read-only `tools/windows-coach` package and its tests are unchanged. The
new runner mode is deliberately limited to one attempted gesture per process;
existing dry-run and in-process Tk fixture behavior remain the defaults.

## Owned sandbox verification

Use an isolated interactive Windows desktop, no client open, and a single
operator. Install the project's existing Python dependencies and pywin32.
From the repository root (PowerShell):

```powershell
$env:PYTHONPATH = 'scripts;tft-sim/scripts;packages/local-vision;packages/hud-ocr'
python -m pytest -q scripts/test_foreground_dispatch.py scripts/test_foreground_runner.py scripts/test_window_student.py tft-sim/tests/test_replay_hud_purchase.py
# Explicit opt-in: actual cursor only on a newly created, owned Tk canvas.
$env:TFT_OWNED_CURSOR_SMOKE = '1'
python -m pytest -q scripts/test_foreground_dispatch.py -k native_owned_tk_click
Remove-Item Env:TFT_OWNED_CURSOR_SMOKE
```

The deterministic desktop model exercises stale HUD, cursor movement, focus,
Z-order occlusion, out-of-bounds and replaced target, deadline equality, partial
drag cleanup, and one-attempt behavior. The runner fixtures exercise matching,
contradictory, and missing OCR feedback, hover mutation, focus loss, occlusion,
and final sample without a feedback opportunity. The native smoke test is
skipped without explicit opt-in or if the owned canvas cannot be safely bound.
Run the original read-only package tests separately; do not repurpose them.

## Gate before any authorized PBE input (HOLD until evidence)

* Independent review and CI at the exact new SHA; run the original runner and
  read-only package tests, plus owned native Windows smoke (not skipped).
* Operator records PBE build/patch, approved test lobby, client HWND and PID,
  resolution/physical origin, DPI, foreground root, checkpoint SHA-256, and
  labeled self-planning view/phase reference. Verify the capture and a dry-run
  checkpoint proposal on the exact same layout. No other operator or overlay.
* `window-student.py` requires explicit `--foreground-dispatch`,
  `--expected-pid`, existing pinned HWND/checkpoint/planning-reference and anchor
  flags, a NEW `--evidence-dir`, and at least three samples. Choose refresh and
  feedback bounds from measured fixture timings, not by disabling validation.
  Omit the foreground flag for the initial read-only preflight.
* Stop after one attempt, including any partial input, contradictory feedback,
  expired capture or missing evidence. Never retry an unknown outcome. Record
  `events.jsonl`, `summary.json`, `foreground-before.png` with SHA-256, final
  frame(s), target binding, gesture and physical coordinates, time, exact
  visible slot/price/gold or XP/shop change and whether there was intervention.
  A sent gesture is not a receipt; a matching visible transition is correlation,
  not proof of attribution or a full match. Position feedback does not establish
  unit identity. For the first pilot prefer a checkpoint-selected shop purchase
  with independently legible before/after gold and slot.

Limitations: pixel-exact final HUD and endpoint checks may reject legitimate
animation/hover; no automatic foreground acquisition, no alternate targets,
no retries, no hooks/memory/network inspection. Windows foreground and hit-test
checks cannot make native desktop input atomic with validation. A focus change
can race a native call; cleanup releases only the held button, and any ambiguous
attempt is terminal. Window identity is a snapshot (HWND/root/thread/PID/class/
title/physical rectangle), not a guarantee against identical handle reuse.
Top-level occlusion checks are conservative; same-process child content and
composited surfaces are not fully modeled. Isolated desktop and human supervision
remain necessary. Neither native Windows results nor live PBE results are claimed
by the deterministic tests.
