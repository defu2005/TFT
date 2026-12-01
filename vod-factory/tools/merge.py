"""Emit JSONL from accepted attempts, checking receipt bytes and half-open core."""
import argparse
import hashlib
import json
from pathlib import Path
from factory import ident

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("source_id")
p.add_argument("kind",choices=["timeline","events"])
p.add_argument("--root",type=Path,default=Path.cwd())
a=p.parse_args()
seen,jobs,rows=set(),[],[]
for f in (a.root/"jobs").glob("*.json"):
    j=json.loads(f.read_text())
    if j["source_id"]!=a.source_id or j["status"]!="submitted": continue
    job=ident(j["job_id"])
    expected=f"results/{job}/{ident(j['attempt_id'])}"
    if j["accepted_result"]!=expected: raise ValueError("invalid accepted result path")
    out=a.root/expected
    name=a.kind+".jsonl"; b=(out/name).read_bytes()
    r=json.loads((out/"submission.json").read_text())
    if r["hashes"][name]!=hashlib.sha256(b).hexdigest(): raise ValueError("receipt hash mismatch")
    m=json.loads((a.root/"manifests"/(job+".json")).read_text())
    s,e=m["core_start_ns"],m["core_end_ns"]
    jobs.append((s,e))
    rows.extend((v,job) for v in map(json.loads,b.splitlines()) if s<=v["vod_ns"]<e)
    if len(b.splitlines()) != sum(k==job for _,k in rows): raise ValueError("out of core on merge")
jobs.sort()
if any(e>s2 for (_,e),(s2,_) in zip(jobs,jobs[1:])): raise ValueError("overlapping core")
for row,job in sorted(rows,key=lambda p:(p[0]["vod_ns"],p[1],p[0]["id"])):
    key=(job,row["id"])
    if key in seen: raise ValueError("duplicate row")
    seen.add(key)
    print(json.dumps(dict(row,job_id=job),ensure_ascii=False,sort_keys=True))
