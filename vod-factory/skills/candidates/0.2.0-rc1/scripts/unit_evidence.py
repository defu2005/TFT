#!/usr/bin/env python3
"""Extract manually anchored unit/item/badge crops and descriptive geometry/color measurements."""
import argparse
import json
import math
import re
import statistics
import time
from collections import defaultdict
from pathlib import Path
import cv2
import numpy as np
from vod_scan import probe, frames, newdir, write_json, crop


def checked_box(b,w,h):
    if not isinstance(b,list) or len(b)!=4 or any(type(x) is not int for x in b): raise ValueError('Pixel box must be four integers')
    x0,y0,x1,y1=b
    if not (0<=x0<x1<=w and 0<=y0<y1<=h):raise ValueError(f'Out of bounds box {b}')
    return b


def describe(a,s,w,h):
    body=checked_box(s['body_box_px'],w,h); x0,y0,x1,y1=body
    raw=crop(a,body); result={'width_px':x1-x0,'height_px':y1-y0,'box_area_px2':(x1-x0)*(y1-y0)}
    scale=s.get('local_hex_width_px')
    if scale is not None:
        if type(scale) not in (int,float) or not math.isfinite(scale) or scale<=0:raise ValueError('Bad local scale')
        result.update({'local_hex_width_px':scale,'normalized_height':(y1-y0)/scale,'normalized_width':(x1-x0)/scale,'normalized_box_area':(x1-x0)*(y1-y0)/(scale*scale)})
    poly=s.get('body_polygon_px')
    if poly is not None:
        if not isinstance(poly,list) or len(poly)<3 or any(not isinstance(p,list) or len(p)!=2 or any(type(v) is not int for v in p) or not (x0<=p[0]<x1 and y0<=p[1]<y1) for p in poly):raise ValueError('Polygon must lie inside body box')
        pts=np.array(poly,dtype=np.int32)-[x0,y0]; mask=np.zeros(raw.shape[:2],dtype=np.uint8);cv2.fillPoly(mask,[pts.astype(np.int32)],255)
        hsv=cv2.cvtColor(raw,cv2.COLOR_BGR2HSV)[mask>0];
        if not len(hsv):raise ValueError('Empty body mask')
        saturated=hsv[(hsv[:,1]>=48)&(hsv[:,2]>=32)]
        hist=np.histogram(saturated[:,0],bins=18,range=(0,180))[0] if len(saturated) else np.zeros(18,dtype=int)
        result.update({'mask_area_px2':len(hsv),'saturated_fraction':len(saturated)/len(hsv),'median_saturation':float(np.median(hsv[:,1])), 'median_value':float(np.median(hsv[:,2])), 'hue_hist_18bins':(hist/max(1,len(saturated))).tolist()})
        if scale is not None:result['normalized_mask_area']=len(hsv)/(scale*scale)
    return result


def run(video,annotation,out_path):
    start=time.perf_counter();meta,stamps=probe(video);w,h=meta['width'],meta['height']
    data=json.loads(Path(annotation).read_text());samples=data['samples']; expected=data.get('source_sha256')
    if expected and expected!=meta['sha256']:raise ValueError('Source hash mismatch')
    if not samples:raise ValueError('No samples')
    by_frame=defaultdict(list);ids=set()
    for s in samples:
        i=s['frame_index'];sid=s['id'];
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',sid) or sid in ids:raise ValueError(f'Unsafe or duplicate ID: {sid}')
        if type(i) is not int or not 0<=i<meta['frame_count']:raise ValueError('Bad frame index')
        for k in ('body_box_px','badge_box_px','items_box_px','context_box_px'):
            if k in s:checked_box(s[k],w,h)
        if 'known_star' in s and (type(s['known_star']) is not int or s['known_star']<1 or not s.get('star_anchor_note')):raise ValueError('Known tier requires independent anchor note')
        ids.add(sid);by_frame[i].append(s)
    out=newdir(out_path);records=[];thumbs=[]
    for i,a in frames(video,meta,stop=max(by_frame)):
        for s in by_frame.get(i,[]):
            rec={**stamps[i],'sample':s,'metrics':describe(a,s,w,h),'crops':{}};sid=s['id']
            for k in ('body','badge','items','context'):
                box=s.get(k+'_box_px')
                if box is None:continue
                file=f'{sid}-{k}.png'
                if not cv2.imwrite(str(out/file),crop(a,box)):raise RuntimeError('Crop write failed')
                rec['crops'][k]={'image':file,'box_px':box}
            # Contact sheet is for visual navigation; raw PNGs retain exact pixels.
            canvas=np.zeros((258,440,3),np.uint8)
            cv2.putText(canvas,f'{sid[:25]} f{i} {stamps[i]["clip_us"]/1e6:.6f}s',(6,19),cv2.FONT_HERSHEY_SIMPLEX,.48,(255,255,255),1,cv2.LINE_AA)
            for k,x,y,ww,hh in [('body',4,28,210,224),('badge',220,28,216,90),('items',220,136,216,116)]:
                box=s.get(k+'_box_px')
                if box is None:continue
                im=crop(a,box);factor=min(ww/im.shape[1],(hh-18)/im.shape[0]);im=cv2.resize(im,(max(1,int(im.shape[1]*factor)),max(1,int(im.shape[0]*factor))),interpolation=cv2.INTER_NEAREST)
                cv2.putText(canvas,k,(x,y+13),cv2.FONT_HERSHEY_SIMPLEX,.42,(200,200,200),1,cv2.LINE_AA);canvas[y+18:y+18+im.shape[0],x:x+im.shape[1]]=im
            thumbs.append(canvas);records.append(rec)
    if len(records)!=len(samples):raise RuntimeError('Missing sample records')
    for p in range(0,len(thumbs),12):
        batch=thumbs[p:p+12];canvas=np.zeros((258*math.ceil(len(batch)/2),880,3),np.uint8)
        for j,im in enumerate(batch):canvas[(j//2)*258:(j//2+1)*258,(j%2)*440:(j%2+1)*440]=im
        if not cv2.imwrite(str(out/f'sheet_{p//12:03d}.png'),canvas):raise RuntimeError('Sheet write failed')
    groups=defaultdict(list)
    for r in records:
        s=r['sample'];group=s.get('group')
        if group:groups[(group,s.get('known_star'))].append(r)
    summaries=[]
    for (group,star),rs in groups.items():
        stats={}
        for key in ['normalized_height','normalized_width','normalized_mask_area','median_saturation','median_value']:
            vs=[r['metrics'][key] for r in rs if key in r['metrics']]
            if vs:stats[key]={'n':len(vs),'min':min(vs),'median':statistics.median(vs),'max':max(vs)}
        summaries.append({'group':group,'known_star':star,'sample_count':len(rs),'metrics':stats})
    result={'source':meta,'samples':records,'groups':summaries,'wall_seconds':round(time.perf_counter()-start,6),'semantic_status':'unreviewed','warning':'Manual annotations and descriptive measurements only. No champion, item, star or cast classifier. Compare compatible same-champion views and verify independent anchors.'}
    write_json(out/'measurements.json',result);print(f'Extracted {len(records)} samples; no semantic labels assigned.')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('video');p.add_argument('annotation');p.add_argument('--out',required=True);a=p.parse_args();run(a.video,a.annotation,a.out)
if __name__=='__main__':main()
