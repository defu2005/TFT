"""Offline wire-schema acceptance tests. Synthetic examples only."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
import tempfile
import sys
import unittest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / 'contracts/v1'
H = 'a' * 64
PATCH = dict(set='synthetic', patch='test', patch_sha256=H)
IDENTITY = dict(contract_version='1.0', patch=PATCH, contract_sha256=H,
                model_version='candidate-test', config_sha256=H, input_sha256=H, seed='18446744073709551615')
ROUND = dict(stage=2, round=1, phase='planning', now_ms=100, deadline_ms=1000)
OWN = dict(hp=100, level=5, xp=0, gold=37, shop_locked=False, board=[], bench=[], shop=[], inventory=[], augment_ids=[], augment_choices=[])
OPP = dict(player_id=1, hp=None, level=None, gold_band=dict(observed_at_ms=90,value=dict(lower=30,upper=39)), board=None, bench=None, trait_ids=None, augment_ids=None)
OBS = dict(schema='tft.player.observation.v1', contract_version='1.0', patch=PATCH, contract_sha256=H,
           lobby_id='synthetic', observation_id='7', player_id=0, round=ROUND, own=OWN, opponents=[OPP], legal_actions=[dict(action_id=0,kind='roll',args=[])])
DAMAGE = dict(raw_mhp=100000, mitigated_mhp=50000, displayed_mhp=None, absorbed_mhp=20000, hp_before_mhp=70000,
              hp_after_mhp=40000, hp_delta_mhp=-30000, overkill_mhp=0, shield_before_mhp=20000, shield_after_mhp=0)
EVENT = dict(schema='tft.combat.event.v1', event_id=1, key=dict(time_ms=200,phase=0,sequence=1),kind='attack_hit', actor=1,target=2,
             cause_event_id=None, damage_kind='physical',damage=DAMAGE,health=None,critical=False,actor_mana_m=0,target_mana_m=None,actor_cell=None,target_cell=None,effect_id=None)
RESULT = dict(outcome='timeout', winner=None,end_ms=30000,processed_events=20,survivors=[],error_detail=None)
TRACE = dict(schema='tft.combat.trace.v1',identity=IDENTITY,trace_sha256=H,event_count=1,result=RESULT)
PACK = dict(schema='tft.patch.v1',contract_version='1.0',contract_sha256=H,set='synthetic',patch='test',records=[dict(category='champion',content_id='synthetic-a',mechanic_status='candidate',fields={'hp':dict(status='unknown',value=None,provenance=[])})])
LOBBY = dict(schema='tft.lobby.snapshot.v1',identity=IDENTITY,lobby_id='synthetic',round=ROUND,players=[dict(player_id=i,state=OWN,rank=None) for i in range(8)],pool=[dict(champion_id='synthetic-a',total=10,available=8,reserved=1,owned=1)])

class SchemaTests(unittest.TestCase):
    def validator(self, name):
        files = [CONTRACT / f'{n}.schema.json' for n in ('common','trace','patch','lobby','observation')]
        for p in files:
            self.assertTrue(p.is_file(), f'contract schema missing: {p.name}')
        schemas = [json.loads(p.read_text()) for p in files]
        for s in schemas: Draft202012Validator.check_schema(s)
        registry = Registry().with_resources((s['$id'],Resource.from_contents(s)) for s in schemas)
        return Draft202012Validator(schemas[[p.stem for p in files].index(name+'.schema')], registry=registry)

    def reject(self, name, doc):
        self.assertTrue(list(self.validator(name).iter_errors(doc)), 'invalid wire object accepted')

    def test_all_documents_valid(self):
        for name, doc in [('observation',OBS),('trace',EVENT),('trace',TRACE),('patch',PACK),('lobby',LOBBY)]:
            with self.subTest(name=name): self.validator(name).validate(doc)

    def test_valid_input_and_action(self):
        unit=dict(unit_id=1,team=0,champion_id='synthetic-a',stars=1,cell=dict(col=0,row=0),hp_m=100000,max_hp_m=100000,shield_m=0,ad_m=10000,armor=0,mr=0,range=1,attack_period_ms=1000,windup_ms=200,move_ms=200,crit_bp=0,crit_mult_bp=14000,mana_m=0,mana_cap_m=0,mana_attack_m=0,mana_hit_m=0,ability_id=None,item_ids=[],trait_ids=[],effect_ids=[])
        other=copy.deepcopy(unit);other.update(unit_id=2,team=1,cell=dict(col=1,row=0))
        doc=dict(schema='tft.combat.input.v1',identity=IDENTITY,board_cols=7,board_rows=8,max_ms=30000,units=[unit,other])
        self.validator('trace').validate(doc)
        action=dict(schema='tft.lobby.action.v1',contract_version='1.0',lobby_id='synthetic',player_id=0,observation_id='7',action_id=0)
        self.validator('lobby').validate(action)
        step=dict(schema='tft.lobby.step.v1',accepted=True,terminated=False,truncated=False,error=None,observation=OBS)
        self.validator('lobby').validate(step)

    def test_unknown_version(self):
        doc=copy.deepcopy(OBS);doc['contract_version']='2.0';self.reject('observation',doc)

    def test_hidden_opponent_gold_and_shop(self):
        for key,value in [('gold',37),('shop',[]),('pool',{}),('seed','42')]:
            doc=copy.deepcopy(OBS);doc['opponents'][0][key]=value;self.reject('observation',doc)

    def test_hidden_root_seed(self):
        doc=copy.deepcopy(OBS);doc['seed']='42';self.reject('observation',doc)

    def test_action_arity(self):
        doc=copy.deepcopy(OBS);doc['legal_actions'][0]['args']=[1];self.reject('observation',doc)

    def test_uint64_wire_precision(self):
        for value in [18446744073709551615,'18446744073709551616','01','-1','0\n']:
            doc=copy.deepcopy(TRACE);doc['identity']['seed']=value;self.reject('trace',doc)

    def test_timeout_cannot_win(self):
        doc=copy.deepcopy(TRACE);doc['result']['winner']=0;self.reject('trace',doc)

    def test_damage_target_required(self):
        doc=copy.deepcopy(EVENT);doc['target']=None;self.reject('trace',doc)

    def test_unknown_patch_value_not_default(self):
        doc=copy.deepcopy(PACK);doc['records'][0]['fields']['hp']['value']=0;self.reject('patch',doc)
        doc=copy.deepcopy(PACK);doc['records'][0]['fields']['hp']['status']='candidate';self.reject('patch',doc)
        doc['records'][0]['fields']['hp']['value']=0;self.reject('patch',doc)

    def test_lobby_requires_eight(self):
        doc=copy.deepcopy(LOBBY);doc['players'].pop();self.reject('lobby',doc)

    def test_step_result_no_dual_end(self):
        doc=dict(schema='tft.lobby.step.v1',accepted=True,terminated=True,truncated=True,error=None,observation=None);self.reject('lobby',doc)

    def test_freeze_hash(self):
        script=ROOT/'integration/contract_hash.py';self.assertTrue(script.is_file(),'contract hash verifier missing')
        r=subprocess.run([sys.executable,str(script),'--verify'],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr+r.stdout)

    def test_freeze_hash_tamper(self):
        script=ROOT/'integration/contract_hash.py'
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'contract';shutil.copytree(CONTRACT,target)
            with (target/'types.hpp').open('ab') as f: f.write(b'\n// tampered\n')
            r=subprocess.run([sys.executable,str(script),'--directory',str(target),'--verify'],capture_output=True,text=True)
            self.assertNotEqual(r.returncode,0,'changed contract accepted')

if __name__=='__main__': unittest.main()
