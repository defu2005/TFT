#!/usr/bin/env python3
"""Active Learning multi-tab rich VOD labeler (Tier 0 LocalVision -> 1x extra_high full-extract -> auto 3x tie-break)."""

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

SCHEMA_ACTIVE_BATCH = "tft.vod.active_learning.v2"
VALID_PHASES = frozenset({"planning", "combat", "carousel", "other"})
VALID_VIEW_MODES = frozenset({"self", "scout", "combat", "carousel", "augment", "loading", "other"})
VALID_OWNERS = frozenset({"self", "opponent"})
VALID_EVENT_TYPES = frozenset(
    {
        "combat_start",
        "attack",
        "cast",
        "impact",
        "kill",
        "buy",
        "sell",
        "reroll",
        "level_up",
        "equip",
        "augment_pick",
        "phase_change",
    }
)


def _reject_nonfinite_json(const: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {const}")


def _draw_hex_grid_overlay(overlay_draw: Any, px: int, py: int, pw: int = 960, ph: int = 540) -> None:
    """Draw faint 4x7 self board coordinates (R0C0..R3C6) and B1..B9 bench ticks on one panel."""
    # Self board region matches standard 16:9 bottom half (~x 0.24..0.76, y 0.39..0.67); bench ~x 0.21..0.79, y 0.69..0.77
    x0 = px + pw * 0.255
    dx = (pw * 0.49) / 7.0
    y0 = py + ph * 0.415
    dy = (ph * 0.245) / 4.0
    r_dot = (100, 225, 255, 115)
    r_txt = (210, 245, 255, 165)
    for row in range(4):
        shift = 0.5 * dx if (row % 2 == 1) else 0.0
        cy = y0 + row * dy
        for col in range(7):
            cx = x0 + col * dx + shift
            overlay_draw.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=r_dot)
            overlay_draw.text((cx + 4, cy - 5), f"R{row}C{col}", fill=r_txt)
    bx0 = px + pw * 0.22
    bdx = (pw * 0.56) / 9.0
    by = py + ph * 0.725
    for slot in range(9):
        bx = bx0 + (slot + 0.5) * bdx
        overlay_draw.text((bx - 6, by), f"B{slot + 1}", fill=(255, 225, 130, 160))


def _build_contact_sheets(
    frames: list[dict[str, Any]],
    sheets_dir: Path,
    *,
    overlay_hex_grid: bool = True,
) -> list[Path]:
    """Pack groups of up to 4 frames into 1920x1080 (960x540/panel) JPEG sheets."""
    reject_sealed_path(sheets_dir, "sheets_dir")
    from PIL import Image, ImageDraw  # noqa: PLC0415

    sheets_dir.mkdir(parents=True, exist_ok=True)
    sheet_paths: list[Path] = []
    positions = [(0, 0), (960, 0), (0, 540), (960, 540)]
    for s_idx in range(0, len(frames), 4):
        group = frames[s_idx : s_idx + 4]
        canvas = Image.new("RGBA", (1920, 1080), (0, 0, 0, 255))
        for local_i, fmeta in enumerate(group):
            px, py = positions[local_i]
            frame_p = Path(fmeta["path"])
            reject_sealed_path(frame_p, "frame path")
            with Image.open(frame_p) as im:
                rgba = im.convert("RGBA")
                if rgba.size != (960, 540):
                    rgba = rgba.resize((960, 540), Image.Resampling.LANCZOS)
                canvas.paste(rgba, (px, py))

        overlay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for local_i, fmeta in enumerate(group):
            px, py = positions[local_i]
            if overlay_hex_grid:
                _draw_hex_grid_overlay(draw, px, py)
            tag = f"F{fmeta['global_idx']:02d} t={fmeta['t_sec']}s"
            draw.rectangle((px + 6, py + 6, px + 150, py + 28), fill=(10, 14, 22, 230))
            draw.text((px + 12, py + 11), tag, fill=(240, 244, 255, 255))

        merged = Image.alpha_composite(canvas, overlay).convert("RGB")
        out_p = sheets_dir / f"sheet_{(s_idx // 4) + 1:02d}.jpg"
        merged.save(out_p, format="JPEG", quality=88, optimize=True)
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


