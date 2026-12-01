#!/usr/bin/env python3
"""Small offline deterministic tests. Run from skill directory: python scripts/self_test.py."""
import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
import cv2
import numpy as np
from vod_scan import probe, scan, review, write_json
from unit_evidence import describe, run
from plan_review import plan
from validate_report import validate
from types import SimpleNamespace

class Tests(unittest.TestCase):
    def test_scale_and_mask(self):
        a=np.zeros((100,100,3),dtype=np.uint8);a[10:30,10:30]=(0,0,255)
        s={'body_box_px':[10,10,30,30],'local_hex_width_px':40,'body_polygon_px':[[10,10],[29,10],[29,29],[10,29]]}
        m=describe(a,s,100,100);self.assertEqual(m['normalized_height'],.5);self.assertEqual(m['mask_area_px2'],400);self.assertEqual(m['hue_hist_18bins'][0],1.0)
        self.assertNotIn('hue_hist_18bins',describe(a,{'body_box_px':[10,10,30,30]},100,100))
        with self.assertRaises(ValueError):describe(a,{'body_box_px':[10,10,130,30]},100,100)
    def test_short_candidate(self):
        rows=[{'frame_index':i,'clip_us':round(i*1e6/60),'candidate_regions':['gold'] if i==6 else [],'pixel_scores':{'gold':{}}} for i in range(30)]
        result=plan(rows,{'gold'},10000,1000,20,50000);self.assertEqual(result['candidate_count'],1);self.assertEqual(result['batches'][0]['first'],6);self.assertIn(0,result['periodic_anchor_frames']);self.assertIn(29,result['periodic_anchor_frames'])
    def test_decode_review_and_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);video=root/'test.mp4'
            subprocess.run(['ffmpeg','-v','error','-nostdin','-f','lavfi','-i','testsrc2=size=160x96:rate=60:duration=0.5','-c:v','mpeg4','-y',str(video)],check=True)
            meta,stamps=probe(video);self.assertEqual(meta['frame_count'],30)
            scan(SimpleNamespace(video=str(video),out=str(root/'scan'),roi_config=None,anchor_seconds=0.1))
            review(SimpleNamespace(video=str(video),out=str(root/'evidence'),expected_sha256=meta['sha256'],frames='0,6,29',crop='0,0,1,1',zoom=1,columns=2,rows=2,max_frames=30))
            write_json(root/'annotations.json',{'samples':[{'id':'sample','frame_index':6,'body_box_px':[5,5,30,40],'badge_box_px':[5,0,15,5],'local_hex_width_px':20}]})
            measured=run(video,root/'annotations.json',root/'unit_crops');self.assertEqual(measured['samples'][0]['frame_index'],6);self.assertEqual(measured['samples'][0]['metrics']['normalized_height'],1.75)
            write_json(root/'evidence/index.json',[{'id':'e6','frame_index':6,'clip_us':stamps[6]['clip_us'],'crop_box_px':[0,0,160,96],'image':'evidence/frame_00000006.png'}])
            row={'frame_index':6,'clip_us':stamps[6]['clip_us'],'view':'unknown','owner_id':None,'observations':[{'field':'test.synthetic_marker','status':'observed','value':0,'evidence':['e6']}]}
            (root/'timeline.jsonl').write_text(json.dumps(row)+'\n');(root/'events.jsonl').write_text('')
            report={'schema_version':'tft.vod.vision.v1','source':'scan/source.json','scan':'scan/frame_scan.jsonl','scan_status':'scan/scan_status.json','timeline':'timeline.jsonl','events':'events.jsonl','evidence':'evidence/index.json','scope':{'source_frame_count':30,'decoded_frames':30,'timeline_mode':'sampled','requested_fields':['test.synthetic_marker'],'review_method':'synthetic test','semantic_review_scope':'synthetic test only'},'coverage':[{'field':'test.synthetic_marker','population':'timeline_rows','total':1,'observed':1,'inferred':0,'ambiguous':0,'occluded':0,'unreviewed':0,'not_applicable':0,'conflict':0}],'benchmark':{'wall_seconds':None},'limitations':['Synthetic fixture, no semantic accuracy claim.'],'field_accuracy':None,'event_accuracy':None}
            write_json(root/'report.json',report);self.assertTrue(validate(root/'report.json',root)['valid'])
            broken=copy.deepcopy(report);broken['coverage'][0]['observed']=2;write_json(root/'bad.json',broken)
            with self.assertRaises(ValueError):validate(root/'bad.json',root)
            row['clip_us']+=1;(root/'timeline.jsonl').write_text(json.dumps(row)+'\n')
            with self.assertRaises(ValueError):validate(root/'report.json',root)
            row['clip_us']-=1;row['observations'][0]['status']='occluded';row['observations'][0]['reason']='test';(root/'timeline.jsonl').write_text(json.dumps(row)+'\n')
            with self.assertRaises(ValueError):validate(root/'report.json',root)
if __name__=='__main__':unittest.main()
