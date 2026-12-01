"""Verify exact PTS and pixel-transition proposals for a known independent Kiyoon fixture."""
from pathlib import Path
import hashlib,json,sys
p=Path(sys.argv[1])
other=Path(sys.argv[2])
manifest=json.loads(Path(sys.argv[3]).read_text())
a={}; b={}
for d,out in ((p,a),(other,b)):
 for f in sorted(d.glob('batch-*.jsonl')):
  for line in f.read_text().splitlines():
   x=json.loads(line)
   assert x['frame'] not in out
   out[x['frame']]=x
assert a==b and len(a)==2402 and list(a)==list(range(2402))
assert [r['source_pts_tick'] for r in a.values()]==manifest['source_pts_ticks']
for q in (p,other):
 s=json.loads((q/'scan-status.json').read_text())
 assert s['native_frames_verified']==2402 and s['semantic_frames_verified']==0
spots={600:10.000,613:10.217,622:10.367,1205:20.083,1723:28.717,2055:34.250,2080:34.667,2113:35.217,2388:39.800}
for frame,t in spots.items(): assert a[frame]['vod_ns']==600_000_000_000+round(t*10**9)
for f in [600,613,622]: assert a[f]['roi_diff']['gold']>1 and a[f]['roi_diff']['shop']>2
for f in [2055,2080,2113,2388]: assert a[f]['roi_diff']['gold']>1 and a[f]['roi_diff']['shop']>2
assert a[1205]['roi_diff']['gold']>1 and a[1205]['roi_diff']['shop']<1
assert a[1723]['roi_diff']['lobby']>20
out={'native_frames':len(a),'resume_matches_fresh':True,'exact_pts_ticks_match':True,'spot_checks':spots,
 'known_purchase_proposals':3,'false_positive_control':'All four Team Planner transitions also trigger naive gold+shop pixel thresholds. Do not classify these as purchases; require view/slot/bench confirmation.',
 'validator_result':'mechanical proposals and timing only; no semantic measured by scanner'}
print(json.dumps(out,indent=2,ensure_ascii=False))
