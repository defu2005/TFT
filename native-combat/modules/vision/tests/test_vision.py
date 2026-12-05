import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cv2
import numpy as np

from vision import extract, evaluate

# Independent hand-drawn synthetic UI. These are authored test labels,
# not derived from the extractor, and are not actual TFT pixels.
# RGB values expressed as OpenCV BGR on drawing side.
ANCHOR = (180, 30, 180)
EMPTY = (20, 20, 20)
GREEN = (0, 220, 0)
BLUE = (230, 80, 0)
WHITE = (225, 225, 225)
RED = (0, 0, 240)
CYAN = (240, 240, 0)
DIGITS = {
    '0': ('111','101','101','101','111'),
    '1': ('010','110','010','010','111'),
    '2': ('111','001','111','100','111'),
    '3': ('111','001','111','001','111'),
    '4': ('101','101','111','001','001'),
    '5': ('111','100','111','001','111'),
    '6': ('111','100','111','101','111'),
    '7': ('111','001','010','010','010'),
    '8': ('111','101','111','101','111'),
    '9': ('111','101','111','001','111'),
}


def blank():
    return np.zeros((100, 180, 3), np.uint8)


def unit(im, x, y=10, hp=6, mana=3, shield=0, occlude=False):
    # Border 14x5; interior 12x3. Mana/shield are separate 12x3 bars.
    im[y:y+5, x:x+14] = ANCHOR
    im[y+1:y+4, x+1:x+13] = EMPTY
    im[y+1:y+4, x+1:x+1+hp] = GREEN
    for offset, fill, color in [(6, mana, BLUE), (10, shield, WHITE)]:
        im[y+offset:y+offset+3, x+1:x+13] = EMPTY
        im[y+offset:y+offset+3, x+1:x+1+fill] = color
    if occlude:
        im[y+2, x+4] = (90, 90, 90)


def popup(im, x, y, digits, color=RED):
    for i, d in enumerate(digits):
        for j, row in enumerate(DIGITS[d]):
            for k, bit in enumerate(row):
                if bit == '1':
                    im[y+j, x+i*4+k] = color


class VisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile = Path(__file__).resolve().parents[1] / 'fixtures' / 'synthetic-profile.json'

    def manifest(self, images, pts=None):
        pts = pts or [str(i*40) for i in range(len(images))]
        frames = []
        for i, (im, t) in enumerate(zip(images, pts)):
            p = self.root / f'frame-{i:06d}.png'
            self.assertTrue(cv2.imwrite(str(p), im))
            frames.append({'index': i, 'file': p.name, 'pts_ms': t})
        p = self.root / 'manifest.json'
        p.write_text(json.dumps({'schema':'tft.combat.frames.v1','video_sha256':'a'*64,
                                'stream':{'width':180,'height':100},'frames':frames}))
        return p

    def run_frames(self, frames, pts=None):
        return extract(self.manifest(frames, pts), self.profile, self.root / 'out')

    def by(self, rows, field, frame=0):
        return [r for r in rows if r['field']==field and r['frame_index']==frame]

    def test_occluded_hp(self):
        im = blank(); unit(im, 20, occlude=True)
        r, = self.by(self.run_frames([im]), 'hp_bar_fraction')
        self.assertIsNone(r['value']); self.assertTrue(r['occluded']); self.assertTrue(r['reason'])
        self.assertTrue((self.root/'out'/r['evidence']['crop']).is_file())

    def test_visible_bars_and_slot(self):
        im = blank(); unit(im, 20, hp=6, mana=3, shield=0)
        rows = self.run_frames([im]); self.assertEqual(self.by(rows,'hp_bar_fraction')[0]['value'],0.5)
        self.assertEqual(self.by(rows,'mana_bar_fraction')[0]['value'],0.25)
        self.assertEqual(self.by(rows,'shield_bar_fraction')[0]['value'],0.0)
        self.assertEqual(self.by(rows,'board_slot')[0]['value'],{'col':0,'row':0})
        self.assertFalse(any(r['field'] in ('hp','hp_mhp','mana') for r in rows))

    def test_crossing_tracks(self):
        a,b,c = blank(),blank(),blank()
        unit(a,20); unit(a,60); unit(b,38); unit(b,43); unit(c,20); unit(c,60)
        rows = self.run_frames([a,b,c]); old = {r['track_id'] for r in self.by(rows,'board_slot',0)}
        mid = self.by(rows,'board_slot',1)
        self.assertTrue(mid); self.assertTrue(all(r['value'] is None and r['reason'] for r in mid))
        new = {r['track_id'] for r in self.by(rows,'board_slot',2) if r['track_id']}
        self.assertTrue(new); self.assertFalse(old & new)

    def test_one_detection_two_possible_tracks(self):
        a,b=blank(),blank(); unit(a,20); unit(a,60); unit(b,40)
        rows=self.run_frames([a,b]); mid=self.by(rows,'board_slot',1)
        self.assertEqual(len(mid),3)
        self.assertTrue(all(r['value'] is None for r in mid))
        self.assertTrue(any(r['reason']=='ambiguous_track' for r in mid))

    def test_duplicate_slot_abstains(self):
        im=blank(); unit(im,12); unit(im,28)
        rows=self.by(self.run_frames([im]),'board_slot')
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r['value'] is None and r['reason']=='multiple_tracks_same_slot' for r in rows))

    def test_same_color_overlap_abstains(self):
        im=blank(); popup(im,40,50,'52'); popup(im,43,50,'37')
        rows=self.by(self.run_frames([im]),'displayed_damage')
        self.assertEqual(len(rows),1); self.assertIsNone(rows[0]['value'])

    def test_candidate_damage_type_not_inferred(self):
        im=blank(); popup(im,40,50,'52')
        profile=json.loads(self.profile.read_text()); profile.update(kind='candidate_video',patch='test-only')
        f=self.root/'candidate.json'; f.write_text(json.dumps(profile))
        rows=extract(self.manifest([im]),f,self.root/'out')
        r,=self.by(rows,'damage_type'); self.assertIsNone(r['value'])
        self.assertEqual(r['reason'],'mechanical_damage_type_unverified')
        self.assertEqual(r['display_color_class'],'synthetic_red')

    def test_bad_frame_hash_incomplete(self):
        p=self.manifest([blank()]); doc=json.loads(p.read_text()); doc['frames'][0]['sha256']='0'*64; p.write_text(json.dumps(doc))
        with self.assertRaises(ValueError): extract(p,self.profile,self.root/'out')
        self.assertTrue((self.root/'out'/'INCOMPLETE').is_file())

    def test_unique_track_continuity(self):
        a,b = blank(),blank(); unit(a,20); unit(b,22)
        rows = self.run_frames([a,b]); a,b = self.by(rows,'hp_bar_fraction',0)[0], self.by(rows,'hp_bar_fraction',1)[0]
        self.assertIsNotNone(a['track_id']); self.assertEqual(a['track_id'],b['track_id'])

    def test_overlap_popup(self):
        im=blank(); popup(im,40,50,'52',RED); popup(im,43,50,'37',CYAN)
        rows=self.by(self.run_frames([im]),'displayed_damage')
        self.assertEqual(len(rows),1); self.assertIsNone(rows[0]['value']); self.assertIsNone(rows[0]['track_id']); self.assertTrue(rows[0]['reason'])

    def test_popup_sample_not_hit(self):
        a,b=blank(),blank(); popup(a,40,50,'52'); popup(b,41,49,'52')
        rows=self.run_frames([a,b]); x,y=[self.by(rows,'displayed_damage',i)[0] for i in (0,1)]
        self.assertEqual(x['value'],52); self.assertEqual(y['value'],52)
        self.assertEqual(x['popup_id'],y['popup_id']); self.assertIsNotNone(x['popup_id'])
        self.assertIsNone(x['track_id']); self.assertEqual(x['event_semantics'],'display_sample_not_hit')
        self.assertEqual(self.by(rows,'damage_type')[0]['value'],'synthetic_red')

    def test_frame_pts(self):
        a=blank(); unit(a,20)
        pts=['-0.12500','39.87500','119.8750001']
        rows=self.run_frames([a,a,a],pts)
        self.assertEqual([self.by(rows,'hp_bar_fraction',i)[0]['pts_ms'] for i in range(3)],pts)
        r=rows[0]; self.assertEqual(r['evidence']['frame_sha256'],hashlib.sha256((self.root/'frame-000000.png').read_bytes()).hexdigest())

    def test_invalid_manifest(self):
        p=self.manifest([blank()]); doc=json.loads(p.read_text()); doc['frames'][0]['file']='../escape.png'; p.write_text(json.dumps(doc))
        with self.assertRaises(ValueError): extract(p,self.profile,self.root/'out')

    def test_invalid_pts(self):
        p=self.manifest([blank(),blank()],['1','NaN'])
        with self.assertRaises(ValueError): extract(p,self.profile,self.root/'out')

    def test_missing_anchor_abstains(self):
        a=blank(); unit(a,20)
        rows=self.run_frames([a,blank()]); r=self.by(rows,'hp_bar_fraction',1)[0]
        self.assertIsNone(r['value']); self.assertTrue(r['reason']); self.assertTrue(r['occluded'])

    def test_evaluation_counts_wrong_missing_and_abstain(self):
        def row(i,v): return {'frame_index':i,'field':'displayed_damage','bbox':[40,50,7,5],'value':v}
        labels=[row(0,52),row(1,37),row(2,11),row(3,7),row(4,None)]
        pred=[row(0,52),row(1,38),row(2,None),row(4,20),row(5,9)]
        report=evaluate(pred,labels)
        self.assertEqual((report['tp'],report['fp'],report['fn'],report['abstained'],report['unknown_labels']),(1,2,3,1,1))
        self.assertEqual(report['precision'],1/3); self.assertEqual(report['recall'],1/4)
        self.assertEqual(report['abstention_rate'],1/4)

    def test_cli_and_independent_labels(self):
        a,b=blank(),blank(); unit(a,20,hp=6); popup(a,40,50,'52'); unit(b,20,occlude=True)
        manifest=self.manifest([a,b],['10.0','47.125'])
        cmd=[sys.executable,str(self.profile.parents[1]/'vision.py'),'extract',str(manifest),str(self.profile),str(self.root/'out')]
        r=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        rows=[json.loads(s) for s in (self.root/'out'/'observations.jsonl').read_text().splitlines()]
        labels=json.loads((self.profile.parent/'synthetic-labels.json').read_text())
        report=evaluate(rows,labels)
        self.assertEqual((report['tp'],report['fp'],report['fn'],report['unknown_labels']),(9,0,0,1))
        self.assertEqual(report['precision'],1.0); self.assertEqual(report['recall'],1.0)

if __name__=='__main__': unittest.main()
