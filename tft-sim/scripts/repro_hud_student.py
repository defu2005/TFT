#!/usr/bin/env python3
"""One-command reproducibility verifier for the Live Set 19 HUD student checkpoint.

Separates two inference paths explicitly:
  1. image_hud (primary): runs ``propose_hud_image.frame_proposal`` over 1920x1080
     RGB frames + HUD JSON (including ``robin_inspection_layout`` board/bench counting,
     unknown-price/HP sweeps, and explicit separation of active ``hold`` vs abstention).
  2. robin_vod (secondary): runs ``hud_policy.hud_input`` + ``pick`` directly on the
     public hand-read planning samples in ``manifests/evidence/m1-teacher-robin-rich.json``.

Optionally replays external local ``(image, hud)`` pairs via ``--frames-manifest``
without committing private screenshots or checkpoint weights to Git.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DEFAULT_MANIFEST = SCRIPT_DIR.parent / "docs" / "hud-student-repro-v1.json"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from hud_policy import action_name, hud_input, pick, uses_shop_pairs  # noqa: E402
from propose_hud_image import frame_proposal, proposal  # noqa: E402

SCHEMA_REPORT = "tft.hud_student.repro_report.v1"
SCHEMA_REFERENCE = "tft.hud_student.repro_reference.v1"
VALID_OUTCOME_KINDS = (
    "proposal_action",
    "proposal_hold",
    "abstain_missing",
    "abstain_ambiguous",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def current_git_head(repo_root: Path = REPO_ROOT) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except OSError:
        return None
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def classify_frame_proposal(result: dict[str, Any]) -> str:
    """Explicitly separate active hold from missing-evidence and ambiguous abstentions."""
    if "missing" in result:
        return "abstain_missing"
    if "proposal" not in result:
        return "abstain_ambiguous"
    if result["proposal"] == "hold":
        return "proposal_hold"
    return "proposal_action"


def render_synthetic_robin_frame(board_count: int, bench_slots: list[int]) -> Image.Image:
    """Render a deterministic 1920x1080 RGB frame with green bars matching robin_inspection_layout."""
    if not (0 <= board_count <= 10):
        raise ValueError(f"board_count must be in 0..10, got {board_count}")
    if any(not isinstance(slot, int) or isinstance(slot, bool) or not (0 <= slot < 9) for slot in bench_slots):
        raise ValueError(f"bench_slots must contain unique integers in 0..8, got {bench_slots!r}")
    if len(set(bench_slots)) != len(bench_slots):
        raise ValueError(f"duplicate bench slot in {bench_slots!r}")

    width, height = 1920, 1080
    frame = Image.new("RGB", (width, height), (18, 24, 34))
    draw = ImageDraw.Draw(frame)
    bar_half_w = 30  # 60 px wide; robin_inspection_layout accepts [54, 67.5] at 1920x1080
    bar_h = 4        # >= 3 consecutive rows required at scale=1.5
    green = (0, 220, 0)

    # Board bars: first < 453 * 1.5 = 679.5, within x in [352, 1456).
    for idx in range(board_count):
        row_idx, col_idx = divmod(idx, 5)
        cx = 460 + col_idx * 180
        y0 = 340 + row_idx * 120
        draw.rectangle([cx - bar_half_w, y0, cx + bar_half_w - 1, y0 + bar_h - 1], fill=green)

    # Bench bars: first >= 680 and < 762, centered at (0.213 + slot * 0.063) * 1920.
    bench_y0 = 710
    for slot in sorted(bench_slots):
        cx = round((0.213 + slot * 0.063) * width)
        draw.rectangle(
            [cx - bar_half_w, bench_y0, cx + bar_half_w - 1, bench_y0 + bar_h - 1],
            fill=green,
        )

    return frame


def load_and_verify_checkpoint(
    checkpoint_path: Path,
    *,
    expected_sha256: str | None,
    expected_shapes: dict[str, list[int]] | None = None,
    allow_unverified: bool = False,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Checkpoint file not found: {checkpoint_path}")

    actual_sha256 = sha256_file(checkpoint_path)
    sha_matches = expected_sha256 is not None and actual_sha256 == expected_sha256
    if expected_sha256 is not None and not sha_matches and not allow_unverified:
        raise ValueError(
            "Checkpoint SHA-256 mismatch: "
            f"expected {expected_sha256}, got {actual_sha256}. "
            "Pass --allow-unverified-checkpoint only for synthetic/test weights."
        )

    with np.load(checkpoint_path, allow_pickle=False) as archive:
        missing_keys = [k for k in ("w", "v") if k not in archive]
        if missing_keys:
            raise ValueError(f"Checkpoint missing required arrays: {missing_keys}")
        w = np.array(archive["w"], copy=True)
        v = np.array(archive["v"], copy=True)

    if w.ndim != 2 or v.ndim != 2:
        raise ValueError(f"Expected 2D arrays w and v, got {w.shape} and {v.shape}")
    if not (np.all(np.isfinite(w)) and np.all(np.isfinite(v))):
        raise ValueError("Checkpoint contains non-finite weights")
    uses_shop_pairs(w)  # Validates input width in (14, 15, 25)
    if w.shape[1] != v.shape[0] or v.shape[1] != 26:
        raise ValueError(f"Incompatible checkpoint matrix shapes: w={w.shape}, v={v.shape}")

    shape_matches = True
    if expected_shapes is not None:
        exp_w = tuple(expected_shapes["w"])
        exp_v = tuple(expected_shapes["v"])
        shape_matches = (tuple(w.shape) == exp_w) and (tuple(v.shape) == exp_v)
        if not shape_matches and not allow_unverified:
            raise ValueError(
                f"Checkpoint shape mismatch: expected w={exp_w}, v={exp_v}; got w={w.shape}, v={v.shape}"
            )

    meta = {
        "sha256": actual_sha256,
        "expectedSha256": expected_sha256,
        "sha256Verified": sha_matches,
        "shapeVerified": shape_matches,
        "shapes": {"w": list(w.shape), "v": list(v.shape)},
        "sharedOffers": w.shape[0] == 14,
        "usesShopPairs": uses_shop_pairs(w),
    }
    return {"w": w, "v": v}, meta


def _summarize_case(case_id: str, evidence_kind: str, result: dict[str, Any]) -> dict[str, Any]:
    outcome_kind = classify_frame_proposal(result)
    entry: dict[str, Any] = {
        "id": case_id,
        "evidenceKind": evidence_kind,
        "outcomeKind": outcome_kind,
        "proposal": result.get("proposal"),
        "missing": result.get("missing"),
        "possible": result.get("possible"),
        "boardCandidates": result.get("boardCandidates"),
        "benchCandidates": result.get("benchCandidates"),
        "observedHp": result.get("observedHp"),
    }
    if "unknownPriceSlots" in result:
        entry["unknownPriceSlots"] = result["unknownPriceSlots"]
    if "xpClicks" in result:
        entry["xpClicks"] = result["xpClicks"]
    return entry


def run_image_hud_slice(
    manifest: dict[str, Any],
    weights: dict[str, np.ndarray],
) -> dict[str, Any]:
    cases_out: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()

    for case in manifest["imageHudCases"]:
        layout = case["layout"]
        frame = render_synthetic_robin_frame(layout["boardCount"], layout["benchSlots"])
        result = frame_proposal(
            frame,
            case["hud"],
            weights,
            plan_xp_batch=bool(case.get("planXpBatch", False)),
        )
        entry = _summarize_case(case["id"], case["evidenceKind"], result)
        if entry["outcomeKind"] != "abstain_missing":
            if entry["boardCandidates"] != layout["boardCount"] or entry["benchCandidates"] != len(layout["benchSlots"]):
                raise RuntimeError(
                    f"Synthetic layout mismatch on {case['id']}: "
                    f"expected board={layout['boardCount']} bench={len(layout['benchSlots'])}, "
                    f"detected board={entry['boardCandidates']} bench={entry['benchCandidates']}"
                )
        counts[entry["outcomeKind"]] += 1
        cases_out.append(entry)

    return {
        "executionPath": "propose_hud_image.frame_proposal",
        "evidenceKind": "synthetic_fixture",
        "total": len(cases_out),
        "outcomeCounts": {k: counts.get(k, 0) for k in VALID_OUTCOME_KINDS},
        "cases": cases_out,
    }


def run_robin_vod_slice(
    manifest: dict[str, Any],
    weights: dict[str, np.ndarray],
    *,
    repo_root: Path = REPO_ROOT,
) -> dict[str, Any]:
    vod_cfg = manifest["publicVodSlice"]
    events_path = repo_root / vod_cfg["eventsPath"]
    windows_path = repo_root / vod_cfg["windowsPath"]

    actual_events_sha = sha256_file(events_path)
    expected_events_sha = vod_cfg.get("eventsSha256")
    if expected_events_sha and actual_events_sha != expected_events_sha:
        raise ValueError(
            f"Public VOD events SHA-256 mismatch: expected {expected_events_sha}, got {actual_events_sha}"
        )

    events = json.loads(events_path.read_text(encoding="utf-8"))["events"]
    cases = json.loads(windows_path.read_text(encoding="utf-8"))["cases"]
    w, v = weights["w"], weights["v"]
    pair_flag = uses_shop_pairs(w)
    shared_flag = w.shape[0] == 14

    rows_out: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    for row in events:
        o = row["observation"]
        if (
            o.get("view_mode") != "self"
            or o.get("combat_phase") != "planning"
            or o.get("reroll_price") != 2
            or o.get("board_capacity") != o.get("level")
            or len(o.get("shop", [])) != 5
            or not all(o["shop"])
        ):
            continue
        x, legal = hud_input(
            o["gold"],
            o["hp"],
            o["level"],
            int(o["xp"].split("/")[0]),
            o["board_unit_count"],
            o["bench_count"],
            [s[1] for s in o["shop"]],
            [s[0] for s in o["shop"]] if pair_flag else None,
            shared=shared_flag,
        )
        picked = action_name(pick(w, v, x, legal))
        outcome_kind = "proposal_hold" if picked == "hold" else "proposal_action"
        counts[outcome_kind] += 1
        candidates = [
            c["action"]
            for c in cases
            if c["seq"] == row["seq"] and c.get("before", o).get("t_sec") == o["t_sec"]
        ]
        rows_out.append(
            {
                "id": f"robin_seq{row['seq']}_t{o['t_sec']}",
                "seq": row["seq"],
                "second": o["t_sec"],
                "stage": o.get("stage"),
                "outcomeKind": outcome_kind,
                "proposal": picked,
                "observedHumanActions": candidates,
            }
        )

    return {
        "executionPath": "hud_policy.hud_input_only",
        "evidenceKind": vod_cfg["evidenceKind"],
        "eventsPath": vod_cfg["eventsPath"],
        "eventsSha256": actual_events_sha,
        "total": len(rows_out),
        "outcomeCounts": {k: counts.get(k, 0) for k in VALID_OUTCOME_KINDS},
        "cases": rows_out,
    }


def run_local_frames_manifest(
    frames_manifest_path: Path,
    weights: dict[str, np.ndarray],
) -> dict[str, Any]:
    """Replay external local (image, hud) pairs through propose_hud_image.proposal()."""
    raw = json.loads(frames_manifest_path.read_text(encoding="utf-8-sig"))
    base_dir = frames_manifest_path.resolve().parent
    items = raw["frames"] if isinstance(raw, dict) and "frames" in raw else raw
    if not isinstance(items, list):
        raise ValueError("frames manifest must be a JSON list or an object with a 'frames' list")

    cases_out: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    for idx, item in enumerate(items):
        case_id = str(item.get("id", f"local_{idx:03d}"))
        image_path = Path(item["image"])
        hud_path = Path(item["hud"])
        if not image_path.is_absolute():
            image_path = base_dir / image_path
        if not hud_path.is_absolute():
            hud_path = base_dir / hud_path
        hud = json.loads(hud_path.read_text(encoding="utf-8-sig"))
        result = proposal(image_path, hud, weights)
        entry = _summarize_case(case_id, str(item.get("evidenceKind", "local_real_frame")), result)
        entry["imageSha256"] = result["imageSha256"]
        counts[entry["outcomeKind"]] += 1
        cases_out.append(entry)

    return {
        "executionPath": "propose_hud_image.proposal",
        "evidenceKind": "local_external_frames",
        "total": len(cases_out),
        "outcomeCounts": {k: counts.get(k, 0) for k in VALID_OUTCOME_KINDS},
        "cases": cases_out,
    }


def build_reference_payload(report: dict[str, Any]) -> dict[str, Any]:
    """Strip volatile metadata so the locked reference can be diffed cleanly across machines."""
    ref: dict[str, Any] = {
        "schema": SCHEMA_REFERENCE,
        "manifestSha256": report["manifestSha256"],
        "checkpointSha256": report["checkpoint"]["sha256"],
        "checkpointShapes": report["checkpoint"]["shapes"],
        "sharedOffers": report["checkpoint"]["sharedOffers"],
        "slices": {},
    }
    for slice_name, slice_data in report["slices"].items():
        ref["slices"][slice_name] = {
            "executionPath": slice_data["executionPath"],
            "evidenceKind": slice_data["evidenceKind"],
            "outcomeCounts": slice_data["outcomeCounts"],
            "cases": slice_data["cases"],
        }
    return ref


def compare_against_reference(
    report: dict[str, Any],
    reference: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if reference.get("schema") != SCHEMA_REFERENCE:
        errors.append(f"Unexpected reference schema: {reference.get('schema')!r}")
        return errors
    if report["manifestSha256"] != reference.get("manifestSha256"):
        errors.append(
            f"Manifest SHA-256 mismatch: run={report['manifestSha256']}, ref={reference.get('manifestSha256')}"
        )
    if report["checkpoint"]["sha256"] != reference.get("checkpointSha256"):
        errors.append(
            f"Checkpoint SHA-256 mismatch: run={report['checkpoint']['sha256']}, "
            f"ref={reference.get('checkpointSha256')}"
        )

    actual_slices = report["slices"]
    expected_slices = reference.get("slices", {})
    for slice_name, expected_slice in expected_slices.items():
        if slice_name not in actual_slices:
            errors.append(f"Missing slice in current run: {slice_name}")
            continue
        actual_cases = actual_slices[slice_name]["cases"]
        expected_cases = expected_slice["cases"]
        if len(actual_cases) != len(expected_cases):
            errors.append(
                f"Slice {slice_name}: length mismatch (run={len(actual_cases)}, ref={len(expected_cases)})"
            )
            continue
        for actual_case, expected_case in zip(actual_cases, expected_cases):
            if actual_case != expected_case:
                errors.append(
                    f"Slice {slice_name} case {expected_case.get('id')}: "
                    f"run={actual_case} != ref={expected_case}"
                )
    return errors


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Reproduce and verify Live Set 19 HUD student decisions with one command."
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        required=True,
        help="Path to local HUD student .npz weights (never committed to Git).",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Reproducibility manifest JSON (default: tft-sim/docs/hud-student-repro-v1.json).",
    )
    parser.add_argument(
        "--mode",
        choices=("image_hud", "robin_vod", "all"),
        default="all",
        help="Which public slice(s) to run (default: all, reporting image_hud and robin_vod separately).",
    )
    parser.add_argument(
        "--frames-manifest",
        type=Path,
        default=None,
        help="Optional local JSON listing external (image, hud) pairs outside Git to replay via proposal().",
    )
    parser.add_argument(
        "--reference",
        type=Path,
        default=None,
        help="Optional locked reference JSON; exits non-zero if hash or any decision differs.",
    )
    parser.add_argument(
        "--write-reference",
        type=Path,
        default=None,
        help="Optional output path to write a sanitized locked reference JSON from this run.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output path to save the full JSON report.",
    )
    parser.add_argument(
        "--allow-unverified-checkpoint",
        action="store_true",
        help="Allow running non-manifest/synthetic checkpoints (for unit tests only).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    manifest_path = args.manifest.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    manifest_sha = sha256_file(manifest_path)

    target = manifest["targetCheckpoint"]
    weights, ckpt_meta = load_and_verify_checkpoint(
        args.checkpoint,
        expected_sha256=target["sha256"],
        expected_shapes=target.get("expectedShapes"),
        allow_unverified=args.allow_unverified_checkpoint,
    )

    slices: dict[str, Any] = {}
    if args.mode in ("image_hud", "all"):
        slices["image_hud"] = run_image_hud_slice(manifest, weights)
    if args.mode in ("robin_vod", "all"):
        slices["robin_vod"] = run_robin_vod_slice(manifest, weights)
    if args.frames_manifest is not None:
        slices["local_frames"] = run_local_frames_manifest(args.frames_manifest, weights)

    report: dict[str, Any] = {
        "schema": SCHEMA_REPORT,
        "gitHead": current_git_head(),
        "manifestSha256": manifest_sha,
        "checkpoint": ckpt_meta,
        "slices": slices,
        "historicalUnreproducibleRecords": manifest.get("historicalUnreproducibleRecords", []),
    }

    exit_code = 0
    if args.reference is not None:
        reference = json.loads(args.reference.read_text(encoding="utf-8-sig"))
        diffs = compare_against_reference(report, reference)
        report["referenceVerification"] = {
            "passed": not diffs,
            "referenceSha256": sha256_file(args.reference),
            "mismatchCount": len(diffs),
            "mismatches": diffs,
        }
        if diffs:
            exit_code = 2

    if args.write_reference is not None:
        ref_payload = build_reference_payload(report)
        args.write_reference.parent.mkdir(parents=True, exist_ok=True)
        args.write_reference.write_text(json.dumps(ref_payload, indent=2) + "\n", encoding="utf-8")

    serialized = json.dumps(report, indent=2) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized, end="")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
