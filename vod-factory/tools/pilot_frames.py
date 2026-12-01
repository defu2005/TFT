#!/usr/bin/env python3
"""Fallback VOD pilot frame scan + native-resolution anchors; never assigns labels."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess as sp
from time import perf_counter
from clip import NS, probe, sha
from factory import obj

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("media",type=Path)
p.add_argument("manifest",type=Path)
p.add_argument("out",type=Path)
p.add_argument("--extra",type=int,nargs="*",default=[])
a=p.parse_args()
t=perf_counter()
m=json.loads(a.manifest.read_text())
assert sha(a.media)==m["media_sha256"]
s,ticks,tb=probe(a.media)
assert len(ticks)==m["frames"]
original=[m["source_origin_ns"]+round(Fraction(x*m["source_time_base"][0]*NS,m["source_time_base"][1])) for x in m["source_pts_ticks"]]
assert [round(x*tb*NS) for x in ticks]==[x-original[0] for x in original]
a.out.mkdir(parents=True,exist_ok=False)
w,h=s["width"],s["height"]
# Pixel-difference proposals on calibrated 720p crops. Native color frames for semantic inspection.
if (w,h)!=(1280,720): raise ValueError("pilot ROI requires exact input geometry")
rois={"stage":(490,0,800,23),"level":(225,582,344,611),"gold":(638,582,730,615),
      "shop":(370,617,1030,715),"board":(220,95,1060,500),"bench":(222,492,1039,566)}
def sparse(pix,roi):
    x,y,r,b=roi
    return b"".join(pix[j*w+x:j*w+r:4] for j in range(y,b,4))
proc=sp.Popen(["ffmpeg","-v","error","-nostdin","-i",str(a.media),"-map","0:v:0",
   "-pix_fmt","gray","-c:v","rawvideo","-threads:v","1","-fps_mode","passthrough","-f","rawvideo","-"],stdout=sp.PIPE)
prev={}
n=0
with (a.out/"frame_scan.jsonl").open("x") as f:
    while pix:=proc.stdout.read(w*h):
        if len(pix)!=w*h or n>=len(ticks): raise ValueError("frame decode/PTS mismatch")
        cur={k:sparse(pix,v) for k,v in rois.items()}
        changes={k:round(sum(abs(a-b) for a,b in zip(v,prev.get(k,v)))/len(v),4) for k,v in cur.items()}
        f.write(json.dumps(dict(frame=n,clip_pts=ticks[n],vod_ns=original[n],changes=changes),sort_keys=True)+"\n")
        n+=1;prev=cur
if n!=len(ticks) or proc.wait()!=0: raise ValueError("incomplete scan")
scan=perf_counter()-t
i_by_second={}
for i,ts in enumerate(original):
    if m["core_start_ns"]<=ts<m["core_end_ns"]:
        i_by_second.setdefault(ts//NS,i)
selected=sorted(set(i_by_second.values())|set(a.extra))
assert selected and min(selected)>=0 and max(selected)<n
pattern=str(a.out/"tmp-%05d.png")
vf="select='"+ "+".join(f"eq(n,{i})" for i in selected)+"'"
sp.run(["ffmpeg","-v","error","-nostdin","-i",str(a.media),"-vf",vf,"-fps_mode","passthrough",
  "-threads:v","1",pattern],check=True)
ev=[]
for j,i in enumerate(selected,1):
    dst=a.out/f"frame-{i}.png"
    (a.out/f"tmp-{j:05}.png").rename(dst)
    ev.append(dict(id=f"f-{i}",frame=i,vod_ns=original[i],clip_pts=ticks[i],asset=dst.name,asset_sha256=sha(dst)))
(a.out/"evidence.json").write_text(obj(ev))
(a.out/"anchors.json").write_text(obj(i_by_second))
(a.out/"benchmark.json").write_text(obj(dict(decoded_frames=n,decode_scan_s=round(scan,3),
  semantic_review_s=None,wall_s=round(perf_counter()-t,3),accuracy="not_measured",
  measurement_notes="Measured probe, native decode, ROI score and PNG extraction only; interactive semantic review not timed.")))
print(a.out, n,len(ev))
