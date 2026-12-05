#!/usr/bin/env python3
"""Chunked native-frame pixel pass with exact integer PTS and resumable verified batches."""
import argparse, hashlib, json, re, subprocess as sp, tempfile, time
from fractions import Fraction
from pathlib import Path
import numpy as np

def json_bytes(o): return (json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(p,b):
    with tempfile.NamedTemporaryFile(dir=p.parent,prefix=".pending-",delete=False) as f:
        tmp=Path(f.name);f.write(b)
    tmp.replace(p)
def probe(p):
    q=json.loads(sp.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_streams','-show_frames',
       '-show_entries','stream=width,height,time_base:frame=best_effort_timestamp','-of','json',str(p)]))
    s=q['streams'][0];pts=[int(r['best_effort_timestamp']) for r in q['frames']]
    if not pts or any(x>=y for x,y in zip(pts,pts[1:])):raise ValueError('nonmonotonic or empty timestamps')
    return s['width'],s['height'],Fraction(s['time_base']),pts
def rois(p,w,h):
    raw=json.loads(p.read_text())
    values=raw.get('regions',raw.get('rois',raw))
    out={}
    for k,v in values.items():
        if isinstance(v,dict):
            if 'box' in v:
                x1,y1,x2,y2=v['box'];v=[x1,y1,x2-x1,y2-y1]
            else:v=v.get('bbox')
        if isinstance(v,list) and len(v)==4 and all(type(x) in (int,float) for x in v):
            x,y,ww,hh=v
            if min(x,y)<0 or min(ww,hh)<=0 or x+ww>1.000000001 or y+hh>1.000000001:raise ValueError('ROI box outside 0–1')
            x0,y0,x1,y1=round(x*w),round(y*h),round((x+ww)*w),round((y+hh)*h)
            if x0>=x1 or y0>=y1:raise ValueError('Empty pixel ROI')
            out[k]=(slice(y0,y1,4),slice(x0,x1,4))
    if not out: raise ValueError('No ROIs configured')
    return out
def run_batch(p,w,h,pts,time_base,boxes,start,end,manifest):
    # One look-back frame provides continuity; only [start,end) is written.
    back=max(0,start-1)
    args=['ffmpeg','-hide_banner','-nostdin','-loglevel','info','-xerror','-copyts','-noautorotate','-i',str(p),
          '-map','0:v:0','-an','-sn','-dn','-vf',f'trim=start_frame={back}:end_frame={end},showinfo,format=gray',
          '-c:v','rawvideo','-threads:v','1','-fps_mode','passthrough','-frames:v',str(end-back),'-f','rawvideo','pipe:1']
    lines=[];prev={}
    with tempfile.TemporaryFile() as err:
        proc=sp.Popen(args,stdout=sp.PIPE,stderr=err)
        try:
            for i in range(back,end):
                pixels=proc.stdout.read(w*h)
                if len(pixels)!=w*h:raise ValueError(f'Raw frame missing: {i}')
                array=np.frombuffer(pixels,np.uint8).reshape(h,w)
                samples={k:array[b].astype(np.int16) for k,b in boxes.items()}
                diffs={k:round(float(np.abs(v-prev.get(k,v)).mean()),4) for k,v in samples.items()}
                prev=samples
                if i<start:continue
                row={'frame':i,'clip_pts_tick':pts[i],'roi_diff':diffs}
                if manifest:
                    n,d=manifest['source_time_base']
                    tick=manifest['source_pts_ticks'][i]
                    row['source_pts_tick']=tick
                    row['vod_ns']=manifest['source_origin_ns']+round(Fraction(tick*n*10**9,d))
                lines.append(json_bytes(row))
            if proc.stdout.read(1) or proc.wait()!=0:raise ValueError('Unclean decoder exit')
            err.seek(0);log=err.read().decode(errors='replace')
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
            proc.stdout.close()
    observed=[int(x) for x in re.findall(r'\bn:\s*\d+\s+pts:\s*(-?\d+)',log)]
    bases=[Fraction(x) for x in re.findall(r'config in time_base:\s*(\d+/\d+)',log)]
    if not bases or any(b!=time_base for b in bases) or observed!=pts[back:end]:
        raise ValueError('FFmpeg showinfo does not match ffprobe PTS for this batch')
    return b''.join(lines)
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('media',type=Path);ap.add_argument('--roi',type=Path,required=True);ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--manifest',type=Path);ap.add_argument('--batch',type=int,default=600);ap.add_argument('--max-new-batches',type=int)
    a=ap.parse_args()
    if not 1<=a.batch<=1800 or (a.max_new_batches is not None and a.max_new_batches<1):ap.error('invalid batch limit')
    t=time.perf_counter()
    w,h,tb,pts=probe(a.media); media_hash=digest(a.media); m=json.loads(a.manifest.read_text()) if a.manifest else None
    if m:
        if media_hash!=m['media_sha256'] or (w,h,len(pts))!=(m['width'],m['height'],m['frames']):raise ValueError('media does not match manifest')
        mt=Fraction(*m['source_time_base']);ticks=m['source_pts_ticks']
        if len(ticks)!=len(pts) or any((a1-pts[0])*tb!=(b-ticks[0])*mt for a1,b in zip(pts,ticks)):raise ValueError('manifest PTS mismatch')
    boxes=rois(a.roi,w,h);a.out.mkdir(exist_ok=True,parents=True)
    cp=a.out/'checkpoint.json'
    meta=dict(scanner='resume-scan.1',media_sha256=media_hash,roi_sha256=digest(a.roi),manifest_sha256=digest(a.manifest) if a.manifest else None,
              frames_expected=len(pts),width=w,height=h,clip_time_base=[tb.numerator,tb.denominator],batch=a.batch)
    ck=json.loads(cp.read_text()) if cp.exists() else dict(config=meta,batches=[])
    if ck['config']!=meta:raise ValueError('checkpoint inputs changed; use a new output directory')
    cursor=0
    for rec in ck['batches']:
        s,e=rec['start'],rec['end']
        if s!=cursor or e!=min(s+a.batch,len(pts)):raise ValueError('non-contiguous checkpoint')
        f=a.out/f'batch-{s:06d}-{e:06d}.jsonl'
        if not f.exists() or digest(f)!=rec['sha256']:raise ValueError('checkpoint output missing or changed')
        cursor=e
    initial=cursor;done=0
    while cursor<len(pts) and (a.max_new_batches is None or done<a.max_new_batches):
        s,e=cursor,min(cursor+a.batch,len(pts))
        b=run_batch(a.media,w,h,pts,tb,boxes,s,e,m)
        f=a.out/f'batch-{s:06d}-{e:06d}.jsonl'
        save(f,b)
        ck['batches'].append(dict(start=s,end=e,sha256=hashlib.sha256(b).hexdigest()))
        save(cp,json_bytes(ck))
        cursor=e;done+=1
    status=dict(native_frames_verified=cursor,expected_frames=len(pts),reused_verified_frames=initial,new_batches=done,
                semantic_frames_verified=0,semantic_status="not_run_by_scanner",scan_status="complete" if cursor==len(pts) else "partial",
                elapsed_s=round(time.perf_counter()-t,6))
    save(a.out/'scan-status.json',json_bytes(status))
    print(json.dumps(status))
if __name__=='__main__':main()
