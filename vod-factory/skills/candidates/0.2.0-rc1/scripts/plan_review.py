#!/usr/bin/env python3
"""Group candidate native frames with context; not a semantic event detector."""
import argparse
import bisect
import json
from pathlib import Path


def plan(rows, regions, context_us, merge_us, max_frames, quiet_us):
    if not rows or max_frames < 2 or min(context_us, merge_us) < 0 or quiet_us <= 0:
        raise ValueError('Invalid scan or settings')
    ts = [r['clip_us'] for r in rows]
    if any(r['frame_index'] != i for i, r in enumerate(rows)) or any(a > b for a,b in zip(ts,ts[1:])):
        raise ValueError('Expected complete contiguous native frame scan')
    present = set().union(*(r.get('pixel_scores',{}).keys() for r in rows))
    if regions and not regions <= present:
        raise ValueError(f'Unknown regions: {sorted(regions-present)}')
    hits = [i for i,r in enumerate(rows) if set(r['candidate_regions']) & regions or (not regions and r['candidate_regions'])]
    ranges=[]
    for i in hits:
        lo = bisect.bisect_left(ts, ts[i]-context_us)
        hi = bisect.bisect_right(ts, ts[i]+context_us)-1
        if ranges and ts[lo]-ts[ranges[-1][1]] <= merge_us:
            ranges[-1][1] = max(ranges[-1][1],hi)
        else:
            ranges.append([lo,hi])
    batches=[]
    for lo,hi in ranges:
        for a in range(lo,hi+1,max_frames):
            b=min(a+max_frames-1,hi)
            batches.append({'first':a,'last':b,'start_us':ts[a],'end_us':ts[b], 'review_frames':f'{a}-{b}'})
    quiet=set([0,len(rows)-1]); next_t=0
    for i,t in enumerate(ts):
        if t>=next_t:
            quiet.add(i);next_t=(t//quiet_us+1)*quiet_us
    return {'native_frame_count':len(rows),'regions':sorted(regions),'candidate_count':len(hits),'batches':batches,
            'periodic_anchor_frames':sorted(quiet),'semantic_status':'unreviewed',
            'warning':'Candidate windows and quiet anchors are review proposals, not exhaustive semantic labels. Review boundaries with adjacent context.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('scan');p.add_argument('--regions',default='');p.add_argument('--context-ms',type=int,default=150);p.add_argument('--merge-ms',type=int,default=80);p.add_argument('--max-frames',type=int,default=120);p.add_argument('--anchor-ms',type=int,default=1000);p.add_argument('--out',required=True);a=p.parse_args()
    rows=[json.loads(s) for s in Path(a.scan).read_text().splitlines() if s.strip()]
    result=plan(rows,{x.strip() for x in a.regions.split(',') if x.strip()},a.context_ms*1000,a.merge_ms*1000,a.max_frames,a.anchor_ms*1000)
    path=Path(a.out);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2)+'\n')
    print(f'{result["candidate_count"]} candidates; {len(result["batches"])} batches; {len(result["periodic_anchor_frames"])} anchors')

if __name__=='__main__':main()
