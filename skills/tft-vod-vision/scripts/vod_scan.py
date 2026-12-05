#!/usr/bin/env python3
"""Native-frame video scanner. Pixel proposals only; no OCR or semantic labels."""
import argparse
import hashlib
import json
import math
import shutil
import subprocess
import tempfile
import time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import cv2
import numpy as np


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def us(x):
    return int((Decimal(str(x)) * 1000000).to_integral_value(rounding=ROUND_HALF_UP))


def probe(path):
    start = time.perf_counter()
    if not all(shutil.which(x) for x in ('ffmpeg', 'ffprobe')):
        raise RuntimeError('ffmpeg and ffprobe required on PATH')
    cmd = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_streams', '-show_format', '-show_frames', '-show_entries', 'stream=index,width,height,r_frame_rate,avg_frame_rate,time_base,nb_frames,duration:format=duration:frame=best_effort_timestamp_time,pts_time,duration_time,pkt_duration_time,width,height', '-of', 'json', str(path)]
    data = json.loads(subprocess.check_output(cmd))
    stream = data['streams'][0]
    w, h = stream['width'], stream['height']
    stamps = []
    for f in data.get('frames', []):
        if (f.get('width', w), f.get('height', h)) != (w, h):
            raise RuntimeError('Variable decoded dimensions; split/recalibrate source preserving PTS')
        p = f.get('best_effort_timestamp_time', f.get('pts_time'))
        if p is None or p == 'N/A':
            raise RuntimeError('Missing PTS; no fabricated index/FPS timestamps')
        stamp = us(p)
        if stamps and stamp < stamps[-1]['source_pts_us']:
            raise RuntimeError('Nonmonotonic presentation timestamps')
        d = f.get('duration_time', f.get('pkt_duration_time'))
        stamps.append({'frame_index': len(stamps), 'source_pts_us': stamp,
                       'clip_us': stamp - (stamps[0]['source_pts_us'] if stamps else stamp),
                       'duration_us': us(d) if d not in (None, 'N/A') else None})
    if not stamps:
        raise RuntimeError('No decodable video frames')
    for i in range(len(stamps) - 1):
        stamps[i]['next_clip_us'] = stamps[i+1]['clip_us']
    last = stamps[-1]
    last['next_clip_us'] = last['clip_us'] + last['duration_us'] if last['duration_us'] else None
    meta = {'filename': Path(path).name, 'sha256': sha256(path), 'bytes': Path(path).stat().st_size,
            'stream_index': stream['index'], 'width': w, 'height': h,
            'nominal_fps': stream.get('r_frame_rate'), 'average_fps': stream.get('avg_frame_rate'),
            'time_base': stream.get('time_base'), 'container_duration_s': data.get('format', {}).get('duration'),
            'frame_count': len(stamps), 'first_pts_us': stamps[0]['source_pts_us'],
            'last_clip_us': last['clip_us'], 'video_end_clip_us': last['next_clip_us'],
            'duplicate_pts_count': sum(a['source_pts_us']==b['source_pts_us'] for a,b in zip(stamps, stamps[1:])),
            'timestamp_basis': 'ffprobe best_effort_timestamp_time (or explicit pts_time), rounded to microseconds; clip time relative to first decoded PTS',
            'probe_seconds': round(time.perf_counter()-start, 6)}
    return meta, stamps


def frames(path, meta, stop=None):
    w, h = meta['width'], meta['height']
    size = w*h*3
    cmd = ['ffmpeg','-v','error','-xerror','-nostdin','-noautorotate','-i',str(path),'-map','0:v:0',
           '-an','-sn','-dn','-vsync','0','-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    err = tempfile.TemporaryFile()
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err)
    except BaseException:
        err.close()
        raise
    count = 0
    reached_stop = False
    try:
        while True:
            b = proc.stdout.read(size)
            if not b:
                break
            if len(b) != size:
                raise RuntimeError('Truncated raw frame')
            if count >= meta['frame_count']:
                raise RuntimeError('Decoded more frames than ffprobe timestamps')
            yield count, np.frombuffer(b, np.uint8).reshape(h, w, 3)
            count += 1
            if stop is not None and count > stop:
                reached_stop = True
                break
        if reached_stop and count < meta['frame_count']:
            proc.terminate()
            proc.stdout.close()
            proc.wait()
        else:
            if reached_stop and proc.stdout.read(1):
                raise RuntimeError('Decoded more frames than ffprobe timestamps')
            if proc.wait() != 0 or count != meta['frame_count']:
                err.seek(0)
                raise RuntimeError(f'Decode/count mismatch: {count} vs {meta["frame_count"]}; {err.read().decode(errors="replace")}')
    finally:
        if proc.stdout and not proc.stdout.closed:
            proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        err.close()


