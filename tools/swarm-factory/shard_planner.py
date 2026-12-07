#!/usr/bin/env python3
"""Create deterministic, lock-free job manifests for the TFT swarm factory."""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "tft.swarm.batch.v1"
MODES = ("sim-economy", "vision-augment", "vod-label-pack")


SEALED_RE = re.compile(r"holdout[\W_]*sealed|sealed[\W_]*holdout", re.I)


def _reject_nonfinite_json(const: str) -> Any:
    raise ValueError(f"non-finite JSON constant not allowed: {const}")


def _check_finite(value: Any, path: str = "pack") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"non-finite float overflow at {path}")
    if isinstance(value, dict):
        for k, v in value.items():
            _check_finite(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _check_finite(v, f"{path}[{i}]")


def _loads_strict_finite(text: str) -> Any:
    data = json.loads(text, parse_constant=_reject_nonfinite_json)
    _check_finite(data)
    return data


def reject_sealed(value: Any, label: str = "input") -> None:
    """Reject sealed references anywhere in user supplied paths or metadata."""
    if isinstance(value, dict):
        for key, item in value.items():
            reject_sealed(key, label)
            reject_sealed(item, label)
    elif isinstance(value, (list, tuple)):
        for item in value:
            reject_sealed(item, label)
    elif value is not None and SEALED_RE.search(str(value)):
        raise ValueError(f"{label} contains forbidden holdout-sealed reference")


def _read_packs(source: Path | None, shards: int) -> list[dict[str, Any]]:
    if source is None:
        return [{"pack_id": f"pack_{i + 1:04d}", "placeholder": True,
                 "description": "Synthetic placeholder; replace with a supplied Drive pack."}
                for i in range(shards)]
    reject_sealed(str(source), "source manifest path")
    try:
        reject_sealed(str(source.resolve()), "source manifest path")
    except OSError:
        pass
    if not source.exists():
        raise ValueError(f"source manifest does not exist: {source}")
    files = sorted(p for p in source.rglob("*.json") if p.is_file()) if source.is_dir() else [source]
    packs: list[dict[str, Any]] = []
    for path in files:
        reject_sealed(str(path), "source manifest path")
        try:
            reject_sealed(str(path.resolve()), "source manifest path")
        except OSError:
            pass
        data = _loads_strict_finite(path.read_text(encoding="utf-8"))
        reject_sealed(data, "source manifest")
        candidates = data.get("packs", data) if isinstance(data, dict) else data
        if isinstance(candidates, dict):
            candidates = [candidates]
        if not isinstance(candidates, list):
            raise ValueError(f"manifest must contain a pack list: {path}")
        for pack in candidates:
            if not isinstance(pack, dict):
                raise ValueError("each pack must be a JSON object")
            reject_sealed(pack, "pack metadata")
            packs.append(pack)
    if not packs:
        raise ValueError("source manifest contains no packs")
    if len(packs) < shards:
        raise ValueError(f"source has {len(packs)} packs, fewer than requested {shards} shards")
    return packs[:shards]


def plan(mode: str, batch_id: str, shards: int | None = None,
         source_manifest: Path | None = None, emit_web_prompts: bool = False) -> dict[str, Any]:
    reject_sealed({"batch_id": batch_id, "source_manifest": str(source_manifest) if source_manifest else None}, "planner arguments")
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", batch_id):
        raise ValueError("batch-id must be a safe path component")
    count = shards if shards is not None else {"sim-economy": 1000, "vision-augment": 500, "vod-label-pack": 100}[mode]
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError("shards must be a positive integer")
    evidence = "real" if (mode == "vod-label-pack" and source_manifest is not None) else "synthetic"
    jobs: list[dict[str, Any]] = []
    prompts: list[dict[str, Any]] = []
    web_prompts: list[dict[str, Any]] = []
    packs = _read_packs(source_manifest, count) if mode == "vod-label-pack" else []
    for i in range(count):
        common: dict[str, Any] = {"shard_index": i, "evidence_kind": evidence}
        if mode == "sim-economy":
            base_seed = random.Random(f"{batch_id}:sim").randrange(1, 100_000)
            seed_start = base_seed + i * 1000
            common.update(seed_start=seed_start, seed_end=seed_start + 999,
                          scenarios_per_shard=1000)
            variants = [(f"shard_{i:05d}", common)]
        elif mode == "vision-augment":
            recipes = ["blur", "noise", "contrast", "crop-jitter"]
            rng = random.Random(f"{batch_id}:vision:{i}")
            common.update(scenarios_per_shard=100,
                          recipes=[recipes[(i + j) % len(recipes)] for j in range(4)],
                          rng_seed=rng.randrange(1, 2**31 - 1))
            variants = [(f"shard_{i:05d}", common)]
        else:
            pack = packs[i]
            raw_pid = pack.get("pack_id")
            if raw_pid is None:
                raw_pid = pack.get("id")
            pack_id = str(raw_pid) if raw_pid is not None else f"pack_{i + 1:04d}"
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", pack_id):
                raise ValueError("pack_id must be a safe path component")
            variants = []
            for pass_index in (1, 2):
                metadata = {**common, "pack_id": pack_id, "pass_index": pass_index, "pack": pack,
                            "unknown_policy": "unknown is null; never coerce missing values to zero"}
                variants.append((f"{pack_id}_p{pass_index}", metadata))
        for job_id, details in variants:
            shard_id = job_id
            relpath = f"swarm-inbox/{batch_id}/{shard_id}.json"
            job = {"job_id": job_id, "shard_id": shard_id, "shard_index": i,
                   "output_relpath": relpath, **details}
            jobs.append(job)
            if mode == "sim-economy":
                shard_spec = (f"Shard inputs: shard_index={i}, seed_start={details['seed_start']}, "
                              f"seed_end={details['seed_end']}, scenarios_per_shard={details['scenarios_per_shard']}.")
            elif mode == "vision-augment":
                shard_spec = (f"Shard inputs: shard_index={i}, recipes={details['recipes']}, "
                              f"rng_seed={details['rng_seed']}, scenarios_per_shard={details['scenarios_per_shard']}.")
            else:
                pack_ref = details.get("pack_id") or f"pack_{i + 1:04d}"
                shard_spec = f"Shard inputs: shard_index={i}, pack_id={pack_ref!r}, pass_index={details.get('pass_index')}."
            base_prompt = (f"Work only in this isolated sandbox. Write ONLY {relpath}. Do not read or write "
                           "any other path. Produce one JSON receipt with schema=tft.swarm.receipt.v1, "
                           f"batch_id={batch_id!r}, job_id={job_id!r}, evidence_kind={evidence!r}, "
                           f"and payload containing your result. {shard_spec} Preserve unknown values as null; never "
                           "convert missing data to zero. Do not reference sealed evaluation data.")
            prompts.append({"job_id": job_id, "output_relpath": relpath, "prompt": base_prompt + " Use only model gpt-6-luna."})
            if mode == "vod-label-pack" or emit_web_prompts:
                web_prompts.append({"job_id": job_id, "output_relpath": relpath,
                                    "pack": details.get("pack"), "pass_index": details.get("pass_index"),
                                    "prompt": base_prompt + " This is a blind independent labeling pass in ChatGPT Web GPT-6.2 Sol or a Drive/GitHub connector; do not inspect the other pass."})
    ids = [j["job_id"].lower() for j in jobs]
    paths = [j["output_relpath"].lower() for j in jobs]
    if len(ids) != len(set(ids)) or len(paths) != len(set(paths)):
        raise ValueError("job identity collision")
    return {"manifest": {"schema": SCHEMA, "batch_id": batch_id, "mode": mode,
                         "evidence_kind": evidence,
                         "created_at": datetime.now(timezone.utc).isoformat(),
                         "total_jobs": len(jobs), "jobs": jobs},
            "prompts": prompts, "web_prompts": web_prompts}


def write_plan(result: dict[str, Any], out_dir: Path, emit_web_prompts: bool = False) -> None:
    reject_sealed(str(out_dir), "output path")
    try:
        reject_sealed(str(out_dir.resolve()), "output path")
    except OSError:
        pass
    out_dir.mkdir(parents=True, exist_ok=True)
    root = out_dir.resolve()
    targets = [
        (out_dir / "manifest.json", json.dumps(result["manifest"], indent=2, allow_nan=False) + "\n"),
        (out_dir / "prompts.jsonl", "".join(json.dumps(x, separators=(",", ":"), allow_nan=False) + "\n" for x in result["prompts"])),
    ]
    if result["manifest"]["mode"] == "vod-label-pack" or emit_web_prompts:
        targets.append(
            (out_dir / "chatgpt_web_prompts.jsonl", "".join(json.dumps(x, separators=(",", ":"), allow_nan=False) + "\n" for x in result["web_prompts"]))
        )
    for target, _text in targets:
        if not target.resolve().is_relative_to(root):
            raise ValueError(f"target escapes output directory: {target}")
    for target, text in targets:
        target.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=MODES)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--shards", type=int)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path)
    parser.add_argument("--emit-web-prompts", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = plan(args.mode, args.batch_id, args.shards, args.source_manifest, args.emit_web_prompts)
        write_plan(result, args.out_dir, args.emit_web_prompts)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"batch_id": args.batch_id, "total_jobs": result["manifest"]["total_jobs"], "out_dir": str(args.out_dir)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
