#!/usr/bin/env python3
"""Same-input regression (not a generalized detector accuracy test)."""
import hashlib,json,subprocess,sys
from pathlib import Path
import numpy as np
src=Path(sys.argv[1] if len(sys.argv)>1 else '../kiyoon-vod-mau.mp4')
fixture=Path(sys.argv[2] if len(sys.argv)>2 else Path(__file__).with_name('kiyoon40-deep-regression.json'))
expected=json.loads(fixture.read_text())
with src.open('rb') as f:
 assert hashlib.file_digest(f,'sha256').hexdigest()==expected['source_sha256'],'wrong source bytes'
p=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','frame=best_effort_timestamp','-of','json',str(src)]))
pts=[int(x['best_effort_timestamp']) for x in p['frames']]
assert len(pts)==expected['coverage']['decoded_scan_frames']
assert all(a<b for a,b in zip(pts,pts[1:]))
for case in expected['checks']:
 for e in case['evidence']:
  assert pts[e['frame']]==e['pts'],(case['id'],e)
raw=subprocess.check_output(['ffmpeg','-hide_banner','-loglevel','error','-i',str(src),'-map','0:v:0','-vf','scale=320:180:flags=area','-pix_fmt','rgb24','-c:v','rawvideo','-threads','1','-f','rawvideo','-'])
frames=np.frombuffer(raw,dtype=np.uint8).reshape((-1,180,320,3))
assert len(pts)==len(frames)
# Use stable title region, not roster art: roster loads later and scrolls.
# Template is deliberately taken from this same input, f2160. A production run
# must calibrate another layout and record its reference; this is a regression
# gate for the exact clip only.
roi=frames[:,32:40,68:114].astype(np.int16)
d=np.abs(roi-roi[2160]).mean(axis=(1,2,3))
selected=np.flatnonzero(d<=8).tolist()
result=[]
for i in selected:
 if not result or i!=result[-1][1]:result.append([i,i+1])
 else:result[-1][1]=i+1
gold=[x['expected']['interval_half_open'] for x in expected['checks'] if x['id'].startswith('planner-gate-')]
assert result==gold,(result,gold)
assert sum(b-a for a,b in result)==300
print(json.dumps({'source_frames':len(pts),'evidence_pts_checked':sum(len(x['evidence']) for x in expected['checks']),
 'feature':'stable-title-template','planner_half_open':result,'planner_flagged_frames':len(selected),
 'semantic_scope':'Only overlay gate tested; no generalized detector or roster identity evaluation.'}))