def pixel_box(box, w, h):
    if not isinstance(box, list) or len(box)!=4 or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in box):
        raise ValueError('ROI box must have four finite normalized values')
    x0,y0,x1,y1 = box
    if not (0<=x0<x1<=1 and 0<=y0<y1<=1):
        raise ValueError(f'Bad ROI: {box}')
    return (math.floor(x0*w), math.floor(y0*h), math.ceil(x1*w), math.ceil(y1*h))


def regions(cfg, meta):
    data = json.loads(Path(cfg).read_text())['regions'] if cfg else {'full': {'box':[0,0,1,1]}}
    if not data:
        raise ValueError('No regions')
    result = {}
    for name, r in data.items():
        b = pixel_box(r['box'],meta['width'],meta['height'])
        m,f,p = float(r.get('mean_threshold',1.5)), float(r.get('fraction_threshold',.015)),int(r.get('pixel_threshold',12))
        if not (0<=m<=255 and 0<=f<=1 and 1<=p<=255):
            raise ValueError(f'Invalid thresholds for {name}')
        result[name] = {'box_px':b,'mean_threshold':m,'fraction_threshold':f,'pixel_threshold':p}
    return result


def crop(a, b):
    x0,y0,x1,y1=b
    return a[y0:y1,x0:x1]


def newdir(p):
    p = Path(p)
    if p.exists() and any(p.iterdir()):
        raise ValueError(f'Output directory is not empty: {p}')
    p.mkdir(parents=True, exist_ok=True)
    return p


