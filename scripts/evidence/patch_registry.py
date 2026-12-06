"""Validated patch/ruleset registry and deterministic VOD metadata resolution."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, date, time, timedelta, timezone
import hashlib, json, pathlib, re
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY = REPO_ROOT / "contracts" / "tft-patch-registry.json"
SIDE_MODE_TITLE_RE = re.compile(r"\b(?:revival|hyper[ -]+roll|double[ -]+up|choncc)\b", re.I)
PATCH_RE = re.compile(r"(?<![\w.])(?P<major>\d+\.\d+)(?P<micro>[a-z])?(?:\s*(?:-\s*)?(?P<hf>hf\d+|hotfix(?:\s*\d+)?))?\b(?!\.\d|\s*%)", re.I)
WILDCARD_RE = re.compile(r"^\d+\.(?:x|\*)$", re.I)
SET_RE = re.compile(r"\bset\s*(\d{1,2}(?:\.\d+)?)\b|\bs(1\d|20)\b", re.I)

@dataclass(frozen=True)
class PatchResolution:
    set_id: str | None
    patch_id: str | None
    major_patch: str | None
    micro_patch: str | None
    hotfix_id: str | None
    environment: str | None
    ruleset_id: str | None
    ruleset_ref: dict[str, Any] | None
    lexicon_path: str | None
    patch_status: str
    resolution_source: str
    candidate_patch_ids: tuple[str, ...]
    published_at_utc: str | None
    reason: str


def _dt(value: str) -> datetime:
    if not isinstance(value, str): raise ValueError("timestamp must be a string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0): raise ValueError("timestamp must be UTC")
    return parsed.astimezone(timezone.utc)

def _time_window(raw: dict[str, Any]):
    for key in ("published_at_utc", "published_at", "upload_date"):
        val = raw.get(key)
        if not val: continue
        text = str(val).strip()
        try:
            if re.fullmatch(r"\d{8}", text):
                d=date(int(text[:4]),int(text[4:6]),int(text[6:8]))
                start=datetime.combine(d,time.min,tzinfo=timezone.utc)
                return start, datetime.combine(d,time.max,tzinfo=timezone.utc), d.isoformat()
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
                d=date.fromisoformat(text)
                start=datetime.combine(d,time.min,tzinfo=timezone.utc)
                return start, datetime.combine(d,time.max,tzinfo=timezone.utc), d.isoformat()
            dt=_dt(text); return dt,dt,dt.isoformat().replace("+00:00","Z")
        except (ValueError, TypeError): pass
    return None,None,None

def _compose(p):
    return p["major_patch"] + (p.get("micro_patch") or "") + ("-"+p["hotfix_id"] if p.get("hotfix_id") else "") + ("-pbe" if p.get("environment")=="pbe" else "")

def _sha256_text_file(path: pathlib.Path) -> str:
    """Hash text assets independently of Git's Windows CRLF checkout conversion."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()

