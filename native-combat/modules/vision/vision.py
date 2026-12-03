"""A02: calibrated, visible-only pixel observations. No game-client access."""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import re
import sys

import cv2
import numpy as np

SCHEMA = 'tft.vision.observation.v1'
BAR_FIELDS = ('hp_bar_fraction', 'mana_bar_fraction', 'shield_bar_fraction')
FIELDS = {'board_slot', 'displayed_damage', 'damage_type', *BAR_FIELDS}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def ints(v, n):
    return isinstance(v, list) and len(v) == n and all(type(x) is int for x in v)


def rgb(v):
    return ints(v, 3) and all(0 <= x <= 255 for x in v)


def positive(v, maximum=4096):
    return type(v) is int and 0 < v <= maximum


def box_ok(b, size):
    return (ints(b, 4) and b[0] >= 0 and b[1] >= 0 and b[2] > 0 and b[3] > 0
            and b[0]+b[2] <= size[0] and b[1]+b[3] <= size[1])


def load_profile(path):
    raw = Path(path).read_bytes(); p = json.loads(raw)
    require(p['schema']=='tft.vision.profile.v1', 'unsupported profile')
    require(p['kind'] in ('synthetic','candidate_video'), 'invalid profile kind')
    require(p['kind']=='synthetic' or isinstance(p['patch'],str) and p['patch'].strip(), 'candidate profile needs patch')
    require(ints(p['size'],2) and all(positive(x) for x in p['size']), 'invalid image size')
    require(ints(p['anchor_size'],2) and all(positive(x,512) and x>=3 for x in p['anchor_size']), 'invalid anchor size')
    require(type(p['tolerance']) is int and 0<=p['tolerance']<=32, 'invalid palette tolerance')
    require(set(p['bars'])==set(BAR_FIELDS), 'all bar profiles required')
    for b in p['bars'].values():
        require(ints(b['offset'],4) and all(abs(x)<=512 for x in b['offset']) and min(b['offset'][2:])>0, 'invalid bar offset')
    require(isinstance(p['popup_colors'],dict) and 0<len(p['popup_colors'])<=8, 'invalid popup palette')
    colors=[p['anchor_rgb'],p['empty_rgb'],*[b['rgb'] for b in p['bars'].values()],*p['popup_colors'].values()]
    require(all(rgb(c) for c in colors), 'invalid RGB')
    for i,a in enumerate(colors):
        for b in colors[:i]:
            require(max(abs(x-y) for x,y in zip(a,b))>2*p['tolerance'], 'overlapping palette')
    for key in ('slot_radius','track_radius','popup_radius'):
        require(positive(p[key],512), 'invalid radius')
    require(box_ok(p['popup_roi'],p['size']), 'invalid popup ROI')
    require(isinstance(p['slots'],list) and 0<len(p['slots'])<=112, 'invalid slots')
    seen=set()
    for s in p['slots']:
        key=(s['col'],s['row']); c=s['center']
        require(all(type(x) is int and 0<=x<=31 for x in key) and key not in seen, 'invalid/duplicate slot')
        require(isinstance(c,list) and len(c)==2 and all(type(x) in (int,float) and math.isfinite(x) and 0<=x<lim for x,lim in zip(c,p['size'])), 'invalid slot center')
        seen.add(key)
    g=p['glyphs']; require(set(g)==set('0123456789'), 'ten glyph templates required')
    h=len(g['0']); w=len(g['0'][0]); require(positive(h,64) and positive(w,64), 'invalid glyph size')
    require(all(len(v)==h and all(isinstance(r,str) and len(r)==w and set(r)<=set('01') for r in v) for v in g.values()), 'invalid glyph grid')
    require(len({tuple(v) for v in g.values()})==10, 'duplicate glyphs')
    require(positive(p['glyph_gap'],16) and positive(p['max_digits'],8), 'invalid glyph gap/digits')
    return p,sha(raw)