def scan(args):
    start = time.perf_counter()
    meta, stamps = probe(args.video)
    out = newdir(args.out)
    rois = regions(args.roi_config,meta)
    meta['regions'] = rois
    write_json(out/'source.json', meta)
    write_json(out/'scan_status.json', {'complete':False,'warning':'Partial scan; validate count before using'})
    interval = us(args.anchor_seconds)
    if interval <= 0: raise ValueError('Anchor interval must be positive')
    t0 = time.perf_counter()
    prev = None
    anchors, candidates = [], []
    next_anchor = 0
    n = 0
    with (out/'frame_scan.jsonl').open('w',encoding='utf-8') as f:
        for i, a in frames(args.video, meta):
            row = dict(stamps[i]); scores = {}; hits = []
            if prev is not None:
                b,g,r = cv2.split(cv2.absdiff(a, prev))
                diff = cv2.max(cv2.max(b,g),r)
                for name,r in rois.items():
                    pix = crop(diff,r['box_px'])
                    m = cv2.mean(pix)[0]
                    frac = cv2.countNonZero(cv2.compare(pix,r['pixel_threshold'],cv2.CMP_GE))/pix.size
                    scores[name] = {'mean_max_channel':round(m,6),'changed_fraction':round(frac,6),'max':int(cv2.minMaxLoc(pix)[1])}
                    if m>=r['mean_threshold'] or frac>=r['fraction_threshold']: hits.append(name)
            anchor = row['clip_us'] >= next_anchor or i==meta['frame_count']-1
            if anchor:
                anchors.append(i)
                next_anchor = (row['clip_us']//interval+1)*interval
            if hits: candidates.append(i)
            row.update({'anchor':anchor,'candidate_regions':hits,'pixel_scores':scores})
            f.write(json.dumps(row,separators=(',',':'))+'\n')
            prev=a; n+=1
    if n != meta['frame_count']: raise RuntimeError('Frame scan incomplete')
    write_json(out/'candidate_index.json',{'anchors':anchors,'candidate_frames':candidates,'semantic_status':'unreviewed'})
    scan_s = time.perf_counter()-t0
    summary = {'complete':True,'decoded_frames':n,'anchor_count':len(anchors),'candidate_frame_count':len(candidates),
               'probe_seconds':meta['probe_seconds'],'decode_scan_seconds':round(scan_s,6),
               'scan_frames_per_second':round(n/scan_s,3),'wall_seconds':round(time.perf_counter()-start,6),
               'semantic_frames_reviewed':None,'warning':'Pixel scan only. Candidate absence does not prove no event.'}
    write_json(out/'scan_status.json', summary)
    print(json.dumps(summary,indent=2))


def indices(spec,n):
    result=set()
    for s in spec.split(','):
        s=s.strip()
        if not s: continue
        if '-' in s:
            a,b=map(int,s.split('-',1))
            if not 0<=a<=b<n: raise ValueError(f'Frame range out of bounds: {s}')
            result.update(range(a,b+1))
        else:
            i=int(s)
            if not 0<=i<n: raise ValueError(f'Frame out of bounds: {s}')
            result.add(i)
    if not result: raise ValueError('No selected frames')
    return sorted(result)


def review(args):
    start=time.perf_counter()
    meta, stamps=probe(args.video)
    if args.expected_sha256 and meta['sha256'] != args.expected_sha256: raise ValueError('Source hash mismatch')
    selected=indices(args.frames,meta['frame_count'])
    if len(selected)>args.max_frames: raise ValueError('Too many selected frames; split review batches or raise --max-frames')
    if not 1<=args.columns<=4 or not 1<=args.rows<=6 or not 1<=args.zoom<=6: raise ValueError('Grid/zoom outside supported range')
    out=newdir(args.out)
    box=pixel_box([float(x) for x in args.crop.split(',')],meta['width'],meta['height']) if args.crop else (0,0,meta['width'],meta['height'])
    wanted=set(selected); batch=[]; page=0; records=[]
    def sheet():
        nonlocal page,batch
        if not batch:return
        cell_h,cell_w=batch[0][0].shape[:2]; pad=28
        rows=math.ceil(len(batch)/args.columns)
        if (cell_h+pad)*rows*cell_w*args.columns>32_000_000: raise ValueError('Sheet too large; reduce rows, columns, zoom or crop')
        canvas=np.zeros(((cell_h+pad)*rows,cell_w*args.columns,3),np.uint8)
        sheetname=f'sheet_{page:03d}.png'
        for k,(img,rec) in enumerate(batch):
            y=(k//args.columns)*(cell_h+pad);x=(k%args.columns)*cell_w
            canvas[y+pad:y+pad+cell_h,x:x+cell_w]=img
            label=f'f{rec["frame_index"]} | {rec["clip_us"]/1e6:.6f}s'
            cv2.putText(canvas,label,(x+3,y+18),cv2.FONT_HERSHEY_SIMPLEX,.48,(255,255,255),1,cv2.LINE_AA)
            rec.update({'sheet':sheetname,'sheet_cell':k});records.append(rec)
        if not cv2.imwrite(str(out/sheetname),canvas):raise RuntimeError('Failed to write contact sheet')
        batch=[];page+=1
    for i,a in frames(args.video,meta,stop=selected[-1]):
        if i not in wanted:continue
        original=crop(a,box).copy()
        rec=dict(stamps[i]); rec['crop_box_px']=list(box)
        filename=f'frame_{i:08d}.png'
        if not cv2.imwrite(str(out/filename),original):raise RuntimeError('Failed to write evidence')
        rec['image']=filename
        im=cv2.resize(original,None,fx=args.zoom,fy=args.zoom,interpolation=cv2.INTER_NEAREST) if args.zoom>1 else original
        batch.append((im,rec))
        if len(batch)==args.columns*args.rows:sheet()
    sheet()
    if len(records)!=len(selected):raise RuntimeError('Missing selected frames')
    write_json(out/'review_manifest.json',{'source':meta,'records':records,'wall_seconds':round(time.perf_counter()-start,6),
        'semantic_status':'unreviewed','crop_note':'PNG preserves raw decoded pixels; sheets use nearest-neighbor zoom, no generated detail.'})
    print(f'Extracted {len(records)} frames to {out}; {page} sheets; semantic labels not assigned.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sp=p.add_subparsers(dest='cmd',required=True)
    a=sp.add_parser('probe');a.add_argument('video');a.add_argument('--out',required=True)
    a=sp.add_parser('scan');a.add_argument('video');a.add_argument('--out',required=True);a.add_argument('--roi-config');a.add_argument('--anchor-seconds',type=float,default=1)
    a=sp.add_parser('review');a.add_argument('video');a.add_argument('--out',required=True);a.add_argument('--frames',required=True,help='0,20,100-110 (inclusive indices)');a.add_argument('--crop',help='x0,y0,x1,y1 normalized');a.add_argument('--zoom',type=int,default=1);a.add_argument('--columns',type=int,default=2);a.add_argument('--rows',type=int,default=3);a.add_argument('--max-frames',type=int,default=240);a.add_argument('--expected-sha256')
    args=p.parse_args()
    if args.cmd=='probe':
        m,t=probe(args.video);write_json(args.out,{'source':m,'frames':t});print(json.dumps(m,indent=2))
    elif args.cmd=='scan':scan(args)
    else:review(args)

if __name__=='__main__':main()
