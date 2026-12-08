#!/usr/bin/env python3
"""Active Learning multi-tab rich VOD labeler (Tier 0 LocalVision -> 1x extra_high -> auto 3x tie-break)."""

from __future__ import annotations

import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable
import urllib.request

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
LOCAL_VISION_ROOT = REPO_ROOT / "packages" / "local-vision"
if str(LOCAL_VISION_ROOT) not in sys.path:
    sys.path.insert(0, str(LOCAL_VISION_ROOT))

from gatekeeper import reject_sealed, reject_sealed_path  # noqa: E402
from web_gateway_client import _validate_base_url_transport, resolve_api_key  # noqa: E402

SCHEMA_ACTIVE_BATCH = "tft.vod.active_learning.v1"
VALID_PHASES = frozenset({"planning", "combat", "carousel", "other"})


def _reject_nonfinite_json(const: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {const}")


def _build_contact_sheets(frames: list[dict[str, Any]], sheets_dir: Path) -> list[Path]:
    """Pack groups of up to 4 frames into 1920x1080 (960x540/panel) JPEG sheets."""
    reject_sealed_path(sheets_dir, "sheets_dir")
    from PIL import Image, ImageDraw  # noqa: PLC0415

    sheets_dir.mkdir(parents=True, exist_ok=True)
    sheet_paths: list[Path] = []
    positions = [(0, 0), (960, 0), (0, 540), (960, 540)]
    for s_idx in range(0, len(frames), 4):
        group = frames[s_idx : s_idx + 4]
        canvas = Image.new("RGB", (1920, 1080), (0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        for local_i, fmeta in enumerate(group):
            px, py = positions[local_i]
            frame_p = Path(fmeta["path"])
            reject_sealed_path(frame_p, "frame path")
            with Image.open(frame_p) as im:
                rgb = im.convert("RGB")
                if rgb.size != (960, 540):
                    rgb = rgb.resize((960, 540), Image.Resampling.LANCZOS)
                canvas.paste(rgb, (px, py))
            tag = f"F{fmeta['global_idx']:02d} t={fmeta['t_sec']}s"
            draw.rectangle((px + 6, py + 6, px + 150, py + 28), fill=(10, 14, 22))
            draw.text((px + 12, py + 11), tag, fill=(240, 244, 255))
        out_p = sheets_dir / f"sheet_{(s_idx // 4) + 1:02d}.jpg"
        canvas.save(out_p, format="JPEG", quality=88, optimize=True)
        sheet_paths.append(out_p)
    return sheet_paths


def _strip_json(raw_text: str) -> dict[str, Any] | None:
    txt = (raw_text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)\s*```", txt, re.S | re.I)
    if m:
        txt = m.group(1).strip()
    m2 = re.search(r"\{.*\}", txt, re.S)
    if m2:
        txt = m2.group(0)
    try:
        obj = json.loads(txt, parse_constant=_reject_nonfinite_json)
        return obj if isinstance(obj, dict) else None
    except (json.JSONDecodeError, ValueError):
        return None


def _extract_content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return ""


def _opt_int(val: Any) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)) and math.isfinite(val) and val >= 0:
        return int(round(val))
    return None


def _normalize_frame(raw: dict[str, Any], expected_t: float | None, global_idx: int) -> dict[str, Any]:
    hud_raw = raw.get("hud_visible")
    hud = hud_raw if isinstance(hud_raw, bool) else None
    stage = str(raw["stage"]).strip() if isinstance(raw.get("stage"), str) and raw["stage"].strip() else None
    gold = _opt_int(raw.get("gold"))
    level = _opt_int(raw.get("level"))
    hp = _opt_int(raw.get("hp"))
    board_cnt = _opt_int(raw.get("board_unit_count"))
    phase = raw.get("combat_phase") if raw.get("combat_phase") in VALID_PHASES else None

    if hud is not True:
        stage = gold = level = hp = board_cnt = None
        slots = None
    else:
        raw_slots = raw.get("shop_slots")
        slots = None
        if isinstance(raw_slots, list) and len(raw_slots) == 5:
            norm_slots = []
            for si, s in enumerate(raw_slots, start=1):
                if not isinstance(s, dict):
                    norm_slots.append({"slot": si, "champion": None, "price": None})
                else:
                    champ = str(s["champion"]).strip() if isinstance(s.get("champion"), str) and s["champion"].strip() else None
                    norm_slots.append({"slot": si, "champion": champ, "price": _opt_int(s.get("price"))})
            slots = norm_slots

    return {
        "global_idx": global_idx,
        "t_sec": expected_t,
        "hud_visible": hud,
        "stage": stage,
        "gold": gold,
        "level": level,
        "hp": hp,
        "combat_phase": phase,
        "board_unit_count": board_cnt,
        "shop_slots": slots,
    }


def _audit_continuity(frames: list[dict[str, Any]]) -> dict[str, Any]:
    issues: list[str] = []
    prev_stage: tuple[int, int] | None = None
    prev_level: int | None = None
    prev_hp: int | None = None
    for row in frames:
        t = row["t_sec"]
        if row["hud_visible"] is not True:
            if any(row[k] is not None for k in ("stage", "gold", "level", "hp", "board_unit_count")):
                issues.append(f"t={t}s: non-visible HUD with non-null HUD values")
            continue
        if row["stage"] is not None:
            m = re.fullmatch(r"(\d+)-(\d+)", row["stage"])
            if not m:
                issues.append(f"t={t}s: invalid stage {row['stage']!r}")
            else:
                st = (int(m.group(1)), int(m.group(2)))
                if prev_stage is not None and st < prev_stage:
                    issues.append(f"t={t}s: stage regressed {prev_stage} -> {st}")
                else:
                    prev_stage = st
        if row["level"] is not None:
            if prev_level is not None and row["level"] < prev_level:
                issues.append(f"t={t}s: level regressed {prev_level} -> {row['level']}")
            else:
                prev_level = row["level"]
        if row["hp"] is not None:
            if prev_hp is not None and row["hp"] > prev_hp:
                issues.append(f"t={t}s: hp increased {prev_hp} -> {row['hp']}")
            else:
                prev_hp = row["hp"]
    return {"passed": len(issues) == 0, "issues": issues}


def _default_gateway_call(
    endpoint: str,
    api_key: str,
    prompt: str,
    sheet_paths: list[Path],
    thinking_mode: str,
    timeout_s: int,
) -> dict[str, Any]:
    _validate_base_url_transport(endpoint, bool(api_key))
    parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for sp in sheet_paths:
        b64 = base64.b64encode(sp.read_bytes()).decode("ascii")
        parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
    payload = {"messages": [{"role": "user", "content": parts}], "thinking_mode": thinking_mode}
    req = urllib.request.Request(
        f"{endpoint.rstrip('/')}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as r:
        return json.loads(r.read().decode("utf-8", "replace"), parse_constant=_reject_nonfinite_json)


def _run_local_vision_prescan(frames: list[dict[str, Any]], reader: Any | None) -> list[dict[str, Any]]:
    if reader is None:
        return [{"hudDetected": None, "gold": None, "level": None, "goldConf": None, "levelConf": None} for _ in frames]
    from PIL import Image  # noqa: PLC0415

    out: list[dict[str, Any]] = []
    for fmeta in frames:
        fp = Path(fmeta["path"])
        reject_sealed_path(fp, "frame path")
        with Image.open(fp) as im:
            res = reader.read(im.convert("RGB"))
        confs = res.get("confidences") or {}
        out.append(
            {
                "hudDetected": res.get("hudDetected"),
                "gold": res.get("gold"),
                "level": res.get("level"),
                "goldConf": confs.get("gold"),
                "levelConf": confs.get("level"),
            }
        )
    return out


def _tier0_disagreements(
    local_rows: list[dict[str, Any]],
    vlm_rows: list[dict[str, Any]],
    min_conf: float = 92.0,
) -> list[str]:
    diffs: list[str] = []
    for loc, vlm in zip(local_rows, vlm_rows):
        t = vlm["t_sec"]
        gconf = loc.get("goldConf")
        lconf = loc.get("levelConf")
        high_conf_gold = loc.get("gold") is not None and gconf is not None and gconf >= min_conf
        high_conf_level = loc.get("level") is not None and lconf is not None and lconf >= min_conf
        if vlm["hud_visible"] is not True:
            if loc.get("hudDetected") is True and (high_conf_gold or high_conf_level):
                diffs.append(f"t={t}s: tier0 detected HUD confidently while vlm reported {vlm['hud_visible']!r}")
            continue
        if high_conf_gold and vlm["gold"] is not None and loc["gold"] != vlm["gold"]:
            diffs.append(f"t={t}s: gold tier0={loc['gold']} ({gconf}%) != vlm={vlm['gold']}")
        if high_conf_level and vlm["level"] is not None and loc["level"] != vlm["level"]:
            diffs.append(f"t={t}s: level tier0={loc['level']} ({lconf}%) != vlm={vlm['level']}")
    return diffs


def _consensus_frames(valid_runs: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    n_runs = len(valid_runs)
    n_frames = len(valid_runs[0])
    merged: list[dict[str, Any]] = []
    for fi in range(n_frames):
        base = valid_runs[0][fi]
        row: dict[str, Any] = {"global_idx": base["global_idx"], "t_sec": base["t_sec"]}
        hud_val, _ = Counter(r[fi]["hud_visible"] for r in valid_runs).most_common(1)[0]
        row["hud_visible"] = hud_val
        if hud_val is not True:
            for field in ("stage", "gold", "level", "hp", "combat_phase", "board_unit_count"):
                row[field] = None
            row["shop_slots"] = None
            merged.append(row)
            continue

        visible_runs = [r for r in valid_runs if r[fi]["hud_visible"] is True]
        for field in ("stage", "gold", "level", "hp", "combat_phase", "board_unit_count"):
            val, _ = Counter(r[fi][field] for r in visible_runs).most_common(1)[0]
            row[field] = val

        if any(r[fi]["shop_slots"] is not None for r in visible_runs):
            slots = []
            for si in range(5):
                slot_vals = [
                    (r[fi]["shop_slots"][si]["champion"], r[fi]["shop_slots"][si]["price"])
                    if r[fi]["shop_slots"]
                    else (None, None)
                    for r in visible_runs
                ]
                (ch, pr), cnt = Counter(slot_vals).most_common(1)[0]
                slots.append({"slot": si + 1, "champion": ch, "price": pr, "agree": f"{cnt}/{n_runs}"})
            row["shop_slots"] = slots
        else:
            row["shop_slots"] = None
        merged.append(row)
    return merged


def label_segment_active(
    manifest_path: Path,
    *,
    endpoint: str,
    api_key: str,
    thinking_mode: str = "extra_high",
    timeout_s: int = 540,
    local_reader: Any | None = None,
    gateway_fn: Callable[..., dict[str, Any]] = _default_gateway_call,
) -> dict[str, Any]:
    """Label one 60s chunks_manifest.json using Tier0 LocalVision + 1x VLM + auto 3x tie-break."""
    reject_sealed_path(manifest_path, "manifest_path")
    _validate_base_url_transport(endpoint, bool(api_key))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    reject_sealed(manifest, "manifest")

    all_frames: list[dict[str, Any]] = []
    idx_counter = 1
    for ch in manifest.get("chunks") or []:
        for fr in ch.get("frames") or []:
            reject_sealed(fr, "frame")
            raw_fp = fr.get("path")
            if not raw_fp:
                raise ValueError(f"Frame missing path in {manifest_path}")
            reject_sealed_path(Path(str(raw_fp)), "frame path")
            item = dict(fr)
            item["global_idx"] = idx_counter
            idx_counter += 1
            all_frames.append(item)
    if not all_frames:
        raise ValueError(f"No frames in {manifest_path}")

    local_rows = _run_local_vision_prescan(all_frames, local_reader)
    m_hash = hashlib.sha256(str(manifest_path.resolve(strict=False)).encode("utf-8")).hexdigest()[:10]
    sheets_dir = manifest_path.parent / f"active_sheets_{m_hash}"
    sheets = _build_contact_sheets(all_frames, sheets_dir)
    t_secs: list[float | None] = []
    for f in all_frames:
        tv = f.get("t_sec")
        t_secs.append(float(tv) if isinstance(tv, (int, float)) and not isinstance(tv, bool) and math.isfinite(tv) else None)
    prompt = (
        f"TFT Set 19 Vision labeler for {len(sheets)} attached 2x2 sheets (F01..F{len(all_frames):02d} at t={t_secs}). "
        f"For each frame extract hud_visible(bool), stage(str|null), gold(int|null), level(int|null), hp(int|null), "
        f"shop_slots(5x {{slot,champion,price}} or null), board_unit_count(int|null), combat_phase(planning|combat|carousel|other|null). "
        f"List events [{{t_sec,type,summary,target_champions_or_hex}}]. Use null if unseen. Return ONLY JSON {{frames:[...],events:[...]}}."
    )

    errors: list[str] = []

    def _one_pass() -> tuple[list[dict[str, Any]] | None, list[dict[str, Any]]]:
        try:
            resp = gateway_fn(endpoint, api_key, prompt, sheets, thinking_mode, timeout_s)
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
            return None, []
        raw_content = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content")
        parsed = _strip_json(_extract_content_text(raw_content))
        raw_frames = parsed.get("frames") if isinstance(parsed, dict) else None
        if not isinstance(raw_frames, list) or len(raw_frames) != len(all_frames):
            return None, []
        if not all(isinstance(x, dict) for x in raw_frames):
            return None, []
        norm = [_normalize_frame(raw_frames[i], t_secs[i], i + 1) for i in range(len(all_frames))]
        evs = parsed.get("events") if isinstance(parsed.get("events"), list) else []
        return norm, evs

    valid_runs: list[list[dict[str, Any]]] = []
    events: list[dict[str, Any]] = []
    first_frames, first_evs = _one_pass()
    if first_frames is not None:
        valid_runs.append(first_frames)
        events = first_evs

    need_tiebreak = first_frames is None
    reasons: list[str] = []
    if first_frames is not None:
        cont = _audit_continuity(first_frames)
        if not cont["passed"]:
            need_tiebreak = True
            reasons.extend(cont["issues"])
        diffs = _tier0_disagreements(local_rows, first_frames)
        if diffs:
            need_tiebreak = True
            reasons.extend(diffs)
    else:
        reasons.append("tier1_parse_failed")

    if need_tiebreak:
        for _ in range(2):
            f_next, ev_next = _one_pass()
            if f_next is not None:
                valid_runs.append(f_next)
                if not events and ev_next:
                    events = ev_next

    if not valid_runs:
        return {
            "manifest_path": str(manifest_path),
            "evidence_kind": manifest.get("evidence_kind") or "unknown",
            "tier": "failed",
            "sessions_used": 3 if need_tiebreak else 1,
            "sessions_valid": 0,
            "tiebreak_reasons": reasons + errors,
            "frames": None,
            "events": [],
        }

    merged = _consensus_frames(valid_runs)
    return {
        "manifest_path": str(manifest_path),
        "evidence_kind": manifest.get("evidence_kind") or "unknown",
        "tier": "tiebreak_3x" if need_tiebreak else "fast_1x",
        "sessions_used": 3 if need_tiebreak else 1,
        "sessions_valid": len(valid_runs),
        "tiebreak_reasons": reasons,
        "continuity": _audit_continuity(merged),
        "frames": merged,
        "events": events,
    }


def run_batch_active(
    manifest_paths: list[Path],
    *,
    endpoints: list[str],
    api_key: str,
    workers: int | None = None,
    thinking_mode: str = "extra_high",
    local_reader: Any | None = None,
    gateway_fn: Callable[..., dict[str, Any]] = _default_gateway_call,
) -> dict[str, Any]:
    """Dispatch multiple 60s segments concurrently across one or more gateway endpoints."""
    if not endpoints:
        raise ValueError("At least one gateway endpoint is required")
    key = resolve_api_key(api_key)
    for ep in endpoints:
        _validate_base_url_transport(ep, bool(key))
    for mp in manifest_paths:
        reject_sealed_path(mp, "manifest_path")

    t0 = time.time()
    max_workers = max(1, workers if workers is not None else len(endpoints))
    results: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [
            ex.submit(
                label_segment_active,
                mp,
                endpoint=endpoints[idx % len(endpoints)],
                api_key=key,
                thinking_mode=thinking_mode,
                local_reader=local_reader,
                gateway_fn=gateway_fn,
            )
            for idx, mp in enumerate(manifest_paths)
        ]
        for fut in as_completed(futs):
            results.append(fut.result())

    results.sort(key=lambda r: r["manifest_path"])
    fast_cnt = sum(1 for r in results if r["tier"] == "fast_1x")
    tie_cnt = sum(1 for r in results if r["tier"] == "tiebreak_3x")
    kinds = {r.get("evidence_kind", "unknown") for r in results}
    batch_kind = next(iter(kinds)) if len(kinds) == 1 else "unknown"
    return {
        "schema": SCHEMA_ACTIVE_BATCH,
        "evidence_kind": batch_kind,
        "total_segments": len(results),
        "fast_1x_count": fast_cnt,
        "tiebreak_3x_count": tie_cnt,
        "failed_count": sum(1 for r in results if r["tier"] == "failed"),
        "endpoints_used": len(endpoints),
        "wall_s": round(time.time() - t0, 2),
        "segments": results,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifests", type=Path, nargs="+", required=True, help="One or more chunks_manifest.json paths.")
    p.add_argument("--endpoints", default="http://127.0.0.1:3030", help="Comma-separated gateway base URLs.")
    p.add_argument("--api-key", default=None, help="Gateway bearer key (defaults to GPT_WEB_GATEWAY_API_KEY env).")
    p.add_argument("--workers", type=int, default=None)
    p.add_argument("--thinking-mode", default="extra_high")
    p.add_argument("--no-local-vision", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)

    reject_sealed_path(args.out, "output path")
    for mp in args.manifests:
        reject_sealed_path(mp, "manifest_path")

    api_key = resolve_api_key(args.api_key)
    reader = None
    if not args.no_local_vision:
        try:
            from tft_local_vision.digit_reader import LocalHudVisionReader  # noqa: PLC0415

            reader = LocalHudVisionReader()
        except Exception as exc:
            print(f"[active_learning] LocalVision disabled ({type(exc).__name__}: {exc})", file=sys.stderr)
            reader = None

    endpoints = [u.strip() for u in args.endpoints.split(",") if u.strip()]
    report = run_batch_active(
        args.manifests,
        endpoints=endpoints,
        api_key=api_key,
        workers=args.workers,
        thinking_mode=args.thinking_mode,
        local_reader=reader,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "total_segments": report["total_segments"],
                "fast_1x": report["fast_1x_count"],
                "tiebreak_3x": report["tiebreak_3x_count"],
                "failed": report["failed_count"],
                "wall_s": report["wall_s"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
