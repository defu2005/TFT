import base64
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from audit_bundle import audit, Invalid, VERSION, FIELDS, DEEP, PASSES

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/nTwAAAAASUVORK5CYII=')
H = 'a' * 64
S = 'b' * 64
N = 10**9

class TestGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.m = {'job_id':'test-job','media_sha256':H,'skill_sha256':S,'core_start_ns':N,
                  'core_end_ns':3*N,'frames':4,'source_pts_ticks':[0,1,2,3], 'source_time_base':[1,1],
                  'source_origin_ns':0,'width':1,'height':1}
        self.r = dict(schema_version=VERSION,job_id='test-job',attempt_id='a-1',worker_id='w-1',
                      media_sha256=H,skill_sha256=S,core_start_ns=N,core_end_ns=3*N,status='partial',
                      checkpoint_note='Resume with native board crops; do not reacquire.')
        self.e = []
        self.rows = []
        for i in (0,1,2,3):
            name=f'frame-{i}.png'
            (self.root / name).write_bytes(PNG)
            self.e.append(dict(id=f'png-{i}',asset=name,asset_sha256=sha256(PNG).hexdigest(),frame=i,vod_ns=i*N))

    def write(self):
        for f, obj in [('manifest.json',self.m),('report.json',self.r),('evidence.json',self.e)]:
            (self.root/f).write_text(json.dumps(obj))
        (self.root/'analysis.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in self.rows))

    def scan(self, start=0, end=4):
        self.rows.append(dict(kind='scan_range',id=f'scan-{start}-{end}',frame_start=start,frame_end=end,
                              first_vod_ns=start*N,last_vod_ns=(end-1)*N))

    def semantics(self, frame):
        self.rows.append(dict(kind='semantic_frame',id=f'v-{frame}',frame=frame,vod_ns=frame*N,
                              fields_checked=list(FIELDS),evidence_ids=[f'png-{frame}']))

    def state(self, frame, track=False):
        fields = {}
        for field in FIELDS:
            if field in ('board','bench','items','champion_identity','star_level','hex'):
                value = []
            elif field in ('hp','gold','level'):
                value = 7
            else:
                value = 'example'
            fields[field]=dict(status='observed',value=value,evidence_ids=[f'png-{frame}'])
        if track:
            fields['board']['value'] = [{'track_id':'u1','owner':'self'}]
            fields['champion_identity']['value'] = [dict(track_id='u1',status='observed',value='test-unit',
                                                         evidence_ids=[f'png-{frame}'])]
            fields['star_level']['value'] = [
                dict(track_id='u1',status='ambiguous',value=None,evidence_ids=[f'png-{frame}'],
                     reason='Badge appears as two plausible silhouettes',methods_tried=['badge crop','temporal comparison'])]
            fields['items']['value'] = [
                dict(track_id='u1',status='observed',value=[],evidence_ids=[f'png-{frame}'])]
            fields['hex']['value'] = [
                dict(track_id='u1',status='observed',value={'row':1,'col':3,'calibration_id':'board-a'},
                     evidence_ids=[f'png-{frame}'])]
        row = dict(kind='state',id=f's-{frame}',frame=frame,vod_ns=frame*N,fields=fields)
        self.rows.append(row)
        return row

    def deep(self):
        for f in DEEP:
            self.rows.append(dict(kind='deep_check',id='deep-'+f,field=f,passes={
                x:dict(status='checked',reason=f'Tested {x} at anchor frame',evidence_ids=['png-1'])
                for x in PASSES}))

    def cluster(self, status='unreviewed'):
        self.rows.append(dict(kind='cluster',id='c1',frame_start=1,frame_end=2,
                              domain='shop',proposal_cue='HUD changed',status=status,
                              reason='Compared to prior frame; shop confirmed or explicitly ruled out',
                              reviewed_frames=[] if status=='unreviewed' else [1],
                              evidence_ids=[] if status=='unreviewed' else ['png-1']))

    def event(self, frame=1, status='observed'):
        self.rows.append(dict(kind='event',id='e1',frame=frame,vod_ns=frame*N,cluster_id='c1',
                              status=status, data={}, event_type='shop_refresh',reason='visual evidence',
                              evidence_ids=[f'png-{frame}']))

    def run_audit(self, derive=True, **kwargs):
        self.write()
        return audit(self.root/'manifest.json',self.root,derive=derive,**kwargs)

    def finished(self):
        self.scan(); self.semantics(1); self.semantics(2); self.state(1,True); self.state(2); self.deep()
        self.r.update(status='complete', cluster_detection_method='Native ROI/time discontinuity',
                      quiet_check_method='Review every anchor and alternate quiet windows')

    def test_native_scan_is_not_semantic(self):
        self.scan()
        cls=self.run_audit()
        self.assertEqual((cls['metrics']['scan_frames_core'], cls['metrics']['semantic_frames_core']), (2,0))
        self.assertEqual(cls['metrics']['coverage']['combat']['untested'], 2)
        self.assertEqual(cls['checkpoint']['pending_anchor_frames'], [1,2])
        self.r['status']='complete'
        with self.assertRaisesRegex(Invalid,'complete rejected'):
            self.run_audit()

    def test_completed_explicit_coverage_and_gate(self):
        self.finished()
        self.cluster(status='confirmed'); self.event()
        row=self.run_audit()
        self.assertEqual(row['metrics']['clusters_verified'],1)
        self.assertEqual(row['metrics']['visible_track_coverage']['star_level']['ambiguous'],1)
        self.assertEqual(row['metrics']['core_anchors_all_fields_reviewed'],2)
        self.assertFalse(row['completion_verified'])
        self.r.update(metrics=row['metrics'],checkpoint=row['checkpoint'])
        self.assertTrue(self.run_audit(False)['quality_gate_pass'])

    def test_unreviewed_and_unresolved_are_not_verified(self):
        self.finished(); self.cluster()
        with self.assertRaisesRegex(Invalid,'complete rejected'):
            self.run_audit()
        self.r['status']='partial'
        a=self.run_audit()
        self.assertEqual(a['metrics']['clusters_verified'],0)
        self.assertEqual(a['checkpoint']['unreviewed_cluster_ids'],['c1'])
        self.rows[-1].update(status='unresolved',reviewed_frames=[1],evidence_ids=['png-1'])
        self.event(status='ambiguous')
        self.assertEqual(self.run_audit()['metrics']['clusters_unresolved'],1)

    def test_augment_required_and_aliases_backward_compatible(self):
        self.finished()
        self.cluster('confirmed')
        self.rows[-1]['domain'] = 'augment'
        self.event()
        self.rows[-1]['event_type'] = 'augment-pick'
        result = self.run_audit()
        self.assertEqual(result['metrics']['event_type_counts'],{'augment_selection':1})
        self.assertEqual(result['metrics']['coverage']['augment']['observed'],2)
        self.rows[-1]['event_type'] = 'shop_refresh'
        with self.assertRaisesRegex(Invalid,'augment events require'):
            self.run_audit()
        self.rows[-1]['event_type'] = 'augment_selected'
        self.rows[3]['fields'].pop('augment')
        with self.assertRaisesRegex(Invalid,'required field'):
            self.run_audit()

    def test_rejects_core_end_event(self):
        self.finished(); self.cluster('confirmed'); self.event(3)
        with self.assertRaisesRegex(Invalid,'outside owned core'):
            self.run_audit()

    def test_rejects_forced_completed_claim_with_missing_deep_review(self):
        self.finished()
        self.rows[-1]['passes']['temporal'].update(status='untested',evidence_ids=[])
        with self.assertRaisesRegex(Invalid,'complete rejected'):
            self.run_audit()

    def test_rejects_unbacked_inference(self):
        self.scan(); self.semantics(1)
        self.state(1)['fields']['gold']['status']='inferred'
        with self.assertRaisesRegex(Invalid,'inference must explain'):
            self.run_audit()

    def test_rejects_bad_timestamp_and_hash(self):
        self.scan()
        self.e[1]['vod_ns']+=1
        with self.assertRaisesRegex(Invalid,'PTS'):
            self.run_audit()
        self.e[1]['vod_ns']-=1
        self.e[1]['asset_sha256']=H
        with self.assertRaisesRegex(Invalid,'SHA mismatch'):
            self.run_audit()

    def test_rejects_missing_unit_track_not_in_denominator(self):
        self.finished()
        self.rows[3]['fields']['items']['value']=[]
        with self.assertRaisesRegex(Invalid,'every visible track'):
            self.run_audit()

    def test_overlaps_and_metrics_inflation(self):
        self.scan()
        out=self.run_audit()
        self.r.update(metrics=out['metrics'],checkpoint=out['checkpoint'])
        self.r['metrics']['semantic_frames_core']=2
        with self.assertRaisesRegex(Invalid,'report metrics'):
            self.run_audit(False)
        self.scan(1,2)
        with self.assertRaisesRegex(Invalid,'overlapping'):
            self.run_audit()

    def test_resume_checkpoint_rejects_mismatch(self):
        self.scan(1,2)
        out=self.run_audit()
        self.assertEqual(out['checkpoint']['missing_scan_ranges'],[[2,3]])
        self.r.update(metrics=out['metrics'],checkpoint={})
        with self.assertRaisesRegex(Invalid,'checkpoint'):
            self.run_audit(False)

if __name__ == '__main__':
    unittest.main()
