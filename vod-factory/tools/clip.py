#!/usr/bin/env python3
"""Cut owned half-open windows and verify all original decoded pixels and PTS."""
import argparse
from bisect import bisect_left
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess as sp
import time
from factory import HEX, ident, obj, source_id

NS=10**9

def ns(s):
    x=Fraction(s)*NS
    if x.denominator!=1: raise ValueError("timestamp needs integer nanoseconds")
    return int(x)

def probe(path):
    d=json.loads(sp.check_output(["ffprobe","-v","error","-select_streams","v:0",
        "-show_streams","-show_frames","-show_entries",
        "stream=width,height,pix_fmt,time_base,avg_frame_rate:frame=best_effort_timestamp",
        "-of","json",str(path)]))
    stream=d["streams"][0]
    ticks=[int(f["best_effort_timestamp"]) for f in d["frames"]]
    if not ticks or any(x>=y for x,y in zip(ticks,ticks[1:])): raise ValueError("frames need strictly increasing PTS")
    return stream,ticks,Fraction(stream["time_base"])

def hashes(media, trim=None):
    cmd=["ffmpeg","-v","error","-nostdin","-i",str(media),"-map","0:v:0"]
    if trim: cmd+=["-vf",f"trim=start_frame={trim[0]}:end_frame={trim[1]}"]
    raw=sp.check_output(cmd+["-fps_mode","passthrough","-threads:v","1","-f","framehash","-hash","sha256","-"],text=True)
    return [x.rsplit(",",1)[1].strip() for x in raw.splitlines() if x and not x.startswith("#")]

def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path); p.add_argument("source")
    p.add_argument("source_origin_s",type=ns,help="VOD time corresponding to input stream PTS=0")
    p.add_argument("start_s",type=ns); p.add_argument("end_s",type=ns)
    p.add_argument("out",type=Path); p.add_argument("--core-seconds",type=int,default=180)
    p.add_argument("--first-job",type=int,default=0); p.add_argument("--anchor-note",required=True)
    a=p.parse_args()
    assert source_id(*a.source.split("/"))==a.source
    if not(0<=a.start_s<a.end_s and 1<=a.core_seconds<=180 and a.first_job>=0): p.error("invalid interval")
    st,ticks,tb=probe(a.input)
    n,d=tb.numerator,tb.denominator
    ordered=[a.source_origin_s+round(x*tb*NS) for x in ticks]
    delta=ordered[-1]-ordered[-2] if len(ordered)>1 else 1
    if a.start_s < ordered[0] or a.end_s>ordered[-1]+delta:
        p.error("requested core not covered by recording")
    a.out.mkdir(parents=True,exist_ok=False)
    asset_sha=sha(a.input)
    step=a.core_seconds*NS
    for idx,s in enumerate(range(a.start_s,a.end_s,step),a.first_job):
        t=time.perf_counter()
        e=min(s+step,a.end_s)
        lo=max(ordered[0],s-3*NS)
        hi=min(ordered[-1]+delta,e+3*NS)
        j,k=bisect_left(ordered,lo),bisect_left(ordered,hi)
        key=ident(f"{a.source.replace('/','-').lower()}-{hashlib.sha256(a.source.encode()).hexdigest()[:10]}-{idx:04d}")
        out=a.out/(key+".mp4")
        # Lossless H.264 (video only) at input pixel format; no FPS conversion. Explicit
        # track timescale permits exact source PTS deltas for integer time bases.
        if st["pix_fmt"] not in {"yuv420p","yuv422p","yuv444p","yuv420p10le","yuv422p10le","yuv444p10le"}:
            raise ValueError("pixel format not supported by lossless pilot cutter")
        sp.run(["ffmpeg","-v","error","-nostdin","-n","-i",str(a.input),"-map","0:v:0","-an",
                "-vf",f"trim=start_frame={j}:end_frame={k},setpts=PTS-STARTPTS",
                "-c:v","libx264","-preset","ultrafast","-qp","0","-pix_fmt",st["pix_fmt"],"-threads:v","4",
                "-fps_mode","passthrough","-enc_time_base",f"{n}:{d}","-video_track_timescale",str(d),"-use_editlist","0",str(out)],check=True)
        ost,oticks,otb=probe(out)
        if [x*otb for x in oticks] != [(x-ticks[j])*tb for x in ticks[j:k]]:
            raise ValueError("PTS diverged after export")
        if any(st[key_]!=ost[key_] for key_ in ("width","height","pix_fmt")):
            raise ValueError("pixel geometry or format changed")
        if hashes(a.input,(j,k))!=hashes(out):
            raise ValueError("decoded pixels differ from original")
        map_data=dict(job_id=key,source_id=a.source,source_recording=a.input.name,source_media_sha256=asset_sha,
            media_sha256=sha(out),media_locator={"kind":"local_or_owner_share","filename":out.name},audio_included=False,
            source_origin_ns=a.source_origin_s,source_anchor_note=a.anchor_note,source_time_base=[n,d],source_pts_ticks=ticks[j:k],
            source_frame_index_start=j,clip_time_base=[otb.numerator,otb.denominator],
            clip_start_ns=lo,clip_end_ns=hi,first_frame_vod_ns=ordered[j],core_start_ns=s,core_end_ns=e,
            frames=k-j,width=st["width"],height=st["height"],source_avg_fps=st["avg_frame_rate"],clip_avg_fps=ost["avg_frame_rate"],
            exact_pts_and_pixels_verified=True,export_and_verify_wall_s=round(time.perf_counter()-t,3))
        (a.out/(key+".json")).write_text(obj(map_data),encoding="utf8")
        print(key,k-j,lo,s,e,hi,flush=True)
if __name__=="__main__": main()
