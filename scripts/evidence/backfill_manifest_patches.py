"""Idempotently enrich an evidence manifest with patch registry metadata."""
from __future__ import annotations
import argparse, json, math, os, pathlib, tempfile
from datetime import datetime, timezone
from typing import Any
from patch_registry import DEFAULT_REGISTRY, REPO_ROOT, _time_window, load_patch_registry, normalize_manifest_v1_compat, resolve_patch_metadata
from vod_intake_collector import file_lock


def _cache_rows(cache_doc):
    rows=[]
    if isinstance(cache_doc, list): rows.extend(row for row in cache_doc if isinstance(row,dict))
    elif isinstance(cache_doc,dict):
        videos=cache_doc.get("videos")
        if isinstance(videos,dict):
            return videos
        if isinstance(videos,list): rows.extend(row for row in videos if isinstance(row,dict))
        else: return cache_doc
    cache={}
    for row in rows:
        for key in (row.get("video_id"),row.get("canonical_url"),row.get("source")):
            if key: cache[str(key)]=row
    return cache


def _atomic_write(path, payload):
    path=pathlib.Path(path)
    fd = None
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w",encoding="utf-8",newline="\n",dir=path.parent,prefix=f".{path.name}.",suffix=".tmp",delete=False) as handle:
            temp_path=pathlib.Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path,path)
        temp_path=None
    finally:
        if temp_path is not None:
            try: temp_path.unlink()
            except FileNotFoundError: pass

def _backfill_manifest(manifest_path, registry_path=DEFAULT_REGISTRY, *, metadata_cache=None, dry_run=False):
    path = pathlib.Path(manifest_path)
    registry = load_patch_registry(registry_path)
    original = json.loads(path.read_text(encoding="utf-8"))
    cache = {}
    if metadata_cache:
        cache_doc=json.loads(pathlib.Path(metadata_cache).read_text(encoding="utf-8"))
        cache=_cache_rows(cache_doc)
    doc=normalize_manifest_v1_compat(original,registry)
    if not isinstance(doc.get("entries"),list): doc["entries"]=[]
    counts={"resolved":0,"ambiguous":0,"unresolved":0,"conflict":0,"rejected_mode":0}
    for entry in doc.get("entries",[]):
        if not isinstance(entry,dict): continue
        legacy_hint=entry.get("legacy_patch_hint")
        if entry.get("patch_status") in ("resolved","pinned") and entry.get("patch_id") and entry.get("ruleset_id"):
            counts[entry.get("patch_status")]=counts.get(entry.get("patch_status"),0)+1
            continue
        metadata={}
        for key in (entry.get("video_id"),entry.get("canonical_url"),entry.get("source")):
            candidate=cache.get(str(key)) if key else None
            if isinstance(candidate,dict) and candidate:
                metadata=candidate
                break
        raw={**entry,**{k:v for k,v in metadata.items() if v is not None and k != "environment"}}
        if entry.get("environment") in (None, "") and metadata.get("environment") is not None:
            raw["environment"] = metadata["environment"]
        if entry.get("legacy_patch_hint") and not str(entry["legacy_patch_hint"]).lower().endswith((".x",".*")) and not raw.get("patch"):
            raw["patch"]=entry["legacy_patch_hint"]
        if _time_window(raw)[0] is None:
            # yt-dlp cache fields are accepted, but Drive recorded_at is never used.
            stamp=raw.get("timestamp")
            try:
                numeric=float(stamp)
                if math.isfinite(numeric): raw["published_at_utc"]=datetime.fromtimestamp(numeric,timezone.utc).isoformat().replace("+00:00","Z")
            except (TypeError,ValueError,OverflowError,OSError): pass
        result=resolve_patch_metadata(raw,registry,allow_pbe=True)
        if legacy_hint and result.patch_status=="unresolved":
            result_status="ambiguous"
        else:
            result_status=result.patch_status
        counts[result_status]=counts.get(result_status,0)+1
        status=result_status
        candidates=list(result.candidate_patch_ids)
        if legacy_hint and result.patch_status=="unresolved":
            sid=result.set_id or entry.get("set_id")
            candidates=[p["patch_id"] for p in registry.get("patches",[]) if p.get("set_id")==sid and p.get("environment")=="live"]
        preserved_set_id=result.set_id if result.patch_status=="resolved" else (result.set_id if result.set_id is not None else entry.get("set_id"))
        entry.update(set_id=preserved_set_id,patch_id=result.patch_id,patch_status=status,candidate_patch_ids=candidates or (entry.get("candidate_patch_ids",[]) if status=="ambiguous" else []),resolution_source=result.resolution_source)
        if result.patch_status=="resolved":
            entry.update(major_patch=result.major_patch,micro_patch=result.micro_patch,hotfix_id=result.hotfix_id,environment=result.environment,ruleset_id=result.ruleset_id,ruleset_ref=result.ruleset_ref,lexicon_path=result.lexicon_path,patch=result.patch_id)
            if result.published_at_utc is not None: entry["published_at_utc"]=result.published_at_utc
            else: entry.pop("published_at_utc",None)
        else:
            entry.update(patch=None,ruleset_id=None)
            if raw.get("environment") is not None:
                entry["environment"] = raw["environment"]
            for field in ("major_patch", "micro_patch", "hotfix_id", "ruleset_ref", "lexicon_path"):
                entry.pop(field, None)
            if result.published_at_utc: entry["published_at_utc"]=result.published_at_utc
            # Preserve valid evidence dates when resolution cannot improve them.
    doc["schema"]="tft.evidence.manifest.v2"
    summary={"counts":counts,"entries":len(doc.get("entries",[])),"dry_run":bool(dry_run)}
    if not dry_run:
        payload=json.dumps(doc,indent=2,ensure_ascii=False)+"\n"
        _atomic_write(path,payload)
    return summary

def backfill_manifest(manifest_path, registry_path=DEFAULT_REGISTRY, *, metadata_cache=None, dry_run=False):
    path = pathlib.Path(manifest_path)
    if dry_run:
        return _backfill_manifest(path, registry_path, metadata_cache=metadata_cache, dry_run=True)
    with file_lock(path.parent / ".vod-evidence.lock"):
        return _backfill_manifest(path, registry_path, metadata_cache=metadata_cache, dry_run=False)

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",default=str(REPO_ROOT/"manifests/evidence/calibration.manifest.json"))
    parser.add_argument("--patch-registry",default=str(DEFAULT_REGISTRY))
    parser.add_argument("--metadata-cache")
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args(argv)
    print(json.dumps(backfill_manifest(args.manifest,args.patch_registry,metadata_cache=args.metadata_cache,dry_run=args.dry_run),indent=2,sort_keys=True))
    return 0
if __name__=="__main__": raise SystemExit(main())
