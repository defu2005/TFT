#!/usr/bin/env python3
"""Validate swarm receipts and produce accepted and blind-pass consensus outputs."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

SCHEMA = "tft.swarm.batch.v1"
RECEIPT_SCHEMA = "tft.swarm.receipt.v1"
VALID_EVIDENCE_KINDS = ("real", "synthetic")
SAFE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
SEALED_RE = re.compile(r"holdout[\W_]*sealed|sealed[\W_]*holdout", re.I)


def reject_sealed(value: Any, label: str = "input") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            reject_sealed(key, label)
            reject_sealed(item, label)
    elif isinstance(value, (list, tuple)):
        for item in value:
            reject_sealed(item, label)
    elif value is not None and SEALED_RE.search(str(value)):
        raise ValueError(f"{label} contains forbidden holdout-sealed reference")


def reject_sealed_path(path: Path | None, label: str = "path") -> None:
    if path is None:
        return
    reject_sealed(str(path), label)
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    reject_sealed(str(resolved), label)


def _reject_nonfinite_json(const: str) -> Any:
    raise ValueError(f"non-finite JSON constant not allowed: {const}")


def _check_finite(value: Any, path: str = "root") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"non-finite float overflow at {path}")
    if isinstance(value, dict):
        for k, v in value.items():
            _check_finite(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _check_finite(v, f"{path}[{i}]")


def _loads_strict(text: str) -> Any:
    data = json.loads(text, parse_constant=_reject_nonfinite_json)
    _check_finite(data)
    return data


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _resolve_hud(value: dict[str, Any]) -> tuple[bool | None, str | None]:
    has_det = "hudDetected" in value and value["hudDetected"] is not None
    has_vis = "hud_visible" in value and value["hud_visible"] is not None
    det = value.get("hudDetected") if has_det else None
    vis = value.get("hud_visible") if has_vis else None
    if has_det and not isinstance(det, bool):
        return None, "hudDetected must be boolean"
    if has_vis and not isinstance(vis, bool):
        return None, "hud_visible must be boolean"
    if has_det and has_vis and det != vis:
        return None, "conflicting hudDetected and hud_visible values"
    if has_det:
        return det, None
    if has_vis:
        return vis, None
    return None, None


def _record_errors(value: Any, expected_kind: str, path: str = "payload") -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        if "unknown_coercion" in value and value["unknown_coercion"] is not None:
            uc = value["unknown_coercion"]
            if isinstance(uc, bool):
                if uc:
                    errors.append(f"{path}.unknown_coercion must not be true")
            elif isinstance(uc, (int, float)):
                if uc != 0:
                    errors.append(f"{path}.unknown_coercion must be 0")
            else:
                errors.append(f"{path}.unknown_coercion has invalid type")

        if "evidence_kind" in value and value["evidence_kind"] not in (None, expected_kind):
            errors.append(f"{path}.evidence_kind mismatch ({value['evidence_kind']!r} != {expected_kind!r})")
        if "synthetic" in value and value["synthetic"] is not None:
            syn = value["synthetic"]
            if not isinstance(syn, bool):
                errors.append(f"{path}.synthetic must be boolean")
            elif (expected_kind == "real" and syn) or (expected_kind == "synthetic" and not syn):
                errors.append(f"{path}.synthetic={syn} contradicts evidence_kind={expected_kind}")

        hud, hud_err = _resolve_hud(value)
        if hud_err:
            errors.append(f"{path}: {hud_err}")

        if hud is False:
            for key in ("gold", "level"):
                if key in value and value[key] is not None:
                    errors.append(f"{path}.{key} non-null while HUD is not detected")
        elif hud is None:
            for key in ("gold", "level"):
                if key in value and value[key] is not None:
                    errors.append(f"{path}.{key} non-null while HUD visibility is unknown")

        for key in ("gold", "level"):
            if key not in value or value[key] is None:
                continue
            val = value[key]
            if not _is_int(val):
                errors.append(f"{path}.{key} must be int or null")
                continue
            lo, hi = (0, 999) if key == "gold" else (1, 11)
            if val < lo or val > hi:
                errors.append(f"{path}.{key} outside [{lo},{hi}]")

        for k, item in value.items():
            errors.extend(_record_errors(item, expected_kind, f"{path}.{k}"))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            errors.extend(_record_errors(item, expected_kind, f"{path}[{i}]"))
    return errors


def _explicit_frame_key(frame: dict[str, Any]) -> str | None:
    for key in ("frame_id", "id", "timestamp"):
        val = frame.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def _consensus_signature(frame: dict[str, Any]) -> tuple[Any, Any, Any]:
    hud, _ = _resolve_hud(frame)
    g = frame.get("gold")
    l = frame.get("level")
    return ((type(hud).__name__, hud), (type(g).__name__, g), (type(l).__name__, l))


def _atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb", closefd=True) as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temp).replace(path)
    finally:
        Path(temp).unlink(missing_ok=True)


def _atomic_gzip_jsonl(path: Path, rows: list[Any]) -> bytes:
    raw = b"".join((json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8") for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb", closefd=True) as stream:
            with gzip.GzipFile(fileobj=stream, mode="wb", mtime=0) as zipped:
                zipped.write(raw)
        Path(temp).replace(path)
    finally:
        Path(temp).unlink(missing_ok=True)
    return raw


def gate(manifest_path: Path, inbox_dir: Path, out_dir: Path) -> dict[str, Any]:
    reject_sealed_path(manifest_path, "manifest path")
    reject_sealed_path(inbox_dir, "inbox path")
    reject_sealed_path(out_dir, "output path")
    manifest = _loads_strict(manifest_path.read_text(encoding="utf-8"))
    reject_sealed(manifest, "manifest")
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise ValueError("manifest schema must be tft.swarm.batch.v1")
    batch_id = manifest.get("batch_id")
    if not isinstance(batch_id, str) or not SAFE_NAME_RE.fullmatch(batch_id):
        raise ValueError("batch_id must be a safe path component")
    mode = manifest.get("mode")
    expected_kind = manifest.get("evidence_kind")
    if expected_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"evidence_kind must be one of {VALID_EVIDENCE_KINDS}")
    if mode in ("sim-economy", "vision-augment") and expected_kind != "synthetic":
        raise ValueError(f"mode {mode!r} requires evidence_kind='synthetic', got {expected_kind!r}")
    raw_jobs = manifest.get("jobs", [])
    if not isinstance(raw_jobs, list):
        raise ValueError("manifest jobs must be a list")
    expected_jobs: dict[str, dict[str, Any]] = {}
    for job in raw_jobs:
        if not isinstance(job, dict) or not isinstance(job.get("job_id"), str) or not job["job_id"]:
            raise ValueError("every manifest job must have a string job_id")
        if job["job_id"] in expected_jobs:
            raise ValueError(f"duplicate manifest job_id: {job['job_id']}")
        expected_jobs[job["job_id"]] = job

    if not inbox_dir.exists():
        raise ValueError("inbox directory does not exist")
    batch_inbox = inbox_dir / batch_id if (inbox_dir / batch_id).is_dir() else inbox_dir
    reject_sealed_path(batch_inbox, "batch inbox path")
    files = sorted(batch_inbox.glob("*.json"))

    receipts: dict[str, dict[str, Any]] = {}
    duplicate_or_invalid: set[str] = set()
    rejected_reasons: list[dict[str, str]] = []
    requeue: list[str] = []

    for path in files:
        reject_sealed_path(path, "receipt path")
        job_id_hint = path.stem
        try:
            receipt = _loads_strict(path.read_text(encoding="utf-8"))
            reject_sealed(receipt, "receipt")
            if not isinstance(receipt, dict):
                raise ValueError("receipt must be an object")
            job_id = receipt.get("job_id")
            if isinstance(job_id, str) and job_id:
                job_id_hint = job_id
            errors: list[str] = []
            for key in ("schema", "batch_id", "job_id", "evidence_kind", "payload"):
                if key not in receipt:
                    errors.append(f"missing {key}")
            if receipt.get("schema") != RECEIPT_SCHEMA:
                errors.append("wrong receipt schema")
            if receipt.get("batch_id") != batch_id:
                errors.append("batch_id mismatch")
            if not isinstance(job_id, str) or not job_id:
                errors.append("job_id must be a non-empty string")
            elif job_id not in expected_jobs:
                errors.append("job_id not in manifest")
            if receipt.get("evidence_kind") != expected_kind:
                errors.append("evidence_kind mismatch")
            if "unknown_coercion" in receipt and receipt["unknown_coercion"] is not None:
                uc_top = receipt["unknown_coercion"]
                if isinstance(uc_top, bool):
                    if uc_top:
                        errors.append("top-level unknown_coercion must not be true")
                elif isinstance(uc_top, (int, float)):
                    if uc_top != 0:
                        errors.append("top-level unknown_coercion must be 0")
                else:
                    errors.append("top-level unknown_coercion has invalid type")
            if "synthetic" in receipt and receipt["synthetic"] is not None:
                syn_top = receipt["synthetic"]
                if not isinstance(syn_top, bool):
                    errors.append("top-level synthetic must be boolean")
                elif (expected_kind == "real" and syn_top) or (expected_kind == "synthetic" and not syn_top):
                    errors.append(f"top-level synthetic={syn_top} contradicts evidence_kind={expected_kind}")
            errors.extend(_record_errors(receipt.get("payload"), expected_kind))
            if mode == "vod-label-pack" and not errors:
                payload = receipt.get("payload")
                frames = payload.get("frames") if isinstance(payload, dict) else None
                if not isinstance(frames, list) or not frames:
                    errors.append("vod-label-pack payload.frames must be a non-empty list")
                else:
                    seen_keys: set[str] = set()
                    for idx, frame in enumerate(frames):
                        if not isinstance(frame, dict):
                            errors.append(f"frame[{idx}] must be an object")
                            continue
                        fkey = _explicit_frame_key(frame)
                        if not fkey:
                            errors.append(f"frame[{idx}] missing explicit frame_id/id/timestamp")
                        elif fkey in seen_keys:
                            errors.append(f"duplicate frame key {fkey!r} within pass")
                        else:
                            seen_keys.add(fkey)
                        hud, _ = _resolve_hud(frame)
                        if not isinstance(hud, bool):
                            errors.append(f"frame[{idx}] missing explicit boolean hud_visible/hudDetected")
            if errors:
                rejected_reasons.append({"job_id": str(job_id_hint), "reason": "; ".join(errors)[:500]})
                if job_id_hint in expected_jobs:
                    requeue.append(job_id_hint)
                    duplicate_or_invalid.add(job_id_hint)
                receipts.pop(str(job_id_hint), None)
                continue
            if job_id in receipts or job_id in duplicate_or_invalid:
                receipts.pop(str(job_id), None)
                duplicate_or_invalid.add(str(job_id))
                rejected_reasons.append({"job_id": str(job_id), "reason": "duplicate job receipt"})
                requeue.append(str(job_id))
                continue
            receipts[str(job_id)] = receipt
        except (ValueError, json.JSONDecodeError, OSError) as exc:
            if isinstance(exc, ValueError) and SEALED_RE.search(str(exc)):
                raise
            rejected_reasons.append({"job_id": str(job_id_hint), "reason": str(exc)[:500]})
            if job_id_hint in expected_jobs:
                requeue.append(str(job_id_hint))
                duplicate_or_invalid.add(str(job_id_hint))
            receipts.pop(str(job_id_hint), None)

    missing = sorted(set(expected_jobs) - set(receipts) - set(requeue))
    requeue.extend(missing)

    accepted: list[dict[str, Any]] = []
    tiebreak: list[dict[str, Any]] = []
    disagreed = 0

    if mode == "vod-label-pack":
        manifest_packs: dict[str, dict[int, list[str]]] = {}
        for jid, job in expected_jobs.items():
            pidx = job.get("pass_index")
            praw = job.get("pack_id") if job.get("pack_id") is not None else job.get("shard_index")
            if jid.endswith(("_p1", "_p2")):
                pid = jid[:-3]
            elif praw is not None:
                pid = str(praw)
            else:
                continue
            if _is_int(pidx) and pidx in (1, 2):
                manifest_packs.setdefault(pid, {}).setdefault(pidx, []).append(jid)
        conflicted_packs = {
            pid for pid, pass_map in manifest_packs.items() if any(len(jids) > 1 for jids in pass_map.values())
        }

        grouped: dict[str, dict[int, tuple[str, dict[str, Any]]]] = {}
        for job_id, receipt in receipts.items():
            job = expected_jobs[job_id]
            pass_index = job.get("pass_index")
            if not _is_int(pass_index) or pass_index not in (1, 2):
                rejected_reasons.append({"job_id": job_id, "reason": "invalid pass_index"})
                requeue.append(job_id)
                continue
            pack_raw = job.get("pack_id")
            if pack_raw is None:
                pack_raw = job.get("shard_index")
            if job_id.endswith(("_p1", "_p2")):
                pack_id = job_id[:-3]
            elif pack_raw is not None:
                pack_id = str(pack_raw)
            else:
                rejected_reasons.append({"job_id": job_id, "reason": "missing pack_id and shard_index"})
                requeue.append(job_id)
                continue
            if pack_id in conflicted_packs:
                rejected_reasons.append({"job_id": job_id, "reason": f"duplicate pass assignment in manifest for {pack_id}"})
                requeue.append(job_id)
                continue
            slot = grouped.setdefault(pack_id, {})
            if pass_index in slot:
                rejected_reasons.append({"job_id": job_id, "reason": f"duplicate pass {pass_index} for {pack_id}"})
                requeue.append(job_id)
                continue
            slot[pass_index] = (job_id, receipt)

        for pack_id, passes in sorted(grouped.items()):
            if 1 not in passes or 2 not in passes:
                tiebreak.append({"pack_id": pack_id, "reason": "missing blind pass", "present_passes": sorted(passes)})
                continue
            jid1, r1 = passes[1]
            jid2, r2 = passes[2]
            f1 = {_explicit_frame_key(f): f for f in r1["payload"]["frames"]}
            f2 = {_explicit_frame_key(f): f for f in r2["payload"]["frames"]}
            frame_ids = sorted(k for k in (set(f1) | set(f2)) if k is not None)
            for frame_id in frame_ids:
                a, b = f1.get(frame_id), f2.get(frame_id)
                if a is not None and b is not None and _consensus_signature(a) == _consensus_signature(b):
                    hud_val, _ = _resolve_hud(a)
                    accepted.append(
                        {
                            "batch_id": batch_id,
                            "pack_id": pack_id,
                            "frame_id": frame_id,
                            "evidence_kind": expected_kind,
                            "label": {
                                "hud_visible": hud_val,
                                "gold": a.get("gold"),
                                "level": a.get("level"),
                            },
                        }
                    )
                else:
                    disagreed += 1
                    tiebreak.append(
                        {"pack_id": pack_id, "frame_id": frame_id, "pass1": a, "pass2": b, "job_ids": [jid1, jid2]}
                    )
    else:
        for job_id, receipt in sorted(receipts.items()):
            accepted.append(
                {
                    "batch_id": batch_id,
                    "job_id": job_id,
                    "evidence_kind": expected_kind,
                    "payload": receipt.get("payload"),
                }
            )

    out_dir.mkdir(parents=True, exist_ok=True)
    bundle = out_dir / "accepted_bundle.jsonl.gz"
    _atomic_gzip_jsonl(bundle, accepted)
    summary = {
        "batch_id": batch_id,
        "mode": mode,
        "evidence_kind": expected_kind,
        "accepted_count": len(accepted),
        "rejected_count": len(rejected_reasons),
        "requeue_job_ids": sorted(set(requeue)),
        "disagreed_frame_count": disagreed,
        "bundle_sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
        "rejected_reasons": rejected_reasons[:100],
    }
    receipt_path = out_dir / "summary_receipt.json"
    encoded = json.dumps(summary, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(encoded) > 32 * 1024:
        summary["rejected_reasons"] = summary["rejected_reasons"][:10]
        encoded = json.dumps(summary, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(encoded) > 32 * 1024:
        summary["requeue_truncated"] = True
        summary["requeue_job_ids"] = summary["requeue_job_ids"][:100]
        encoded = json.dumps(summary, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    _atomic_write_bytes(receipt_path, encoded + b"\n")
    if tiebreak:
        _atomic_write_bytes(
            out_dir / "tiebreak_queue.json",
            (json.dumps(tiebreak, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        )
    else:
        (out_dir / "tiebreak_queue.json").unlink(missing_ok=True)
    return summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--inbox-dir", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        print(json.dumps(gate(a.manifest, a.inbox_dir, a.out_dir), indent=2))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