def load_manifest(path):
    path=Path(path); raw=path.read_bytes(); d=json.loads(raw)
    require(d['schema']=='tft.combat.frames.v1','unsupported manifest')
    require(isinstance(d['video_sha256'],str) and re.fullmatch('[0-9a-f]{64}',d['video_sha256']) is not None,'invalid video hash')
    size=[d['stream']['width'],d['stream']['height']]
    require(all(positive(x) for x in size),'invalid stream size')
    require(isinstance(d['frames'],list) and 0<len(d['frames'])<=14400,'invalid frame count')
    prev=None; seen=set()
    for i,f in enumerate(d['frames']):
        require(type(f['index']) is int and f['index']==i,'noncontiguous frame indices')
        name=f['file']; require(isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9_.-]+\.png',name) is not None and name not in seen,'unsafe/duplicate frame filename')
        seen.add(name); resolved=(path.parent/name).resolve()
        require(resolved.parent==path.parent.resolve() and resolved.is_file(),'missing/unsafe frame')
        t=f['pts_ms']; require(isinstance(t,str) and len(t)<=64,'PTS must be original decimal string')
        try: value=Decimal(t)
        except InvalidOperation as e: raise ValueError('invalid PTS') from e
        require(value.is_finite() and (prev is None or prev<=value),'nonfinite/nonmonotonic PTS'); prev=value
    return d,sha(raw)


def mask(im,color,tol):
    bgr=np.array(color[::-1],dtype=np.int16)
    return cv2.inRange(im,np.maximum(bgr-tol,0).astype(np.uint8),np.minimum(bgr+tol,255).astype(np.uint8))>0


def components(m):
    n,labels,stats,_=cv2.connectedComponentsWithStats(m.astype(np.uint8),connectivity=8)
    return [(i,tuple(map(int,stats[i,:4]))) for i in range(1,n)],labels


def crop(im,b):
    x,y,w,h=b; return im[y:y+h,x:x+w]


def center(b):
    x,y,w,h=b; return x+w/2,y+h/2


def distance(a,b):
    return math.hypot(a[0]-b[0],a[1]-b[1])


def anchors(im,p):
    m=mask(im,p['anchor_rgb'],p['tolerance']); boxes,_=components(m)
    good=[]; bad=[]
    for _,b in boxes:
        w,h=p['anchor_size']; region=crop(m,b)
        if b[2:]==(w,h) and region[0].all() and region[-1].all() and region[:,0].all() and region[:,-1].all() and not region[1:-1,1:-1].any():
            good.append(b)
        else:
            bad.append(b)
    return sorted(good),sorted(bad)


def bar(im,box,b,p):
    x,y,_,_=box; dx,dy,w,h=b['offset']; bb=(x+dx,y+dy,w,h)
    if not box_ok(list(bb),p['size']): return None,None,'bar_out_of_frame'
    region=crop(im,bb); f=mask(region,b['rgb'],p['tolerance']); e=mask(region,p['empty_rgb'],p['tolerance'])
    if not np.logical_xor(f,e).all(): return None,bb,'unknown_or_occluded_pixels'
    # Only accept columns fully filled or fully empty, contiguous left to right.
    cols=f.all(axis=0); n=int(cols.sum())
    if not np.array_equal(f,np.broadcast_to(cols,f.shape)) or not cols[:n].all() or cols[n:].any():
        return None,bb,'noncontiguous_or_partial_bar'
    return n/w,bb,None


def slot(box,p):
    matches=[s for s in p['slots'] if distance(center(box),s['center'])<=p['slot_radius']]
    if len(matches)!=1: return None,'slot_outside_or_ambiguous'
    s=matches[0]; return {'col':s['col'],'row':s['row']},None