def _opt_str(val: Any) -> str | None:
    if isinstance(val, str):
        s = val.strip()
        return s if s else None
    return None


def _norm_str_list(raw: Any) -> list[str] | None:
    if not isinstance(raw, list):
        return None
    out = [s for item in raw if (s := _opt_str(item)) is not None]
    return out


def _norm_hex(raw: Any) -> dict[str, int] | None:
    if not isinstance(raw, dict):
        return None
    row = _opt_int(raw.get("row"))
    col = _opt_int(raw.get("col"))
    if row is None or col is None or not (0 <= row <= 3 and 0 <= col <= 6):
        return None
    return {"row": row, "col": col}


def _norm_bbox_norm(raw: Any) -> list[float] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    vals: list[float] = []
    for v in raw:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            return None
        vals.append(round(float(v), 4))
    x1, y1, x2, y2 = vals
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        return None
    return [x1, y1, x2, y2]


def _norm_board_units(raw: Any) -> list[dict[str, Any]] | None:
    if not isinstance(raw, list):
        return None
    out: list[dict[str, Any]] = []
    for u in raw:
        if not isinstance(u, dict):
            continue
        owner = u.get("owner") if u.get("owner") in VALID_OWNERS else None
        star = _opt_int(u.get("star"))
        if star is not None and not (1 <= star <= 3):
            star = None
        items = _norm_str_list(u.get("items"))
        out.append(
            {
                "owner": owner,
                "champion": _opt_str(u.get("champion")),
                "star": star,
                "hex": _norm_hex(u.get("hex")),
                "items": items if items is not None else [],
                "bbox_norm": _norm_bbox_norm(u.get("bbox_norm")),
            }
        )
    return out


def _norm_bench_units(raw: Any) -> list[dict[str, Any]] | None:
    if not isinstance(raw, list):
        return None
    out: list[dict[str, Any]] = []
    for u in raw:
        if not isinstance(u, dict):
            continue
        slot = _opt_int(u.get("slot"))
        if slot is not None and not (1 <= slot <= 9):
            slot = None
        star = _opt_int(u.get("star"))
        if star is not None and not (1 <= star <= 3):
            star = None
        items = _norm_str_list(u.get("items"))
        out.append(
            {
                "slot": slot,
                "champion": _opt_str(u.get("champion")),
                "star": star,
                "items": items if items is not None else [],
            }
        )
    return out


def _norm_traits(raw: Any) -> list[dict[str, Any]] | None:
    if not isinstance(raw, list):
        return None
    out: list[dict[str, Any]] = []
    for t in raw:
        if not isinstance(t, dict):
            continue
        name = _opt_str(t.get("name"))
        if name is None:
            continue
        out.append({"name": name, "count": _opt_int(t.get("count")), "tier": _opt_str(t.get("tier"))})
    return out