def validate_registry(registry: dict[str, Any], repo_root: pathlib.Path | str | None = None) -> list[str]:
    root=pathlib.Path(repo_root or REPO_ROOT).resolve(); errors=[]
    if not isinstance(registry,dict) or registry.get("schema")!="tft.patch_registry.v1": return ["invalid registry schema"]
    sets=registry.get("sets"); patches=registry.get("patches")
    if not isinstance(sets,dict): errors.append("sets must be an object"); sets={}
    else:
        for sid,meta in sets.items():
            if not isinstance(sid,str) or not re.fullmatch(r"set\d+(?:\.5)?",sid): errors.append(f"sets[{sid!r}]: invalid set_id")
            if not isinstance(meta,dict): errors.append(f"sets[{sid!r}]: entry must be an object")
    if not isinstance(patches,list): errors.append("patches must be a list"); patches=[]
    seen_patch=set(); seen_rules=set(); grouped={}
    for i,p in enumerate(patches):
        if not isinstance(p,dict): errors.append(f"patches[{i}]: entry must be an object"); continue
        label=f"patches[{i}]"; sid=p.get("set_id"); pid=p.get("patch_id"); ref=p.get("ruleset_ref") or {}
        interval_status=p.get("interval_status")
        if interval_status not in ("sourced", "unsourced"):
            errors.append(f"{label}: invalid interval_status")
        if interval_status == "sourced":
            if not isinstance(p.get("source"), str) or not p["source"].strip():
                errors.append(f"{label}: sourced interval requires a non-empty source")
            try:
                _dt(p.get("retrieved_at_utc"))
            except (ValueError, TypeError):
                errors.append(f"{label}: sourced interval requires valid UTC retrieved_at_utc")
        elif interval_status == "unsourced" and (p.get("source") is not None or p.get("retrieved_at_utc") is not None):
            errors.append(f"{label}: unsourced interval provenance must be null")
        if not isinstance(ref,dict): errors.append(f"{label}: ruleset_ref must be an object"); ref={}
        if not re.fullmatch(r"set\d+(?:\.5)?",str(sid)): errors.append(f"{label}: invalid set_id")
        if sid not in sets: errors.append(f"{label}: unknown set_id {sid}")
        if not isinstance(pid,str) or not re.fullmatch(r"\d+\.\d+[a-z]?(?:-hf\d+)?(?:-pbe)?",pid): errors.append(f"{label}: invalid patch_id")
        if pid in seen_patch: errors.append(f"duplicate patch_id {pid}")
        seen_patch.add(pid)
        rid=ref.get("ruleset_id")
        if rid in seen_rules: errors.append(f"duplicate ruleset_id {rid}")
        seen_rules.add(rid)
        if p.get("environment") not in ("live","pbe"): errors.append(f"{label}: invalid environment")
        major=p.get("major_patch"); micro=p.get("micro_patch"); hotfix=p.get("hotfix_id")
        if not isinstance(major,str) or not re.fullmatch(r"\d+\.\d+",major): errors.append(f"{label}: invalid major_patch")
        if micro is not None and (not isinstance(micro,str) or not re.fullmatch(r"[a-z]",micro)): errors.append(f"{label}: invalid micro_patch")
        if hotfix is not None and (not isinstance(hotfix,str) or not re.fullmatch(r"hf\d+",hotfix)): errors.append(f"{label}: invalid hotfix_id")
        expected_lexicon_digest=p.get("lexicon_sha256")
        if not isinstance(expected_lexicon_digest,str) or not re.fullmatch(r"[0-9a-fA-F]{64}",expected_lexicon_digest): errors.append(f"{label}: missing or invalid lexicon_sha256")
        try:
            if _compose(p)!=pid: errors.append(f"{label}: patch_id does not match components")
            start=_dt(p["effective_from_utc"]); end=_dt(p["effective_to_utc"]) if p.get("effective_to_utc") else None
            if end and start>=end: errors.append(f"{label}: effective_from_utc must precede effective_to_utc")
        except (ValueError,KeyError,TypeError) as e: errors.append(f"{label}: invalid UTC interval ({e})"); continue
        if rid != f"{sid}:{pid}:{p.get('environment')}": errors.append(f"{label}: inconsistent ruleset_id")
        # Placeholder dates are non-authoritative. Only sourced intervals participate
        # in overlap validation, matching timestamp resolution's sourced-only policy.
        if interval_status == "sourced":
            grouped.setdefault((sid,p.get("environment")),[]).append((start,end,pid))
        for field,path_field in (("lexicon_path","lexicon_sha256"),("ruleset_ref.ruleset_path",None)):
            path=p.get("lexicon_path") if field=="lexicon_path" else ref.get("ruleset_path")
            if not path: errors.append(f"{label}: missing {field}"); continue
            full=(root/path).resolve()
            if not full.is_relative_to(root) or not full.is_file(): errors.append(f"{label}: missing or unsafe {field}"); continue
            if field=="lexicon_path":
                try:
                    lex=json.loads(full.read_text(encoding="utf-8"))
                    if not isinstance(lex,dict): errors.append(f"{label}: invalid lexicon JSON")
                    if isinstance(expected_lexicon_digest,str) and re.fullmatch(r"[0-9a-fA-F]{64}",expected_lexicon_digest) and _sha256_text_file(full).lower()!=expected_lexicon_digest.lower(): errors.append(f"{label}: lexicon sha256 mismatch")
                except Exception as e: errors.append(f"{label}: invalid lexicon JSON ({e})")
            else:
                try: json.loads(full.read_text(encoding="utf-8"))
                except Exception as e: errors.append(f"{label}: invalid ruleset JSON ({e})")
                actual_ruleset_digest=_sha256_text_file(full)
                if ref.get("ruleset_sha256")!=actual_ruleset_digest: errors.append(f"{label}: ruleset sha256 mismatch")
    for key,items in grouped.items():
        items.sort(key=lambda x:x[0]); open_count=sum(end is None for _,end,_ in items)
        if open_count>1: errors.append(f"multiple open heads for {key}")
        for left,right in zip(items,items[1:]):
            if left[1] is None or right[0]<left[1]: errors.append(f"overlap in {key}: {left[2]} and {right[2]}")
    live=sorted((start,end,pid) for (sid,env),items in grouped.items() if env=="live" for start,end,pid in items)
    for a,b in zip(live,live[1:]):
        if a[1] is None or b[0]<a[1]: errors.append(f"live intervals overlap: {a[2]} and {b[2]}")
    return errors

