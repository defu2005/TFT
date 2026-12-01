#!/usr/bin/env python3
"""Small Git-only coordinator. Python standard library + git."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
import uuid

UTC = dt.timezone.utc
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")

def ident(x):
    if not ID.fullmatch(x): raise ValueError(f"invalid identifier: {x}")
    return x

def obj(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"

def now():
    return dt.datetime.now(UTC)

def timestamp(s):
    t = dt.datetime.fromisoformat(s)
    if t.tzinfo is None: raise ValueError("timestamp requires timezone")
    return t

def git(*a, cwd=None):
    return sp.run(["git", *a], cwd=cwd, check=True, stdout=sp.PIPE, text=True).stdout.strip()

class Repo:
    def __init__(self, remote, branch, root):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9/_-]*", branch):
            raise ValueError("bad branch")
        self.root = root
        self.ref = f"refs/heads/{branch}"
        self.url = git("remote", "get-url", "--push", remote)
        if not re.match(r"(?:[a-zA-Z][a-zA-Z0-9+.-]*://|[^/]+@[^:]+:|[^/]+:)",self.url): self.url = str(Path(self.url).resolve())
        git("init", "-q", cwd=root)
        git("fetch", "-q", "--no-tags", "--", self.url, self.ref, cwd=root)
        self.head = git("rev-parse", "FETCH_HEAD", cwd=root)
        git("checkout", "-q", "--detach", self.head, cwd=root)
        self.prefix = "vod-factory/" if (root/"vod-factory/tools/factory.py").is_file() else ""
        self.root = root / self.prefix

    def write(self, path, data, new=False):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("x" if new else "w", encoding="utf8") as f:
            f.write(obj(data) if isinstance(data, (dict,list)) else data)
        git("add", "--", path, cwd=self.root)

    def read(self, path):
        return json.loads((self.root / path).read_text(encoding="utf8"))

    def blob(self, path):
        return git("rev-parse", f"{self.head}:{getattr(self, 'prefix', '')}{path}", cwd=self.root)

    def push(self, message):
        git("-c","user.name=TFT VOD Factory","-c","user.email=tft-vod-factory@users.noreply.github.com",
            "commit","-qm",message,cwd=self.root)
        commit = git("rev-parse","HEAD",cwd=self.root)
        # Fast-forward only. Two children of the same fetched head cannot both succeed.
        cmd = ["git","push","--porcelain","--",self.url,f"{commit}:{self.ref}"]
        result = sp.run(cmd,cwd=self.root,text=True,stdout=sp.PIPE,stderr=sp.PIPE)
        if result.returncode:
            # A lost response can mean the server accepted it. Check ancestry first.
            try:
                git("fetch","-q","--no-tags","--",self.url,self.ref,cwd=self.root)
                latest = git("rev-parse","FETCH_HEAD",cwd=self.root)
            except sp.CalledProcessError:
                raise ValueError(f"push uncertain: check remote for {commit} before retry") from None
            if sp.run(["git","merge-base","--is-ancestor",commit,latest],cwd=self.root).returncode:
                if latest != self.head:
                    raise ValueError("branch changed; reread state and SHA before retry") from None
                # Hook rejection or permission failure; do not call it contention.
                raise ValueError(f"push rejected with unchanged head: {result.stdout.strip()} {result.stderr.strip()}") from None
        return commit

def source_id(platform, vod):
    if platform == "twitch" and not re.fullmatch(r"[1-9][0-9]*", vod): raise ValueError("use canonical numeric Twitch VOD ID")
    if platform == "youtube" and not re.fullmatch(r"[A-Za-z0-9_-]{11}", vod): raise ValueError("invalid YouTube ID")
    if platform not in {"twitch","youtube"}: raise ValueError("unsupported platform")
    return f"{platform}/{vod}"

def current(r,path,expected):
    actual = r.blob(path)
    if expected != actual: raise ValueError(f"stale blob SHA: current is {actual}")
    return r.read(path)

def lease(job,args,t):
    if (job["status"] != "leased" or job["worker_id"] != args.worker_id
        or job["attempt_id"] != args.attempt_id or timestamp(job["lease_until"]) <= t):
        raise ValueError("worker/attempt does not hold a live lease")

def files_for_submission(root, job, manifest):
    names = ("timeline.jsonl","events.jsonl","evidence.json","benchmark.json","feedback.json")
    blobs = {}
    for name in names:
        p = root / name
        if p.stat().st_size > 2_000_000: raise ValueError(f"{name}: 2 MB metadata cap")
        blobs[name] = p.read_text(encoding="utf8")
    ev = json.loads(blobs["evidence.json"])
    if not isinstance(ev, list): raise ValueError("evidence.json must be a list")
    evidence = {}
    lo,hi = manifest["clip_start_ns"],manifest["clip_end_ns"]
    for row in ev:
        eid = ident(row["id"])
        if eid in evidence or not lo <= row["vod_ns"] < hi: raise ValueError("duplicate or out-of-clip evidence")
        if not HEX.fullmatch(row["asset_sha256"]) or not re.fullmatch(r"frame-[0-9]+\.png",row["asset"]):
            raise ValueError("evidence requires a frame PNG name and SHA-256")
        if type(row["frame"]) is not int or not 0 <= row["frame"] < manifest["frames"]:
            raise ValueError("invalid frame index")
        if row["asset"] != f"frame-{row['frame']}.png":
            raise ValueError("frame asset/index mismatch")
        frame_map = manifest.get("source_pts_ticks")
        if frame_map is not None:
            n,d = manifest["source_time_base"]
            from fractions import Fraction
            expected = manifest["source_origin_ns"] + round(Fraction(frame_map[row["frame"]] * n * 10**9, d))
            if row["vod_ns"] != expected:
                raise ValueError("evidence timestamp differs from frame map")
        evidence[eid] = row
    lo,hi = manifest["core_start_ns"],manifest["core_end_ns"]
    seen = set()
    allowed = {"observed","inferred","obscured","ambiguous","untested"}
    for name in names[:2]:
        prev = -1
        for line in blobs[name].splitlines():
            row = json.loads(line)
            pts,key,status = row["vod_ns"],ident(row["id"]),row["status"]
            if type(pts) is not int or not lo <= pts < hi or pts < prev or key in seen or status not in allowed:
                raise ValueError(f"{name}: duplicate, invalid status, out of order or outside owned core")
            prev = pts; seen.add(key)
            refs = row.get("evidence_ids", [])
            if not isinstance(refs,list) or any(k not in evidence for k in refs) or (status in {"observed","inferred"} and not refs):
                raise ValueError("missing evidence")
    if not seen: raise ValueError("at least one timeline or event row required")
    b = json.loads(blobs["benchmark.json"])
    for k in ("decoded_frames","decode_scan_s","semantic_review_s","wall_s","measurement_notes","accuracy"):
        if k not in b: raise ValueError(f"benchmark missing {k}")
    if type(b["decoded_frames"]) is not int or not 1 <= b["decoded_frames"] <= manifest["frames"]:
        raise ValueError("invalid decoded frame count")
    for k in ("decode_scan_s","semantic_review_s","wall_s"):
        v = b[k]
        if v is not None and (type(v) not in (int,float) or not 0 <= v < float("inf")):
            raise ValueError("invalid benchmark timing")
    f = json.loads(blobs["feedback.json"])
    if not isinstance(f,list): raise ValueError("feedback must be a list, [] when no issues")
    for item in f:
        if any(not isinstance(item.get(k),str) or not item[k].strip() for k in ("domain","problem","proposal")):
            raise ValueError("feedback requires domain, problem and proposal")
        if any(k not in evidence for k in item.get("evidence_ids",[])): raise ValueError("unknown feedback evidence")
    return blobs

def act(a,r):
    cmd = a.command
    # A repo-level pause (set by the coordinator) blocks opening new work only.
    intake = r.root / "intake-state.json"
    if cmd in {"register", "enqueue"} and intake.exists():
        if json.loads(intake.read_text(encoding="utf8")).get("state") == "paused":
            raise ValueError("VOD intake is paused; audit existing jobs only")
    if cmd == "register":
        src = source_id(a.platform,a.vod)
        url = f"https://www.twitch.tv/videos/{a.vod}" if a.platform == "twitch" else f"https://www.youtube.com/watch?v={a.vod}"
        r.write(f"sources/{src}.json",dict(source_id=src,url=url,status="registered",collector_id=a.worker_id,recorded_at=now().isoformat()),new=True)
        return dict(commit=r.push(f"Register {src}"),source_id=src)
    if cmd == "enqueue":
        manifest = json.loads(Path(a.manifest).read_text(encoding="utf8"))
        src = source_id(*manifest["source_id"].split("/"))
        r.read(f"sources/{src}.json")
        key = ident(a.job_id)
        if manifest["job_id"] != key: raise ValueError("manifest job_id mismatch")
        lo,s,e,hi = (manifest[k] for k in ("clip_start_ns","core_start_ns","core_end_ns","clip_end_ns"))
        asset_hash=manifest["media_sha256"]
        if not (0 <= lo <= s < e <= hi and s-lo <= 3*10**9 and hi-e <= 3*10**9 and e-s <= 180*10**9 and HEX.fullmatch(asset_hash)):
            raise ValueError("invalid clip intervals or media hash")
        if not HEX.fullmatch(a.skill_sha256): raise ValueError("invalid skill digest")
        pinned = json.loads((r.root/"skills/version.json").read_text(encoding="utf8"))
        if pinned["bundle_sha256"] != a.skill_sha256: raise ValueError("skill digest is not pinned")
        for p in (r.root/"manifests").glob("*.json"):
            x=json.loads(p.read_text(encoding="utf8"))
            if x["source_id"]==src and max(s,x["core_start_ns"]) < min(e,x["core_end_ns"]):
                raise ValueError("source core overlaps existing job")
        r.write(f"manifests/{key}.json",manifest,new=True)
        r.write(f"jobs/{key}.json",dict(job_id=key,source_id=src,status="queued",worker_id=None,attempt_id=None,lease_until=None,accepted_result=None,skill_sha256=a.skill_sha256),new=True)
        return dict(commit=r.push(f"Queue {key}"))
    path = f"jobs/{a.job_id}.json"
    if cmd == "inspect": return dict(blob_sha=r.blob(path),job=r.read(path))
    job=current(r,path,a.expected_sha)
    t=now()
    if cmd == "claim":
        expired=job["status"]=="leased" and timestamp(job["lease_until"]) <= t
        if job["status"] not in {"queued","failed"} and not expired: raise ValueError("job unavailable")
        job.update(status="leased",worker_id=a.worker_id,attempt_id=uuid.uuid4().hex,
                   lease_until=(t+dt.timedelta(seconds=a.seconds)).isoformat())
    else:
        lease(job,a,t)
        if cmd == "renew": job["lease_until"]=(t+dt.timedelta(seconds=a.seconds)).isoformat()
        if cmd == "fail":
            failpath=f"feedback/{a.job_id}/{a.attempt_id}.json"
            r.write(failpath,dict(worker_id=a.worker_id,reason=a.reason),new=True)
            job.update(status="failed",lease_until=None)
        if cmd == "submit":
            manifest=r.read(f"manifests/{a.job_id}.json")
            blobs=files_for_submission(Path(a.directory),job,manifest)
            if timestamp(job["lease_until"]) <= now(): raise ValueError("lease expired during validation")
            out=f"results/{a.job_id}/{a.attempt_id}"
            for name,data in blobs.items():
                dest=f"feedback/{a.job_id}/{a.attempt_id}.json" if name=="feedback.json" else f"{out}/{name}"
                r.write(dest,data,new=True)
            r.write(f"{out}/submission.json",dict(job_id=a.job_id,attempt_id=a.attempt_id,worker_id=a.worker_id,
                skill_sha256=job["skill_sha256"],media_sha256=manifest["media_sha256"],submitted_at=t.isoformat(),
                hashes={k:hashlib.sha256(v.encode()).hexdigest() for k,v in blobs.items()}),new=True)
            job.update(status="submitted",lease_until=None,accepted_result=out)
    r.write(path,job)
    sha=git("hash-object",path,cwd=r.root)
    return dict(commit=r.push(f"{cmd.capitalize()} {a.job_id}"),blob_sha=sha,job=job)

def duration(v):
    value=int(v)
    if not 30 <= value <= 86400: raise ValueError("lease must be 30..86400 seconds")
    return value

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--remote",default="origin")
    p.add_argument("--branch",default="codex/tft-vod-factory")
    sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("register"); q.add_argument("platform"); q.add_argument("vod"); q.add_argument("worker_id",type=ident)
    q=sub.add_parser("enqueue"); q.add_argument("job_id",type=ident); q.add_argument("manifest"); q.add_argument("skill_sha256")
    for verb in ("inspect","claim","renew","submit","fail"):
        q=sub.add_parser(verb); q.add_argument("job_id",type=ident)
        if verb=="inspect": continue
        q.add_argument("worker_id",type=ident)
        if verb!="claim": q.add_argument("attempt_id",type=ident)
        q.add_argument("expected_sha")
        if verb in {"claim","renew"}: q.add_argument("--seconds",type=duration,default=1800)
        if verb=="submit": q.add_argument("directory")
        if verb=="fail": q.add_argument("reason")
    args=p.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="tft-factory-") as d:
            result=act(args,Repo(args.remote,args.branch,Path(d)))
        print(obj(result),end="")
    except (ValueError,KeyError,TypeError,OSError,sp.CalledProcessError) as e:
        print(f"factory: {e}",file=sys.stderr); return 1
    return 0
if __name__=="__main__": sys.exit(main())
