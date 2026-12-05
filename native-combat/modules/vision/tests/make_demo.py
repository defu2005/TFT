"""Generate the hand-labelled, two-frame synthetic fixture; never real footage."""
import hashlib
import json
from pathlib import Path
import sys

import cv2
from test_vision import blank, unit, popup

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=False)
a,b=blank(),blank(); unit(a,20,hp=6); popup(a,40,50,'52'); unit(b,20,occlude=True)
frames=[]
for i,(im,t) in enumerate(zip((a,b),('10.0','47.125'))):
    path=out/f'frame-{i:06d}.png'
    if not cv2.imwrite(str(path),im): raise OSError('cannot write synthetic frame')
    frames.append({'index':i,'file':path.name,'pts_ms':t,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
# No original video exists. The token is the SHA of the synthetic fixture definition.
source=b'A02 synthetic two-frame hand-drawn fixture v1; no video'
(out/'manifest.json').write_text(json.dumps({'schema':'tft.combat.frames.v1','video_sha256':hashlib.sha256(source).hexdigest(),'stream':{'width':180,'height':100},'frames':frames},indent=2)+'\n')
