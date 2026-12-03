"""Hand-authored synthetic expectations; never evidence of Riot mechanics."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / 'compare.py'
HEADER = 'ms kind actor target raw_mhp damage_mhp shield_mhp hp_before_mhp hp_after_mhp actor_mana_m critical col row'.replace(' ', '\t')
SCENARIO = ('id team col row hp_m shield_m ad_m armor mr range period_ms windup_ms move_ms crit_bp crit_mult_bp mana_m mana_cap_m mana_attack_m mana_hit_m spell_m spell_delay_ms\n'
            '1 0 0 0 100000 0 100000 0 0 1 1000 200 200 0 14000 0 0 0 0 0 0\n'
            '2 1 1 0 70000 20000 0 100 0 1 1000 300 200 0 14000 0 0 0 0 0 0\n').replace(' ', '\t')
ROW1 = '200 attack_hit 1 2 100000 50000 20000 70000 40000 0 0 0 0'.replace(' ', '\t')
ROW2 = '1200 attack_hit 1 2 100000 50000 0 40000 0 0 0 0 0'.replace(' ', '\t')
ENGINE = '6536691da6d5f6b3810454b05938f1968756df29'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ComparatorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scenario = self.root / 'scenario.tsv'
        self.trace = self.root / 'trace.tsv'
        self.evidence = self.root / 'evidence.json'
        self.freeze = self.root / 'freeze.json'
        self.run = self.root / 'run.json'
        self.scenario.write_text(SCENARIO)
        self.rows = [ROW1, ROW2]
        self.doc = {'schema': 'tft.combat.evidence.v1', 'source': {'kind': 'synthetic', 'notes': 'Independent hand-computed duel'},
                    'scenario_sha256': sha(self.scenario), 'scope': {'start_ms': 0, 'end_ms': 1200, 'actors': [1], 'kinds': ['attack_hit']},
                    'events': [dict(min_ms=200, max_ms=200, kind='attack_hit', actor=1, target=2, fields={'damage_mhp': 50000, 'hp_after_mhp': 40000}),
                               dict(min_ms=1200, max_ms=1200, kind='attack_hit', actor=1, target=2, fields={'damage_mhp': 50000, 'hp_after_mhp': 0})]}
        self.frozen = dict(schema='tft.combat.freeze.a04.v1', source_kind='synthetic', set='synthetic', patch='v01', engine_commit=ENGINE, seed=1, max_ms=30000,
                           order_groups=[[0], [1]], exclusions=[], field_exclusions={})
        self.receipt_override = {}
        self.video_args = []

    def save(self, path, doc):
        path.write_text(json.dumps(doc) + '\n')

    def invoke(self, expected, *, allow=True, mutate=None):
        self.trace.write_text(HEADER + '\n' + '\n'.join(self.rows) + '\n')
        self.save(self.evidence, self.doc)
        self.frozen.update(evidence_sha256=sha(self.evidence), scenario_sha256=sha(self.scenario))
        self.save(self.freeze, self.frozen)
        pinned = sha(self.freeze)
        receipt = {k: self.frozen[k] for k in ('set', 'patch', 'engine_commit', 'seed', 'max_ms', 'scenario_sha256')}
        receipt.update(schema='tft.combat.run.a04.v1', trace_schema='tft.combat.trace.v0.1.tsv', trace_sha256=sha(self.trace), freeze_sha256=pinned)
        receipt.update(self.receipt_override)
        self.save(self.run, receipt)
        if mutate:
            mutate()
        p = subprocess.run([sys.executable, str(CLI), str(self.trace), str(self.evidence), str(self.scenario), '--freeze', str(self.freeze), '--run', str(self.run), '--freeze-sha256', pinned] + (['--allow-synthetic'] if allow else []) + self.video_args, capture_output=True, text=True)
        self.assertTrue(p.stdout.startswith('{'), p.stderr or p.stdout)
        report = json.loads(p.stdout)
        self.assertEqual(report['status'], expected, report)
        self.assertEqual(p.returncode, {'match_within_declared_scope': 0, 'fail': 1, 'invalid': 2}[expected])
        return report

    def test_exact_synthetic(self):
        r = self.invoke('match_within_declared_scope')
        self.assertEqual(r['coverage']['numeric_fields_compared'], 4)
        self.assertEqual(r['coverage']['unknown_field_slots'], 14)
        self.assertEqual(r['real_fidelity'], 'not_established')
        self.assertEqual(r['source_kind'], 'synthetic')
        self.assertIsNone(r['first_divergence'])

    def test_one_milli_wrong(self):
        self.doc['events'][0]['fields']['damage_mhp'] = 50001
        r = self.invoke('fail')
        self.assertEqual(r['first_divergence']['field'], 'damage_mhp')
        self.assertEqual(r['first_divergence']['actual'], 50000)

    def test_extra_missing_event(self):
        self.rows.append(ROW2)
        self.assertEqual(self.invoke('fail')['coverage']['extra_events'], 1)
        self.rows = [ROW1]
        self.assertEqual(self.invoke('fail')['coverage']['missing_events'], 1)

    def test_forged_trace_hash(self):
        self.receipt_override['trace_sha256'] = '0' * 64
        self.invoke('invalid')

    def test_trace_changed_after_receipt(self):
        self.invoke('invalid', mutate=lambda: self.trace.write_text(self.trace.read_text().replace('50000', '50001')))

    def test_evidence_changed_after_freeze(self):
        self.invoke('invalid', mutate=lambda: self.evidence.write_text(self.evidence.read_text().replace('50000', '50001')))

    def test_freeze_changed_after_pin(self):
        self.invoke('invalid', mutate=lambda: self.freeze.write_text(self.freeze.read_text().replace('30000', '31000')))

    def test_unknown_only(self):
        for e in self.doc['events']:
            e['fields'] = {'damage_mhp': None}
        r = self.invoke('fail')
        self.assertEqual(r['coverage']['numeric_fields_compared'], 0)
        self.assertEqual(r['coverage']['unknown_field_slots'], 18)

    def test_wrong_patch(self):
        self.receipt_override['patch'] = 'different'
        self.invoke('invalid')

    def test_bool_as_int(self):
        for field, value in [('actor', True), ('min_ms', False), ('fields', {'damage_mhp': True}), ('fields', {'damage_mhp': [False, 50000]})]:
            with self.subTest(field=field, value=value):
                original = self.doc['events'][0][field]
                self.doc['events'][0][field] = value
                self.invoke('invalid')
                self.doc['events'][0][field] = original
        self.receipt_override['seed'] = True
        self.invoke('invalid')

    def test_overlapping_ambiguous_order_explicit(self):
        # Same timestamp, reversed identity; independent explicit group only.
        self.doc['events'][1].update(min_ms=200, max_ms=200)
        self.rows = [ROW2.replace('1200', '200', 1), ROW1]
        self.invoke('fail')
        self.frozen['order_groups'] = [[0, 1]]
        self.invoke('match_within_declared_scope')
        self.rows[0] = self.rows[0].replace('50000', '50001')
        self.invoke('fail')

    def test_partial_order_requires_bijection(self):
        self.doc['events'][1].update(min_ms=200, max_ms=200)
        self.rows = [ROW1, ROW1]
        self.frozen['order_groups'] = [[0, 1]]
        self.invoke('fail')

    def test_bad_group_partition(self):
        self.frozen['order_groups'] = [[0, 0]]
        self.invoke('invalid')

    def test_excluded_coverage(self):
        self.rows.append(ROW2.replace('1200', '1500', 1))
        self.doc['scope']['end_ms'] = 1600
        self.frozen['exclusions'] = [dict(start_ms=1500, end_ms=1500, actor=1, kind='attack_hit', reason='occlusion')]
        self.frozen['field_exclusions'] = {'0': {'shield_mhp': 'occluded'}}
        r = self.invoke('match_within_declared_scope')['coverage']
        self.assertEqual((r['excluded_trace_events'], r['excluded_field_slots'], r['unknown_field_slots']), (1, 1, 13))

    def test_exclusion_overlaps_label(self):
        self.frozen['exclusions'] = [dict(start_ms=200, end_ms=200, actor=1, kind='attack_hit', reason='occlusion')]
        self.invoke('invalid')

    def test_outside_scope_invalid_trace_still_rejected(self):
        self.rows.append(ROW2.replace('1200', '1300', 1).replace('50000', 'oops'))
        self.invoke('invalid')

    def test_unknown_target(self):
        self.rows[0] = self.rows[0].replace('attack_hit\t1\t2', 'attack_hit\t1\t99')
        self.invoke('invalid')

    def test_nonmonotonic_trace(self):
        self.rows.reverse()
        self.invoke('invalid')

    def test_synthetic_requires_opt_in(self):
        self.invoke('invalid', allow=False)

    def test_duplicate_json_key(self):
        def mutate():
            self.run.write_text(self.run.read_text().replace('"seed": 1', '"seed": 0, "seed": 1'))
        self.invoke('invalid', mutate=mutate)

    def test_interval_boundary(self):
        self.doc['events'][0]['fields']['damage_mhp'] = [49999, 50000]
        self.invoke('match_within_declared_scope')
        self.doc['events'][0]['fields']['damage_mhp'] = [49998, 49999]
        self.invoke('fail')

    def test_video_pts_and_frame_range(self):
        # Synthetic video, not real TFT. Actual ffprobe timestamps verified.
        video = self.root / 'sample.mkv'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=64x48:rate=5:duration=2', '-c:v', 'ffv1', str(video)], check=True)
        frames = self.root / 'frames.json'
        manifest = {'schema': 'tft.combat.frames.v1', 'video_sha256': sha(video), 'frames': [{'index': i, 'file': f'frame-{i:06d}.png', 'pts_ms': str(i * 200), 'relative_ms': str(i * 200)} for i in range(10)]}
        self.save(frames, manifest)
        self.doc['source']['sha256'] = sha(video)
        self.doc['events'][0].update(min_ms=0, max_ms=200, frame=1)
        self.doc['events'][1].update(min_ms=1000, max_ms=1200, frame=6)
        self.frozen.update(video_sha256=sha(video), frames_sha256=sha(frames), combat_zero_pts_ms='0', frame_ranges=[[0, 1], [5, 6]])
        self.video_args = ['--video', str(video), '--frames', str(frames)]
        self.invoke('match_within_declared_scope')
        self.doc['scope']['end_ms'] = 2000
        self.invoke('invalid')
        self.doc['scope']['end_ms'] = 1200
        self.frozen['frame_ranges'][1] = [5, 99]
        self.invoke('invalid')
        self.frozen['frame_ranges'][1] = [5, 6]
        self.doc['events'][1]['min_ms'] = 1001
        self.invoke('invalid')
        self.doc['events'][1]['min_ms'] = 1000
        manifest['frames'][3].update(pts_ms='601', relative_ms='601')
        self.save(frames, manifest)
        self.frozen['frames_sha256'] = sha(frames)
        self.invoke('invalid')

    def test_scenario_comments_compatible_with_v01(self):
        self.scenario.write_text(SCENARIO + '# note\n\n')
        self.doc['scenario_sha256'] = sha(self.scenario)
        self.invoke('match_within_declared_scope')

    def test_invalid_scenario_stats(self):
        parts = SCENARIO.splitlines()
        row = parts[1].split('\t')
        row[4] = '0'  # baseline rejects an initially dead unit
        parts[1] = '\t'.join(row)
        self.scenario.write_text('\n'.join(parts) + '\n')
        self.doc['scenario_sha256'] = sha(self.scenario)
        self.invoke('invalid')

    def test_declared_media_hash_requires_media(self):
        self.doc['source']['sha256'] = '0' * 64
        self.invoke('invalid')

    def test_overlapping_exclusions_rejected(self):
        self.doc['scope']['end_ms'] = 2000
        self.frozen['exclusions'] = [dict(start_ms=1500, end_ms=1700, actor=1, kind='attack_hit', reason='occlusion'),
                                     dict(start_ms=1700, end_ms=1800, actor=1, kind='attack_hit', reason='occlusion')]
        self.invoke('invalid')

    def test_video_source_needs_real_provenance_and_media(self):
        self.frozen['source_kind'] = 'video'
        self.doc['source'] = {'kind': 'video', 'set': 'synthetic', 'patch': 'v01', 'url': 'https://example.invalid', 'rights': 'test', 'annotator': 'test', 'sha256': '0' * 64}
        self.invoke('invalid')


if __name__ == '__main__':
    unittest.main()
