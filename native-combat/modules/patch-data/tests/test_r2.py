"""Frozen A05-R2 expectations against the unchanged 0dfb2bae validator."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import patch_data as pd
from synthetic import make_pack, SOURCE

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / 'schema-r2.json').read_text())
ROWS = json.loads(SOURCE.read_text())
IDENTITY = dict(set='SYNTHETIC-R2', patch='R2-TEST-1', build='TEST-BUILD-1', mode='TEST', region='TEST')


def field(p, g, k):
    return next(iter(p['records'][g].values()))[k]


def unknown(f):
    f.update(value=None, status='unknown', confidence_bp=0, reason='Not observed')


def rec(p, g):
    return next(iter(p['records'][g].values()))


class Fields(unittest.TestCase):
    pass


def field_test(g, k, rule, action):
    def test(self):
        p = make_pack()
        f = field(p, g, k)
        if action == 'known':
            pd.validate(p)
            self.assertEqual(f['value'], next(iter(ROWS[g].values()))[k])
            self.assertEqual(f['status'], 'known')
        elif action == 'unknown':
            unknown(f)
            pd.validate(p)
            self.assertIsNone(pd.verify(pd.seal(p))['records'][g][next(iter(p['records'][g]))][k]['value'])
        else:
            if action == 'missing': del rec(p,g)[k]
            elif action == 'bad_type':
                f['value'] = (1 if rule == 'bool' else True if rule in ('int','uint','positive','bp') else {'bad':1})
            elif action == 'unknown_value': unknown(f); f['value'] = 0
            elif action == 'unknown_confidence': unknown(f); f['confidence_bp'] = 1
            elif action == 'unknown_reason': unknown(f); f['reason'] = ' '
            with self.assertRaises(pd.ValidationError): pd.validate(p)
    return test


# Each generated unittest method is a separate test (not a subtest count).
for group, fields in SPEC['groups'].items():
    for key, rule in fields.items():
        for action in ('known','unknown','missing','bad_type','unknown_value','unknown_confidence','unknown_reason'):
            setattr(Fields, f'test_{group}_{key}_{action}', field_test(group,key,rule,action))


class Contract(unittest.TestCase):
    def setUp(self):
        self.p = make_pack()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def reject(self, fn):
        fn(self.p)
        with self.assertRaises(pd.ValidationError): pd.validate(self.p)

    def test_fixture_covers_39(self):
        self.assertEqual(len(ROWS),9)
        self.assertEqual(sum(len(v) for v in SPEC['groups'].values()),39)
        self.assertEqual({g:set(next(iter(v.values()))) for g,v in ROWS.items()}, {g:set(v) for g,v in SPEC['groups'].items()})
        self.assertEqual(pd.coverage(self.p)['stars']['statuses'],dict(unknown=0,candidate=0,known=13,verified=0))
        self.assertTrue(all(not g['inventory_complete'] for g in pd.coverage(self.p).values()))

    def test_cross_patch_source(self): self.reject(lambda p:p['sources']['r2-source']['identity'].update(patch='OTHER'))
    def test_cross_build_source(self): self.reject(lambda p:p['sources']['r2-source']['identity'].update(build='OTHER'))
    def test_unknown_patch(self): self.reject(lambda p:p['identity'].update(patch='UNKNOWN'))
    def test_null_patch(self): self.reject(lambda p:p['identity'].update(patch=None))
    def test_latest_patch(self): self.reject(lambda p:p['identity'].update(patch='LATEST'))
    def test_missing_pin(self): self.reject(lambda p:p['pin'].update(reference=''))
    def test_missing_field_source(self): self.reject(lambda p:field(p,'roster','name').update(source='missing'))
    def test_missing_locator(self): self.reject(lambda p:field(p,'roster','name').update(locator=''))
    def test_missing_source_rights(self): self.reject(lambda p:p['sources']['r2-source'].pop('rights'))
    def test_blank_rights(self): self.reject(lambda p:p['sources']['r2-source'].update(rights=' '))
    def test_bad_capture_date(self): self.reject(lambda p:p['sources']['r2-source'].update(captured='2026-02-30'))
    def test_latest_source_version(self): self.reject(lambda p:p['sources']['r2-source'].update(version='latest'))
    def test_latest_source_url(self): self.reject(lambda p:p['sources']['r2-source'].update(url='https://example.invalid/latest/data'))
    def test_url_credentials(self): self.reject(lambda p:p['sources']['r2-source'].update(url='https://x:y@example.invalid/v1'))
    def test_url_query(self): self.reject(lambda p:p['sources']['r2-source'].update(url='https://example.invalid/v1?token=test'))
    def test_source_hash_syntax(self): self.reject(lambda p:p['sources']['r2-source'].update(sha256='0'*63))
    def test_synthetic_source_kind_mismatch(self): self.reject(lambda p:p['sources']['r2-source'].update(kind='official'))
    def test_verified_requires_observation(self): self.reject(lambda p:field(p,'stars','hp_m').update(status='verified'))
    def test_candidate_requires_reason(self): self.reject(lambda p:field(p,'stars','hp_m').update(status='candidate',reason=''))
    def test_known_confidence_bool(self): self.reject(lambda p:field(p,'stars','hp_m').update(confidence_bp=True))
    def test_known_confidence_zero(self): self.reject(lambda p:field(p,'stars','hp_m').update(confidence_bp=0))
    def test_known_confidence_above_bound(self): self.reject(lambda p:field(p,'stars','hp_m').update(confidence_bp=10001))
    def test_positive_zero(self): self.reject(lambda p:field(p,'stars','hp_m').update(value=0))
    def test_unsigned_negative(self): self.reject(lambda p:field(p,'stars','ad_m').update(value=-1))
    def test_int_above_bound(self): self.reject(lambda p:field(p,'stars','ad_m').update(value=1000000001))
    def test_int_below_bound(self): self.reject(lambda p:field(p,'stars','armor').update(value=-1000000001))
    def test_int_bounds_inclusive(self):
        field(self.p,'stars','armor')['value']=-1000000000
        field(self.p,'stars','ad_m')['value']=1000000000
        pd.validate(self.p)
    def test_bp_above_bound(self): self.reject(lambda p:field(p,'stars','crit_bp').update(value=10001))
    def test_bp_bounds_inclusive(self):
        for n in (0,10000):
            field(self.p,'stars','crit_bp')['value']=n; pd.validate(self.p)
    def test_float_api(self): self.reject(lambda p:field(p,'stars','hp_m').update(value=100000.0))
    def test_list_bool(self): self.reject(lambda p:field(p,'shop_odds','odds_bp').update(value=[True,9999]))
    def test_dangling_ref(self): self.reject(lambda p:field(p,'stars','champion_id').update(value='absent'))
    def test_dangling_list_ref(self): self.reject(lambda p:field(p,'roster','trait_ids').update(value=['absent']))
    def test_duplicate_list_ref(self): self.reject(lambda p:field(p,'roster','trait_ids').update(value=['r2-trait','r2-trait']))
    def test_duplicate_recipe_ref_allowed(self):
        # A recipe may use two copies of one component; fixture IDs are arbitrary.
        row=copy.deepcopy(rec(self.p,'items')); row['recipe_ids']['value']=['r2-item','r2-item']
        self.p['records']['items']['r2-composite']=row; pd.validate(self.p)
    def test_duplicate_logical_stars(self): self.reject(lambda p:p['records']['stars'].update(duplicate=copy.deepcopy(rec(p,'stars'))))
    def test_duplicate_logical_pool(self): self.reject(lambda p:p['records']['pool'].update(duplicate=copy.deepcopy(rec(p,'pool'))))
    def test_duplicate_logical_levels(self): self.reject(lambda p:p['records']['levels'].update(duplicate=copy.deepcopy(rec(p,'levels'))))
    def test_duplicate_logical_shop(self): self.reject(lambda p:p['records']['shop_odds'].update(duplicate=copy.deepcopy(rec(p,'shop_odds'))))
    def test_mana_start_exceeds_cap(self): self.reject(lambda p:field(p,'stars','mana_start_m').update(value=50001))
    def test_zero_pool_shop(self): self.reject(lambda p:field(p,'pool','copies').update(value=0))
    def test_nonshop_positive_pool(self): self.reject(lambda p:field(p,'roster','shop_eligible').update(value=False))
    def test_nonshop_zero_pool_valid(self):
        field(self.p,'roster','shop_eligible')['value']=False; field(self.p,'pool','copies')['value']=0; pd.validate(self.p)
    def test_shop_zero_cost(self): self.reject(lambda p:field(p,'roster','cost').update(value=0))
    def test_shop_sum(self): self.reject(lambda p:field(p,'shop_odds','odds_bp').update(value=[7000,2999]))
    def test_shop_lengths(self): self.reject(lambda p:field(p,'shop_odds','odds_bp').update(value=[10000]))
    def test_shop_cost_order(self): self.reject(lambda p:field(p,'shop_odds','costs').update(value=[2,1]))
    def test_shop_cost_duplicate(self): self.reject(lambda p:field(p,'shop_odds','costs').update(value=[1,1]))
    def test_trait_threshold_order(self): self.reject(lambda p:field(p,'traits','thresholds').update(value=[4,2]))
    def test_ability_owner_mismatch(self):
        self.p['records']['roster']['other']=copy.deepcopy(rec(self.p,'roster'))
        self.p['records']['roster']['other']['ability_ids']['value']=[]
        self.reject(lambda p:field(p,'abilities','champion_id').update(value='other'))
    def test_inventory_missing_parent(self):
        self.p['records']['stars'].clear(); self.reject(lambda p:p['inventory']['stars'].update(value=True))
    def test_param_allowed(self):
        f=copy.deepcopy(field(self.p,'abilities','name')); f['value']=[1,2]
        rec(self.p,'abilities')['param.damage_m']=f; pd.validate(self.p)
    def test_param_bad_type(self):
        f=copy.deepcopy(field(self.p,'abilities','name')); f['value']=1.5
        self.reject(lambda p:rec(p,'abilities').update({'param.damage_m':f}))
    def test_duplicate_json_key(self):
        a=self.d/'x.json'; a.write_text('{"outer":{"a":1,"a":2}}')
        with self.assertRaises(pd.ValidationError): pd.read_json(a)
    def test_json_float_and_constants(self):
        a=self.d/'x.json'
        for raw in ('1.0','1e2','NaN','Infinity','-Infinity'):
            with self.subTest(raw=raw):
                a.write_text('{"a":'+raw+'}')
                with self.assertRaises(pd.ValidationError): pd.read_json(a)
    def test_hash_canonical_and_stable(self):
        e=pd.seal(self.p)
        expected=hashlib.sha256(json.dumps(self.p,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')).hexdigest()
        self.assertEqual(e['sha256'],expected)
        self.assertEqual(pd.seal(dict(reversed(list(self.p.items()))))['sha256'],expected)
    def test_seal_isolation(self):
        e=pd.seal(self.p); field(self.p,'roster','name')['value']='Changed'
        self.assertEqual(field(pd.verify(e),'roster','name')['value'],'Synthetic Unit')
    def test_verify_isolation(self):
        e=pd.seal(self.p); q=pd.verify(e); field(q,'roster','name')['value']='Changed'
        self.assertEqual(field(pd.verify(e),'roster','name')['value'],'Synthetic Unit')
    def test_mutation_rejected(self):
        e=pd.seal(self.p); field(e['payload'],'roster','name')['value']='Changed'
        with self.assertRaises(pd.ValidationError): pd.verify(e)
    def test_external_hash_rejects_reseal(self):
        h=pd.seal(self.p)['sha256']; field(self.p,'roster','name')['value']='Changed'
        with self.assertRaises(pd.ValidationError): pd.verify(pd.seal(self.p),expected_sha256=h)
    def test_consumer_identity_pin(self):
        with self.assertRaises(pd.ValidationError): pd.verify(pd.seal(self.p),expected_identity=dict(IDENTITY,build='WRONG'))
    def test_source_file(self):
        e=pd.seal(self.p); self.assertEqual(pd.verify_source_file(e,'r2-source',SOURCE),hashlib.sha256(SOURCE.read_bytes()).hexdigest())
        a=self.d/'wrong'; a.write_bytes(SOURCE.read_bytes()+b'x')
        with self.assertRaises(pd.ValidationError): pd.verify_source_file(e,'r2-source',a)
        with self.assertRaises(pd.ValidationError): pd.verify_source_file(e,'missing',SOURCE)
    def test_consumer_unknown(self):
        unknown(field(self.p,'stars','hp_m'))
        with self.assertRaises(pd.ValidationError): pd.require_field(pd.seal(self.p),IDENTITY,'stars','r2-star','hp_m',allow_synthetic=True)
    def test_consumer_synthetic_opt_in(self):
        e=pd.seal(self.p)
        with self.assertRaises(pd.ValidationError): pd.require_field(e,IDENTITY,'roster','r2-unit','cost')
        self.assertEqual(pd.require_field(e,IDENTITY,'roster','r2-unit','cost',allow_synthetic=True),1)
    def test_consumer_nonboolean_synthetic_opt_in(self):
        # Explicit consent must be boolean True, not truthiness of external config strings.
        with self.assertRaises((pd.ValidationError,TypeError)):
            pd.require_field(pd.seal(self.p),IDENTITY,'roster','r2-unit','cost',allow_synthetic='false')
    def test_consumer_candidate_opt_in(self):
        field(self.p,'roster','cost').update(status='candidate',reason='Hypothesis')
        e=pd.seal(self.p)
        with self.assertRaises(pd.ValidationError): pd.require_field(e,IDENTITY,'roster','r2-unit','cost',allow_synthetic=True)
        self.assertEqual(pd.require_field(e,IDENTITY,'roster','r2-unit','cost',allow_synthetic=True,allow_candidate=True),1)
    def test_consumer_nonboolean_candidate_opt_in(self):
        field(self.p,'roster','cost').update(status='candidate',reason='Hypothesis')
        with self.assertRaises((pd.ValidationError,TypeError)):
            pd.require_field(pd.seal(self.p),IDENTITY,'roster','r2-unit','cost',allow_synthetic=True,allow_candidate='false')
    def test_consumer_missing_identity(self):
        with self.assertRaises(pd.ValidationError): pd.require_field(pd.seal(self.p),None,'roster','r2-unit','cost',allow_synthetic=True)
    def test_diff_unknown_distinct(self):
        b=copy.deepcopy(self.p); unknown(field(b,'roster','cost'))
        changed={x['path']:x for x in pd.diff(self.p,b)}
        x=changed['records/roster/r2-unit/cost/value']; self.assertEqual((x['before'],x['after']),(1,None)); self.assertTrue(x['after_present'])
    def cli(self,*args):
        return subprocess.run([sys.executable,str(ROOT/'patch_data.py'),*map(str,args)],cwd=ROOT,capture_output=True,text=True)
    def test_cli_synthetic_and_no_overwrite(self):
        a=self.d/'pack.json'; r=self.cli('synthetic',a); self.assertEqual(r.returncode,0,r.stderr+r.stdout)
        original=a.read_bytes(); self.assertEqual(self.cli('synthetic',a).returncode,1); self.assertEqual(a.read_bytes(),original)
        e=json.loads(original); self.assertEqual(self.cli('validate',a,'--sha256',e['sha256']).returncode,0)
        self.assertEqual(self.cli('validate',a,'--sha256','0'*64).returncode,1)
        self.assertEqual(self.cli('source-check',a,'r2-source',SOURCE).returncode,0)
        self.assertEqual(self.cli('coverage',a).returncode,0)
        self.assertEqual(json.loads(self.cli('diff',a,a).stdout),[])
    def test_cli_seal_invalid_does_not_write(self):
        a=self.d/'input.json'; b=self.d/'out.json'; a.write_text('{"a":1,"a":2}')
        self.assertEqual(self.cli('seal',a,b).returncode,1); self.assertFalse(b.exists())
    def test_cli_seal_preserves_existing(self):
        a=self.d/'input.json'; b=self.d/'out.json'; a.write_text(json.dumps(self.p)); b.write_bytes(b'keep')
        self.assertEqual(self.cli('seal',a,b).returncode,1); self.assertEqual(b.read_bytes(),b'keep')
    def test_cli_missing_file(self): self.assertEqual(self.cli('validate',self.d/'missing').returncode,1)
    def test_cli_usage(self): self.assertEqual(self.cli().returncode,2)
