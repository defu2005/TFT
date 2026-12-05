#!/usr/bin/env python3
"""Validate TFT VOD output structure and evidence provenance, not visual semantics."""
import argparse
import collections
import json
import math
import re
import struct
from pathlib import Path

STATES = ('observed','inferred','occluded','ambiguous','unreviewed','not_applicable','conflict')


def require(ok, msg):
    if not ok: raise ValueError(msg)


def int_ge(v,n=0):return type(v) is int and v>=n


def text(v):return isinstance(v,str) and bool(v.strip())


def validate(report_path, root):
    root=Path(root).resolve()
    def resolve(p):
        require(text(p) and not Path(p).is_absolute(),f'Not a relative run path: {p}')
        result=(root/p).resolve();require(result.is_relative_to(root) and result.is_file(),f'Missing or unsafe path: {p}');return result
    def read(p):return json.loads(resolve(p).read_text(encoding='utf-8'))
    def rows(p):
        with resolve(p).open(encoding='utf-8') as f:
            for j,line in enumerate(f,1):
                if line.strip():
                    r=json.loads(line);require(isinstance(r,dict),f'{p}:{j}: Expected object');yield r
    r=json.loads(Path(report_path).read_text(encoding='utf-8'));require(r.get('schema_version')=='tft.vod.vision.v1','Invalid schema version')
    source=read(r['source']);scan_status=read(r['scan_status']);scope=r['scope'];n=source['frame_count']
    require(int_ge(n,1) and int_ge(source['width'],1) and int_ge(source['height'],1),'Invalid source dimensions/count')
    require(bool(re.fullmatch('[a-f0-9]{64}',source.get('sha256',''))),'Missing/invalid source hash')
    require(scope['source_frame_count']==n,'Source count mismatch')
    require(scope['timeline_mode'] in ('per_frame','sampled','events_only'),'Invalid timeline mode')
    require(text(scope['review_method']) and text(scope['semantic_review_scope']),'Missing review scope')
    fields=scope['requested_fields'];require(isinstance(fields,list) and all(text(x) for x in fields) and len(fields)==len(set(fields)),'Bad requested fields')
    ts=[];prev=None
    for s in rows(r['scan']):
        i=s['frame_index'];t=s['clip_us'];pts=s['source_pts_us'];require(int_ge(i) and i==len(ts) and int_ge(t),f'Noncontiguous scan: {i}')
        require(type(pts) is int and pts-source['first_pts_us']==t,f'PTS mismatch at {i}')
        require(prev is None or t>=prev,'Nonmonotonic timestamp');ts.append(t);prev=t
    decoded=scope['decoded_frames'];require(int_ge(decoded) and len(ts)==decoded==scan_status['decoded_frames'] and decoded<=n,'Decoded count mismatch')
    if scan_status.get('complete') is True:require(decoded==n,'Complete scan count mismatch')
    if scope['timeline_mode']=='per_frame':require(scan_status.get('complete') is True,'Per-frame report requires complete scan')
    def frame(i,t=None):
        require(int_ge(i) and i<len(ts),f'Frame out of scanned range: {i}')
        if t is not None:require(type(t) is int and t==ts[i],f'Timestamp mismatch for frame {i}: {t} != {ts[i]}')
    eindex=read(r['evidence']);require(isinstance(eindex,list),'Evidence index must be an array');eids={}
    for e in eindex:
        eid=e['id'];require(text(eid) and eid not in eids,f'Duplicate/bad evidence id: {eid}');frame(e['frame_index'],e['clip_us']);b=e['crop_box_px'];require(isinstance(b,list) and len(b)==4 and all(type(x) is int for x in b),'Invalid crop box');x0,y0,x1,y1=b;require(0<=x0<x1<=source['width'] and 0<=y0<y1<=source['height'],'Crop out of source bounds')
        p=resolve(e['image']);
        with p.open('rb') as f:header=f.read(24)
        require(len(header)==24 and header[:8]==b'\x89PNG\r\n\x1a\n' and header[12:16]==b'IHDR',f'Expected raw PNG evidence: {p}')
        require(struct.unpack('>II',header[16:24])==(x1-x0,y1-y0),f'Raw crop dimensions mismatch: {p}')
        eids[eid]=e
    def refs(v,needed=False):
        require(isinstance(v,list) and all(text(x) and x in eids for x in v) and len(v)==len(set(v)),'Invalid evidence references')
        require(not needed or v,'Missing evidence for observed/inferred claim')
    tally=collections.defaultdict(collections.Counter);last=-1;row_count=0;obs_count=0
    for row in rows(r['timeline']):
        i=row['frame_index'];frame(i,row['clip_us']);require(i>last,'Timeline must be unique and ordered');last=i;row_count+=1
        require(text(row.get('view')) and 'owner_id' in row,'Missing view/owner')
        require(isinstance(row['observations'],list),'Invalid observations');seen=set()
        for o in row['observations']:
            key=o['field'];st=o['status'];require(text(key) and key not in seen and st in STATES,'Bad or duplicate observation');seen.add(key);require('value' in o,'Missing value');v=o['value']
            refs(o.get('evidence',[]),st in ('observed','inferred'))
            if st=='observed':
                require(v is not None,'Observed null is not a direct value');require(any(eids[x]['frame_index']==i for x in o['evidence']),'Observed value needs evidence from its exact frame')
            elif st=='inferred':require(v is not None and text(o.get('reason')),'Inference needs value and reason')
            else:require(v is None and text(o.get('reason')),f'{st} must have null value and reason')
            tally[key][st]+=1;obs_count+=1
        require(set(fields)<=seen,f'Missing requested fields at frame {i}')
    if scope['timeline_mode']=='per_frame':require(row_count==decoded,'Per-frame timeline is incomplete')
    if scope['timeline_mode']=='events_only':require(row_count==0,'events_only must not claim a timeline')
    ev_ids=set();events=0
    for ev in rows(r['events']):
        eid=ev['event_id'];require(text(eid) and eid not in ev_ids,'Duplicate event ID');ev_ids.add(eid);require(text(ev['type']) and ev['status'] in ('observed','inferred','ambiguous'),'Invalid event type/status');a,b=ev['onset_frame'],ev['end_frame'];frame(a,ev['clip_us']);frame(b);require(a<=b,'Reversed event interval');settled=ev.get('settled_frame');
        if settled is not None:frame(settled);require(settled>=b,'Settled frame before event end')
        require('owner_id' in ev and isinstance(ev.get('details'),dict) and text(ev.get('reason')),'Missing event owner, details or reason');refs(ev.get('evidence',[]),ev['status'] in ('observed','inferred'));events+=1
    seen_cov=set()
    for c in r['coverage']:
        field,pop=c['field'],c['population'];require(text(field) and text(pop) and (field,pop) not in seen_cov,'Bad coverage key');seen_cov.add((field,pop));require(int_ge(c['total']) and all(int_ge(c.get(x)) for x in STATES),'Invalid coverage counts');require(sum(c[x] for x in STATES)==c['total'],'Coverage arithmetic mismatch')
        if pop=='timeline_rows':require(all(tally[field][x]==c[x] for x in STATES),f'Coverage mismatch to actual timeline: {field}')
        if pop=='all_native_frames':require(scope['timeline_mode']=='per_frame' and c['total']==n and all(tally[field][x]==c[x] for x in STATES),f'All-native coverage mismatch: {field}')
    require(isinstance(r['limitations'],list) and r['limitations'] and all(text(x) for x in r['limitations']),'Missing limitations')
    require(isinstance(r['benchmark'],dict),'Invalid benchmark')
    for key,v in r['benchmark'].items():
        if key.endswith('_seconds') and v is not None:require(type(v) in (int,float) and math.isfinite(v) and v>=0,'Invalid measured seconds')
    for key in ('field_accuracy','event_accuracy'):
        if r.get(key) is not None:require(isinstance(r[key],dict) and text(r[key].get('ground_truth')) and text(r[key].get('protocol')),f'{key} requires independent ground truth and protocol')
    return {'valid':True,'decoded_frames':decoded,'timeline_rows':row_count,'observations':obs_count,'events':events,'evidence_count':len(eids),'warning':'Structural consistency only, not semantic accuracy or provenance of labels.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('report');p.add_argument('--root',required=True);a=p.parse_args();print(json.dumps(validate(a.report,a.root),indent=2))
if __name__=='__main__':main()