def load_patch_registry(path: pathlib.Path | str = DEFAULT_REGISTRY) -> dict[str, Any]:
    p=pathlib.Path(path).resolve(); registry=json.loads(p.read_text(encoding="utf-8")); root=p.parent.parent if p.parent.name=="contracts" else p.parent; errors=validate_registry(registry,root)
    if errors: raise ValueError("Invalid patch registry: " + "; ".join(errors))
    return registry

def _text(raw):
    tags=raw.get("tags") or []
    if isinstance(tags,(list,tuple,set)): tags=" ".join(map(str,tags))
    return " ".join(str(raw.get(k) or "") for k in ("title","description"))+" "+str(tags)

def _resolution(status, source, reason, *, set_id=None, patch=None, candidates=(), published=None):
    resolved = bool(patch and status == "resolved")
    return PatchResolution(patch.get("set_id") if resolved else set_id, patch.get("patch_id") if resolved else None, patch.get("major_patch") if resolved else None, patch.get("micro_patch") if resolved else None, patch.get("hotfix_id") if resolved else None, patch.get("environment") if resolved else None, (patch.get("ruleset_ref") or {}).get("ruleset_id") if resolved else None, patch.get("ruleset_ref") if resolved else None, patch.get("lexicon_path") if resolved else None, status,source,tuple(candidates),published,reason)