def associate(old,boxes,radius,next_id,prefix,blocked=()):
    """Only unique mutual candidates may preserve identity; never guess crossings.

    Missing or ambiguous tracks are retired. Blocked boxes (unreadable anchors)
    invalidate nearby matches. A fresh ID denotes a new tracklet, not a new unit.
    """
    candidates=[[k for k,b in old.items() if distance(center(b),center(x))<=radius] for x in boxes]
    reverse=Counter(k for ks in candidates for k in ks); result=[]; active={}; used=set()
    for b,ks in zip(boxes,candidates):
        blocked_near=any(distance(center(b),center(x))<=radius for x in blocked)
        if blocked_near or len(ks)>1 or (ks and reverse[ks[0]]!=1):
            result.append((None,'ambiguous_track')); continue
        if ks: k=ks[0]; used.add(k); reason=None
        else: k=f'{prefix}{next_id}'; next_id+=1; reason=None
        active[k]=b; result.append((k,reason))
    return result,active,[(k,b) for k,b in old.items() if k not in used],next_id


def popups(im,p):
    x,y,_,_=p['popup_roi']; roi=crop(im,p['popup_roi'])
    masks={k:mask(roi,v,p['tolerance']) for k,v in p['popup_colors'].items()}
    union=np.logical_or.reduce(list(masks.values())); gap=p['glyph_gap']
    # Horizontal grouping merges touching/nearby glyphs across colors first.
    expanded=cv2.dilate(union.astype(np.uint8),np.ones((1,2*gap+1),np.uint8))>0
    groups,ids=components(expanded); out=[]; g=p['glyphs']; h=len(g['0']); w=len(g['0'][0]); templates={tuple(v):k for k,v in g.items()}
    for i,_ in groups:
        selected=union & (ids==i); yy,xx=np.where(selected)
        if not len(xx): continue
        b=(int(xx.min()),int(yy.min()),int(xx.max()-xx.min()+1),int(yy.max()-yy.min()+1))
        colors=[k for k,m in masks.items() if (m & selected).any()]
        bb=(b[0]+x,b[1]+y,b[2],b[3]); value=None; typ=None; reason='glyph_geometry_or_overlap'
        n,rem=divmod(b[2]+gap,w+gap)
        if len(colors)!=1: reason='mixed_color_or_overlapping_popup'
        elif b[3]==h and rem==0 and 1<=n<=p['max_digits']:
            pixels=crop(selected,b); digits=[]; valid=True
            for j in range(n):
                start=j*(w+gap); tile=pixels[:,start:start+w]
                token=tuple(''.join('1' if z else '0' for z in row) for row in tile)
                if token not in templates or (j<n-1 and pixels[:,start+w:start+w+gap].any()): valid=False; break
                digits.append(templates[token])
            if valid: value=int(''.join(digits)); typ=colors[0]; reason=None
        out.append((bb,value,typ,reason))
    return sorted(out)