def _norm_augments(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    chosen = _norm_str_list(raw.get("chosen"))
    offered = _norm_str_list(raw.get("offered"))
    if chosen is None and offered is None:
        return None
    return {"chosen": chosen if chosen is not None else [], "offered": offered}


def _norm_lobby_hp(raw: Any) -> list[dict[str, Any]] | None:
    if not isinstance(raw, list):
        return None
    out: list[dict[str, Any]] = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        is_self = row.get("is_self") if isinstance(row.get("is_self"), bool) else None
        out.append({"player": _opt_str(row.get("player")), "hp": _opt_int(row.get("hp")), "is_self": is_self})
    return out


def _norm_events(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for ev in raw:
        if not isinstance(ev, dict):
            continue
        t_raw = ev.get("t_sec")
        t_sec = (
            float(t_raw)
            if isinstance(t_raw, (int, float)) and not isinstance(t_raw, bool) and math.isfinite(t_raw) and t_raw >= 0
            else None
        )
        etype = ev.get("type") if ev.get("type") in VALID_EVENT_TYPES else None
        a_owner = ev.get("actor_owner") if ev.get("actor_owner") in VALID_OWNERS else None
        raw_thex = ev.get("target_hexes")
        t_hexes = [h for item in raw_thex if (h := _norm_hex(item)) is not None] if isinstance(raw_thex, list) else []
        out.append(
            {
                "t_sec": t_sec,
                "type": etype,
                "actor_champion": _opt_str(ev.get("actor_champion")),
                "actor_owner": a_owner,
                "actor_hex": _norm_hex(ev.get("actor_hex")),
                "target_champions": _norm_str_list(ev.get("target_champions")) or [],
                "target_hexes": t_hexes,
                "summary": _opt_str(ev.get("summary")),
            }
        )
    return out


def _normalize_frame(raw: dict[str, Any], expected_t: float | None, global_idx: int) -> dict[str, Any]:
    hud_raw = raw.get("hud_visible")
    hud = hud_raw if isinstance(hud_raw, bool) else None
    view_mode = raw.get("view_mode") if raw.get("view_mode") in VALID_VIEW_MODES else None
    stage = _opt_str(raw.get("stage"))
    gold = _opt_int(raw.get("gold"))
    level = _opt_int(raw.get("level"))
    xp = _opt_str(raw.get("xp"))
    hp = _opt_int(raw.get("hp"))
    board_cnt = _opt_int(raw.get("board_unit_count"))
    phase = raw.get("combat_phase") if raw.get("combat_phase") in VALID_PHASES else None

    if hud is not True:
        return {
            "global_idx": global_idx,
            "t_sec": expected_t,
            "hud_visible": hud,
            "view_mode": view_mode if view_mode == "loading" else None,
            "stage": None,
            "gold": None,
            "level": None,
            "xp": None,
            "hp": None,
            "combat_phase": None,
            "board_unit_count": None,
            "shop_slots": None,
            "board_units": None,
            "bench_units": None,
            "item_bench": None,
            "traits": None,
            "augments": None,
            "lobby_hp": None,
        }

    raw_slots = raw.get("shop_slots")
    slots = None
    if isinstance(raw_slots, list) and len(raw_slots) == 5:
        norm_slots = []
        for si, s in enumerate(raw_slots, start=1):
            if not isinstance(s, dict):
                norm_slots.append({"slot": si, "champion": None, "price": None, "purchased": None})
            else:
                pur = s.get("purchased") if isinstance(s.get("purchased"), bool) else None
                norm_slots.append(
                    {"slot": si, "champion": _opt_str(s.get("champion")), "price": _opt_int(s.get("price")), "purchased": pur}
                )
        slots = norm_slots

    return {
        "global_idx": global_idx,
        "t_sec": expected_t,
        "hud_visible": hud,
        "view_mode": view_mode,
        "stage": stage,
        "gold": gold,
        "level": level,
        "xp": xp,
        "hp": hp,
        "combat_phase": phase,
        "board_unit_count": board_cnt,
        "shop_slots": slots,
        "board_units": _norm_board_units(raw.get("board_units")),
        "bench_units": _norm_bench_units(raw.get("bench_units")),
        "item_bench": _norm_str_list(raw.get("item_bench")),
        "traits": _norm_traits(raw.get("traits")),
        "augments": _norm_augments(raw.get("augments")),
        "lobby_hp": _norm_lobby_hp(raw.get("lobby_hp")),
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
            for field in (
                "view_mode",
                "stage",
                "gold",
                "level",
                "xp",
                "hp",
                "combat_phase",
                "board_unit_count",
                "shop_slots",
                "board_units",
                "bench_units",
                "item_bench",
                "traits",
                "augments",
                "lobby_hp",
            ):
                row[field] = None
            merged.append(row)
            continue

        visible_runs = [r for r in valid_runs if r[fi]["hud_visible"] is True]
        for field in ("view_mode", "stage", "gold", "level", "xp", "hp", "combat_phase", "board_unit_count"):
            val, _ = Counter(r[fi][field] for r in visible_runs).most_common(1)[0]
            row[field] = val

        if any(r[fi]["shop_slots"] is not None for r in visible_runs):
            slots = []
            for si in range(5):
                slot_vals = [
                    (
                        r[fi]["shop_slots"][si]["champion"],
                        r[fi]["shop_slots"][si]["price"],
                        r[fi]["shop_slots"][si].get("purchased"),
                    )
                    if r[fi]["shop_slots"]
                    else (None, None, None)
                    for r in visible_runs
                ]
                (ch, pr, pur), cnt = Counter(slot_vals).most_common(1)[0]
                slots.append({"slot": si + 1, "champion": ch, "price": pr, "purchased": pur, "agree": f"{cnt}/{n_runs}"})
            row["shop_slots"] = slots
        else:
            row["shop_slots"] = None

        # Canonical-JSON consensus for structured nested arrays/objects (board, bench, item_bench, traits, augments, lobby_hp)
        for rich_key in ("board_units", "bench_units", "item_bench", "traits", "augments", "lobby_hp"):
            candidates = [r[fi][rich_key] for r in visible_runs if r[fi][rich_key] is not None]
            if not candidates:
                row[rich_key] = None
            else:
                encoded = [json.dumps(c, sort_keys=True, ensure_ascii=False) for c in candidates]
                top_enc, _ = Counter(encoded).most_common(1)[0]
                row[rich_key] = json.loads(top_enc)
        merged.append(row)
    return merged


def _build_full_extract_prompt(sheet_count: int, t_secs: list[float | None]) -> str:
    n_frames = len(t_secs)
    return (
        f"TFT Set 19 Vision Full-Extract labeler for {sheet_count} attached 2x2 sheets (F01..F{n_frames:02d} at t={t_secs}; panels have faint R0C0..R3C6 board hex & B1..B9 bench overlay). "
        f"For each F01..F{n_frames:02d} extract ALL domains using null if unseen (never coerce unknown to 0): "
        f"hud_visible(bool), view_mode(self|scout|combat|carousel|augment|loading|other|null), stage(str|null), gold(int|null), level(int|null), xp(str|null), hp(int|null), combat_phase(planning|combat|carousel|other|null), board_unit_count(int|null), "
        f"shop_slots(5x {{slot,champion,price,purchased}}|null), "
        f"board_units([{{owner:self|opponent|null,champion,star:1..3|null,hex:{{row:0..3,col:0..6}}|null,items:[str],bbox_norm:[x1,y1,x2,y2]|null}}]|null), "
        f"bench_units([{{slot:1..9,champion,star:1..3|null,items:[str]}}]|null), item_bench([str]|null), traits([{{name,count,tier}}]|null), augments({{chosen:[str],offered:[str]|null}}|null), lobby_hp([{{player,hp,is_self}}]|null). "
        f"Also extract chronological combat/econ events: [{{t_sec,type:combat_start|attack|cast|impact|kill|buy|sell|reroll|level_up|equip|augment_pick|phase_change,actor_champion,actor_owner,actor_hex:{{row,col}}|null,target_champions:[str],target_hexes:[{{row,col}}],summary}}]. "
        f"Return ONLY JSON {{frames:[...],events:[...]}}."
    )


def label_segment_active(
    manifest_path: Path,
    *,
    endpoint: str,
    api_key: str,
    thinking_mode: str = "extra_high",
    timeout_s: int = 540,
    overlay_hex_grid: bool = True,
    local_reader: Any | None = None,
    gateway_fn: Callable[..., dict[str, Any]] = _default_gateway_call,
) -> dict[str, Any]:
    """Label one 60s chunks_manifest.json using Tier0 LocalVision + 1x full-extract VLM + auto 3x tie-break."""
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
    sheets = _build_contact_sheets(all_frames, sheets_dir, overlay_hex_grid=overlay_hex_grid)
    t_secs: list[float | None] = []
    for f in all_frames:
        tv = f.get("t_sec")
        t_secs.append(float(tv) if isinstance(tv, (int, float)) and not isinstance(tv, bool) and math.isfinite(tv) else None)
    prompt = _build_full_extract_prompt(len(sheets), t_secs)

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
        evs = _norm_events(parsed.get("events"))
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
    overlay_hex_grid: bool = True,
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
                overlay_hex_grid=overlay_hex_grid,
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
    p.add_argument("--no-hex-grid", action="store_true", help="Disable faint R0C0..R3C6 / B1..B9 board grid overlay.")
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
        overlay_hex_grid=not args.no_hex_grid,
        local_reader=reader,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "schema": report["schema"],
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