def resolve_patch_metadata(raw_entry: dict[str, Any], registry: dict[str, Any], *, boundary_grace_sec: int=21600, allow_pbe: bool=False) -> PatchResolution:
    raw=raw_entry or {}; text=_text(raw); low=text.lower(); sets=registry.get("sets",{}); patches=registry.get("patches",[])
    if SIDE_MODE_TITLE_RE.search(text) or any(str(mode).lower() in low for s in sets.values() for mode in s.get("rejected_modes",[])):
        return _resolution("rejected_mode","none","side mode is excluded")
    set_tokens=set()
    explicit_set=raw.get("set")
    if explicit_set is None: explicit_set=raw.get("set_id")
    if explicit_set is not None:
        m=re.search(r"(\d+(?:\.\d+)?)",str(explicit_set));
        if m: set_tokens.add("set"+m.group(1).removesuffix(".0"))
    for m in SET_RE.finditer(text): set_tokens.add("set"+(m.group(1) or m.group(2)))
    for sid,meta in sets.items():
        for alias in meta.get("aliases",[]):
            if alias.lower() in low and ("tft" in low or "teamfight tactics" in low or len(set_tokens)):
                set_tokens.add(sid)
    # Explicit patch is a signal too; wildcard contributes only its set.
    explicit_patch=str(raw.get("patch") or "").strip()
    wildcard=bool(WILDCARD_RE.fullmatch(explicit_patch))
    if wildcard: set_tokens.add("set"+explicit_patch.split(".")[0])
    text_matches=[]
    for m in PATCH_RE.finditer(text):
        before=text[max(0,m.start()-28):m.start()].lower(); after=text[m.end():m.end()+20].lower()
        if not any(x in before for x in ("tft","patch","set","teamfight")) and not any(x in after for x in ("patch","pbe")): continue
        hf=m.group("hf"); hf_id=("hf"+re.search(r"\d+",hf).group(0) if hf and (hf.startswith("hf") or re.search(r"\d+",hf)) else None)
        text_matches.append((m.group("major"),m.group("micro").lower() if m.group("micro") else None,hf_id))
    if re.search(r"\bhotfix\b",low) and not re.search(r"\bhotfix\s*\d+\b",low) and not re.search(r"\bhf\d+\b",low) and text_matches:
        major,micro,_=text_matches[-1]; text_matches[-1]=(major,micro,"hf?")
    # Canonicalize explicit patch spelling.
    if explicit_patch and not wildcard:
        em=re.fullmatch(r"(\d+\.\d+)([a-z])?(?:-?(hf\d+))?(-pbe)?",explicit_patch,re.I)
        if em: text_matches.insert(0,(em.group(1),em.group(2).lower() if em.group(2) else None,em.group(3).lower() if em.group(3) else None));
        elif re.match(r"^\d+\.",explicit_patch): return _resolution("unresolved","explicit_metadata","unrecognized explicit patch spelling")
    unique_sets=set(set_tokens); unique_patches=set(text_matches)
    if len(unique_sets)>1 or len(unique_patches)>1:
        cand=[p["patch_id"] for p in patches if (not unique_sets or p["set_id"] in unique_sets) and (not unique_patches or any(p["major_patch"]==m and (mi is None or p.get("micro_patch")==mi) and (hf is None or p.get("hotfix_id")==hf) for m,mi,hf in unique_patches))]
        return _resolution("conflict","text_only","conflicting set or patch signals",candidates=cand)
    set_id=next(iter(unique_sets),None)
    if set_id is None and unique_patches:
        token_hint=next(iter(unique_patches))
        hinted={p["set_id"] for p in patches if p["major_patch"]==token_hint[0] and (token_hint[1] is None or p.get("micro_patch")==token_hint[1]) and (token_hint[2] is None or p.get("hotfix_id")==token_hint[2])}
        if len(hinted)==1: set_id=next(iter(hinted))
    if set_id and set_id not in sets: return _resolution("unresolved","none","set is not in registry",set_id=set_id)
    token=next(iter(unique_patches),None)
    start,end,published=_time_window(raw)
    explicit_env=str(raw.get("environment") or "").strip().lower()
    pbe_signal=explicit_env=="pbe" or bool(re.search(r"\bpbe\b",low)) or bool(token and explicit_patch.lower().endswith("-pbe"))
    if explicit_env=="live" and pbe_signal: return _resolution("conflict","explicit_metadata","live environment conflicts with PBE signal",set_id=set_id,published=published)
    env=explicit_env if explicit_env in ("live","pbe") else ("pbe" if pbe_signal else None)
    if pbe_signal and not allow_pbe: return _resolution("conflict","explicit_metadata","PBE metadata is disabled",set_id=set_id,published=published)
    candidates=[p for p in patches if (not set_id or p["set_id"]==set_id) and (not env or p["environment"]==env)]
    if not env and token:
        token_envs={p["environment"] for p in candidates if p["major_patch"]==token[0] and (token[1] is None or p.get("micro_patch")==token[1]) and (token[2] is None or p.get("hotfix_id")==token[2])}
        if len(token_envs)==1:
            env=next(iter(token_envs)); candidates=[p for p in candidates if p["environment"]==env]
        if env=="pbe" and not allow_pbe: return _resolution("conflict","explicit_metadata","PBE metadata is disabled",set_id=set_id,published=published)
    if not env and start:
        window_candidates=[p for p in candidates if p.get("interval_status") == "sourced" and (not token or (p["major_patch"]==token[0] and (token[1] is None or p.get("micro_patch")==token[1]) and (token[2] is None or p.get("hotfix_id")==token[2])))]
        pbes=[p for p in window_candidates if p["environment"]=="pbe" and _dt(p["effective_from_utc"])<=end and (not p.get("effective_to_utc") or start<_dt(p["effective_to_utc"]))]
        live=[p for p in window_candidates if p["environment"]=="live" and _dt(p["effective_from_utc"])<=end and (not p.get("effective_to_utc") or start<_dt(p["effective_to_utc"]))]
        if pbes and not live and not allow_pbe: return _resolution("conflict","timestamp_only","PBE metadata is disabled",set_id=set_id,published=published)
        if pbes and not live: env="pbe"
        elif pbes and live: return _resolution("ambiguous","timestamp_only","live and PBE windows overlap",set_id=set_id,candidates=[p["patch_id"] for p in pbes+live],published=published)
        else: env="live"
        candidates=[p for p in candidates if p["environment"]==env]
    elif not env: env="live"; candidates=[p for p in candidates if p["environment"]==env]
    if token:
        major,micro,hf=token
        matches=[p for p in candidates if p["major_patch"]==major and (micro is None or p.get("micro_patch")==micro) and (hf is None or p.get("hotfix_id")==hf)]
        if not matches: return _resolution("unresolved","text_only","patch token does not match this set/environment",set_id=set_id,published=published)
        if start is None:
            if len(matches)==1 and (micro is not None or hf is not None): return _resolution("resolved","text_only","unique exact patch token",set_id=set_id,patch=matches[0])
            return _resolution("ambiguous","text_only","patch token spans multiple registry entries or lacks date",set_id=set_id,candidates=[p["patch_id"] for p in matches],published=published)
        sourced_matches=[p for p in matches if p.get("interval_status") == "sourced"]
        if not sourced_matches:
            if len(matches)==1 and (micro is not None or hf is not None or (explicit_patch and explicit_patch.lower()==matches[0]["patch_id"].lower())):
                return _resolution("resolved","text_only","explicit patch token matched (interval dates unsourced)",set_id=set_id,patch=matches[0],published=published)
            return _resolution("ambiguous","text_only","patch interval lacks sourced date provenance",set_id=set_id,candidates=[p["patch_id"] for p in matches],published=published)
        grace=timedelta(seconds=max(0,boundary_grace_sec) if micro is None and hf is None else 0)
        lo,hi=start-grace,end+grace
        hits=[p for p in sourced_matches if _dt(p["effective_from_utc"])<=hi and (not p.get("effective_to_utc") or lo<_dt(p["effective_to_utc"]))]
        if (micro is not None or hf is not None) and not hits and all(end < _dt(m["effective_from_utc"]) for m in sourced_matches):
            return _resolution("conflict","text_and_timestamp","published before named patch existed",set_id=set_id,candidates=[m["patch_id"] for m in sourced_matches],published=published)
        if len(hits)==1:
            p=hits[0]
            return _resolution("resolved","text_and_timestamp","patch token and publication window agree",set_id=set_id,patch=p,published=published)
        return _resolution("ambiguous","text_and_timestamp","publication window does not identify one named patch",set_id=set_id,candidates=[p["patch_id"] for p in sourced_matches],published=published)
    if wildcard:
        return _resolution("ambiguous","none","legacy wildcard patch cannot identify a patch",set_id=set_id,candidates=[p["patch_id"] for p in candidates],published=published)
    if start is None: return _resolution("unresolved","none","no patch token or publication timestamp",set_id=set_id,published=published)
    grace=timedelta(seconds=max(0,boundary_grace_sec)); lo,hi=start-grace,end+grace
    hits=[p for p in candidates if p.get("interval_status") == "sourced" and _dt(p["effective_from_utc"])<=hi and (not p.get("effective_to_utc") or lo<_dt(p["effective_to_utc"]))]
    if len(hits)==1: return _resolution("resolved","timestamp_only","publication window identifies one patch",set_id=set_id,patch=hits[0],published=published)
    if len(hits)>1: return _resolution("ambiguous","timestamp_only","publication window intersects multiple patches",set_id=set_id,candidates=[p["patch_id"] for p in hits],published=published)
    return _resolution("unresolved","timestamp_only","publication window is outside known patches",set_id=set_id,published=published)