def extract(manifest,profile,output):
    """Read frame manifest; emit JSONL + exact crops. Frame PTS is never rounded."""
    d,mhash=load_manifest(manifest); p,phash=load_profile(profile); output=Path(output)
    require([d['stream']['width'],d['stream']['height']]==p['size'],'profile/frame size mismatch')
    require(not output.exists(),'output must not exist'); output.mkdir(parents=True); (output/'crops').mkdir()
    old={}; old_pop={}; old_meta={}; next_unit=1; next_pop=1; rows=[]; gallery=[]; coverage=Counter()
    # An incomplete marker remains until all files are successfully produced.
    (output/'INCOMPLETE').touch()
    with (output/'observations.jsonl').open('w',encoding='utf-8') as log:
        for f in d['frames']:
            raw=(Path(manifest).parent/f['file']).read_bytes(); fh=sha(raw)
            if 'sha256' in f: require(f['sha256']==fh,'frame hash mismatch')
            im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
            require(im is not None and list(im.shape[:2][::-1])==p['size'],'invalid frame image or dimensions')
            def emit(field,value,b,track,reason=None,occluded=False,**extra):
                name=None; crop_hash=None
                if b is not None and box_ok(list(b),p['size']):
                    name=f'crops/{len(rows):08d}.png'; target=output/name
                    require(cv2.imwrite(str(target),crop(im,b)),'cannot write crop'); crop_hash=sha(target.read_bytes())
                row={'schema':SCHEMA,'frame_index':f['index'],'pts_ms':f['pts_ms'],'track_id':track,'field':field,'value':value,
                     'bbox':list(b) if b is not None else None,'confidence':1.0 if value is not None else 0.0,'occluded':occluded,'reason':reason,
                     'source_kind':p['kind'],'patch':p['patch'],'evidence':{'video_sha256':d['video_sha256'],'manifest_sha256':mhash,'profile_sha256':phash,'frame':f['file'],'frame_sha256':fh,'crop':name,'crop_sha256':crop_hash},**extra}
                rows.append(row); log.write(json.dumps(row,allow_nan=False,separators=(',',':'))+'\n')
                coverage[(field,'known' if value is not None else 'unknown')]+=1
                if value is None: gallery.append({'row_index':len(rows)-1,'frame_index':f['index'],'field':field,'reason':reason,'crop':name})
            boxes,bad=anchors(im,p)
            require(len(boxes)+len(bad)<=256,'anchor candidate budget exceeded')
            assn,active,lost,next_unit=associate(old,boxes,p['track_radius'],next_unit,'u',bad)
            slots=[slot(b,p) for b in boxes]
            counts=Counter((v['col'],v['row']) for v,_ in slots if v is not None)
            for b,(k,why),(val,slotwhy) in zip(boxes,assn,slots):
                if val is not None and counts[val['col'],val['row']]>1:
                    val=None; slotwhy='multiple_tracks_same_slot'
                emit('board_slot',None if why else val,b,k,why or slotwhy,False)
                for field in BAR_FIELDS:
                    val,bb,reason=bar(im,b,p['bars'][field],p)
                    emit(field,None if why else val,bb,k,why or reason,bool(reason))
            for b in bad:
                emit('board_slot',None,b,None,'invalid_or_overlapping_anchor',True)
            for k,b in lost:
                emit('board_slot',None,b,k,'track_lost_or_ambiguous',True,track_status='retired_prior_bbox')
                for field in BAR_FIELDS:
                    _,bb,_=bar(im,b,p['bars'][field],p)
                    emit(field,None,bb,k,'track_lost_or_ambiguous',True,track_status='retired_prior_bbox')
            old=active
            pp=popups(im,p); require(len(pp)<=256,'popup candidate budget exceeded')
            pb=[b for b,v,t,r in pp]; pa,active,_,next_pop=associate(old_pop,pb,p['popup_radius'],next_pop,'p')
            meta={}
            for (b,value,typ,why),(k,amb) in zip(pp,pa):
                # If visible text changes or was unknown, never assert continuity.
                if k and k in old_meta and (value is None or old_meta[k][0:2]!=(value,typ)):
                    active.pop(k,None); k=f'p{next_pop}'; next_pop+=1; active[k]=b
                if why or amb: active.pop(k,None); k=None
                first=old_meta[k][2] if k in old_meta else f['pts_ms']
                if k: meta[k]=(value,typ,first)
                extra={'popup_id':k,'first_seen_pts_ms':first if k else None,'event_semantics':'display_sample_not_hit','attribution':'unassigned'}
                emit('displayed_damage',None if amb else value,b,None,why or amb,bool(why),**extra)
                type_why=why or amb
                if p['kind']=='candidate_video' and typ is not None and not type_why:
                    type_why='mechanical_damage_type_unverified'
                emit('damage_type',None if type_why else typ,b,None,type_why,bool(why),display_color_class=typ,**extra)
            old_pop,old_meta=active,meta
    summary={'schema':'tft.vision.coverage.v1','source_kind':p['kind'],'real_validation':'BLOCKED_REAL','frames':len(d['frames']),'observations':len(rows),
             'fields':{f:{s:coverage[f,s] for s in ('known','unknown')} for f in sorted(FIELDS)},'manifest_sha256':mhash,'profile_sha256':phash}
    (output/'coverage.json').write_text(json.dumps(summary,indent=2)+'\n')
    (output/'error-gallery.json').write_text(json.dumps(gallery,indent=2)+'\n'); (output/'INCOMPLETE').unlink()
    return rows


def evaluate(predictions,labels):
    """Exact frame/field/bbox match, independent labels; unknown truth unscored."""
    def key(r):
        require(type(r['frame_index']) is int and r['frame_index']>=0 and r['field'] in FIELDS,'invalid evaluation row')
        b=r['bbox']; require(b is None or ints(b,4),'invalid evaluation bbox')
        return r['frame_index'],r['field'],tuple(b) if b is not None else None
    truth={}; pred={}; duplicate=[]
    for r in labels:
        k=key(r); require(k not in truth,'duplicate independent label'); truth[k]=r
    for r in predictions:
        k=key(r)
        if k in pred: duplicate.append(r)
        else: pred[k]=r
    tp=fp=fn=abstained=unknown=missing=unmatched=0; errors=[]
    for k,t in truth.items():
        r=pred.pop(k,None); v=t['value']
        if v is None:
            unknown+=1
            if r and r['value'] is not None: errors.append({'reason':'prediction_on_unknown_truth','label':t,'prediction':r})
            continue
        if r is None: fn+=1; missing+=1; errors.append({'reason':'missing','label':t}); continue
        if r['value'] is None: fn+=1; abstained+=1; errors.append({'reason':'abstained','label':t,'prediction':r}); continue
        if r['value']==v: tp+=1
        else: fp+=1; fn+=1; errors.append({'reason':'wrong_value','label':t,'prediction':r})
    for r in list(pred.values())+duplicate:
        unmatched+=1
        if r['value'] is not None: fp+=1
        errors.append({'reason':'unmatched_or_duplicate','prediction':r})
    known=len(truth)-unknown
    return {'schema':'tft.vision.metrics.v1','labels':len(labels),'predictions':len(predictions),'known_labels':known,'unknown_labels':unknown,
            'tp':tp,'fp':fp,'fn':fn,'abstained':abstained,'missing':missing,'unmatched_predictions':unmatched,
            'precision':tp/(tp+fp) if tp+fp else None,'recall':tp/known if known else None,'abstention_rate':abstained/known if known else None,'errors':errors}


def main():
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest='cmd',required=True)
    e=sub.add_parser('extract'); e.add_argument('manifest'); e.add_argument('profile'); e.add_argument('output')
    q=sub.add_parser('evaluate'); q.add_argument('observations'); q.add_argument('labels'); q.add_argument('report'); q.add_argument('--fields',nargs='+',required=True,choices=sorted(FIELDS))
    a=parser.parse_args()
    try:
        if a.cmd=='extract':
            rows=extract(a.manifest,a.profile,a.output); print(f'{len(rows)} visible observations; BLOCKED_REAL')
        else:
            source=Path(a.observations); require(not (source.parent/'INCOMPLETE').exists(),'incomplete extraction')
            rows=[json.loads(s) for s in source.read_text().splitlines() if s.strip()]; labels=json.loads(Path(a.labels).read_text())
            require(all(r['field'] in a.fields for r in labels),'label outside explicit field scope')
            report=evaluate([r for r in rows if r['field'] in a.fields],labels)
            report.update({'fields':a.fields,'observations_sha256':sha(source.read_bytes()),'labels_sha256':sha(Path(a.labels).read_bytes()),'real_validation':'BLOCKED_REAL'})
            with Path(a.report).open('x',encoding='utf-8') as f: json.dump(report,f,indent=2); f.write('\n')
    except (ValueError,KeyError,TypeError,OSError,cv2.error) as exc:
        print(f'error: {exc}',file=sys.stderr); return 2
    return 0


if __name__=='__main__': raise SystemExit(main())