def normalize_manifest_v1_compat(manifest: dict[str, Any], registry: dict[str, Any] | None=None) -> dict[str, Any]:
    doc=json.loads(json.dumps(manifest)); registry=registry or load_patch_registry();
    if doc.get("schema")!="tft.evidence.manifest.v1": return doc
    doc["schema"]="tft.evidence.manifest.v2"
    for entry in doc.get("entries") or []:
        if not isinstance(entry,dict): continue
        old=entry.get("patch")
        if old and WILDCARD_RE.fullmatch(str(old)):
            entry.setdefault("set_id","set"+str(old).split(".")[0])
            candidates=[p["patch_id"] for p in registry["patches"] if p["set_id"]==entry["set_id"] and p.get("environment")=="live"]
            entry.update(patch_id=None,ruleset_id=None,patch_status="ambiguous",candidate_patch_ids=candidates,legacy_patch_hint=old)
            entry["patch"]=None; continue
        if old:
            variants=[p for p in registry["patches"] if p["patch_id"]==old and p["environment"]=="live"]
            matches=[p for p in variants if p["environment"]=="live"]
            if len(matches)==1:
                p=matches[0]; entry.update(set_id=p["set_id"],patch_id=p["patch_id"],major_patch=p["major_patch"],micro_patch=p.get("micro_patch"),hotfix_id=p.get("hotfix_id"),environment=p["environment"],ruleset_id=p["ruleset_ref"]["ruleset_id"],ruleset_ref=p["ruleset_ref"],lexicon_path=p["lexicon_path"],patch_status="resolved",candidate_patch_ids=[])
                entry["patch"]=p["patch_id"]
            else:
                entry.update(patch_id=None,ruleset_id=None,patch_status="ambiguous",candidate_patch_ids=[p["patch_id"] for p in matches],legacy_patch_hint=old)
                entry["patch"]=None
        else: entry.update(patch_id=None,ruleset_id=None,patch_status="unresolved",candidate_patch_ids=[])
    return doc
