"""Reproduce the pinned 12-stream diagnostic and its supplemental probes without replay data."""
from pathlib import Path
from hashlib import sha256
import json
import tempfile

from runner_recovery_metrics import evaluate_recovery_stream as evaluate, evaluate_recovery_rows as multi


def evt(i,**kw):
    return dict(frame=i,captureMonotonicSeconds=i*.5,**kw)

anchor = evt(0,augmentOutcome=dict(status="panel_resolved"))
def report(xs, labels=None):
    return evaluate(xs,eye_labels=labels or {})

def check(tag,events,labels=None):
    try:
        x=report(events,labels)
    except ValueError as err:
        if tag!='malformed_receipt' or "confirmed" not in str(err):raise
        return {'name':tag,'rejected':True}
    ep=x['episodes'][0] if x['episodes'] else {}
    v=ep.get('verified',{})
    run=ep.get('runner',{})
    f=x['false_openings']
    return dict(name=tag,runner_home=run.get('home_planning_t_s'),
        verified_home=v.get('home_planning_t_s'),verified_decision=v.get('valid_decision_t_s'),
        verified_dispatch=v.get('first_dispatch_t_s'),verified_receipt=v.get('first_receipt_confirmed'),
        runner_receipt=run.get('first_receipt_confirmed'),runner_receipt_time=run.get('first_receipt_t_s'),
        recovered=x['episodes_verified_recovered_decision'],receipt_count=x['episodes_verified_received_receipt'],ok_count=x['episodes_verified_confirmed_receipt'],
        lost=x['rounds_lost_control'],voluntary=x['blocking_counts']['voluntary_hold'],
        abstain=x['blocking_counts']['abstain'],runner=x['episodes_runner_decided'],
        valid_aug=x['dispatch_counts']['valid_augment_dispatches'],**f)
act=dict(proposal='buy_1')
choose=evt(1,missing='augment_choice_screen',decisionSource='augment_visible_fallback',augmentPlan={'status':'planned','gesture':{'action':'choose','target':'augment:1','executed':True}},executed=True)
p=[
 check("valid_aug", [choose], {'1':'bang_loi'}),
 check("wrong_shop_on_augment", [dict(choose,decisionSource='checkpoint',shopPlan={'status':'planned','gesture':{'action':'buy','target':'shop:1','executed':True}},augmentPlan=None)], {'1':'bang_loi'}),
 check("blocked_while_waiting", [anchor,evt(1,planningBlocked='view_unverified',executed=True),evt(2,decision=act)],{'2':'chuan_bi'}),
 check("combat_only", [anchor,evt(1,roundId='3-2',missing='phase_unverified')],{'1':'giao_tranh'}),
 check("abstain", [anchor,evt(1,roundId='3-2',missing='phase_unverified'),evt(2,roundId='3-2',decision={'proposal':'abstain'})],{'1':'chuan_bi','2':'chuan_bi'}),
 check("wait_after_home", [anchor,evt(1,missing='phase_unverified'),evt(2,recovery={'status':'waiting'},decision=act)],{'1':'chuan_bi'}),
 check("combat_dispatch", [anchor,evt(1,decision=act,executed=True,roundId='3-2')],{'1':'giao_tranh'}),
 check("missing_receipt_confirmed", [anchor,evt(1,decision=act,executed=True),evt(2,liveReceipt={'actionFrame':1})]),
 check("explicit_negative", [anchor,evt(1,decision=act,executed=True),evt(2,liveReceipt={'actionFrame':1,'confirmed':False})]),
 check("malformed_receipt", [anchor,evt(1,decision=act,executed=True),evt(2,liveReceipt={'actionFrame':1,'confirmed':"false"})]),
 check("positive_control", [anchor,evt(1,decision=act,executed=True),evt(2,liveReceipt={'actionFrame':1,'confirmed':True})],{'1':'chuan_bi'}),
 check("same_frame", [dict(anchor,decision=act)],{'0':'chuan_bi'}),
]

idx={r['name']:r for r in p}
def expect(tag,**expected):
    for k,v in expected.items():assert idx[tag][k]==v,(tag,k,idx[tag][k],v)
assert len(idx)==12
expect('valid_aug',valid_aug=1,forbidden_frame_dispatches=0,phase_false_open_dispatches=0)
expect('wrong_shop_on_augment',valid_aug=0,forbidden_frame_dispatches=1,phase_false_open_dispatches=1)
expect('combat_only',lost=0,recovered=0)
expect('abstain',abstain=1,voluntary=0,lost=1,recovered=0)
expect('wait_after_home',recovered=0,runner=0)
expect('combat_dispatch',recovered=0,phase_false_open_dispatches=1)
expect('missing_receipt_confirmed',runner_receipt=None,runner_receipt_time=1)
expect('explicit_negative',runner_receipt=False,runner_receipt_time=1)
expect('malformed_receipt',rejected=True)
expect('positive_control',runner_receipt=True,verified_receipt=True,recovered=1)
expect('same_frame',runner=0,recovered=0)
expect('blocked_while_waiting',recovered=1)
extra={}
for reason in ['view_unverified','phase_unverified']:
    ev=evt(1,planningBlocked=reason,shopPlan={'status':'waiting'})
    extra[reason]=check(reason,[anchor,ev,evt(2,decision=act)],{'2':'chuan_bi'})
    extra[reason+'_action']=check(reason,[anchor,evt(1,missing='phase_unverified'),dict(ev,frame=2,captureMonotonicSeconds=1.,decision=act,executed=True)],{'1':'chuan_bi','2':'chuan_bi'})
for val in [False,None,True]:
    extra['receipt_'+str(val)]=check(str(val),[anchor,evt(1,decision=act,executed=True),evt(2,liveReceipt={'actionFrame':1,'confirmed':val})],{'1':'chuan_bi'})
extra['unclear']=check('unclear',[anchor,evt(1,decision=act,executed=True)],{'1':'khong_ro'})
extra['blocked_unclear']=check('blocked_unclear',[anchor,evt(1,missing='phase_unverified',executed=True)],{'1':'khong_ro'})

assert idx['blocked_while_waiting']['forbidden_frame_dispatches']==1
for reason in ('view_unverified','phase_unverified'):
    assert extra[reason]['runner_home']==1
    assert extra[reason+'_action']['recovered']==0 and extra[reason+'_action']['forbidden_frame_dispatches']==1
for val in [False,None,True]:
    assert extra['receipt_'+str(val)]['receipt_count']==1
    assert extra['receipt_'+str(val)]['ok_count']==int(val is True)
assert not extra['unclear']['recovered']
with tempfile.TemporaryDirectory() as tmp:
    manifest=Path(tmp)/'fake.json'
    manifest.write_bytes(b'{"synthetic":true}\n')
    opts=dict(dataset_kind='dev_replay',manifest_path=manifest,expected_manifest_sha256=sha256(manifest.read_bytes()).hexdigest())
    def test(name,events,labels,links,row=None):
        try:
            x=evaluate(events,eye_labels=labels,frame_to_label_key=links,row=row,**opts)
        except ValueError as err:
            extra[name]={'rejected':True}
        else:
            extra[name]={**x['key_alignment'],'verified':x['eye_accounting']['eye_verified_frames'],'recovered':x['episodes_verified_recovered_decision']}
    fake={'900:1':'chuan_bi'}
    no_id={'captureMonotonicSeconds':1,'decision':act}
    test('missing_id',[anchor,no_id],fake,{1:'900:1'},900)
    e1=dict(no_id,frame=1)
    test('empty_labels',[anchor,e1],{},{},900)
    test('reused_key',[anchor,e1],fake,{0:'900:1',1:'900:1'},900)
    test('normal',[anchor,e1],fake,{1:'900:1'},900)
    test('duplicate_id',[anchor,dict(no_id,frame=0)],fake,{0:'900:1'},900)
    assert all(extra[k].get('rejected') for k in ('missing_id','reused_key','duplicate_id'))
    assert extra['normal']['matched_events']==1 and extra['empty_labels']['unmatched_events']==2
    labels={'900:1':'bang_loi','901:1':'chuan_bi'}
    test('cross_explicit',[anchor,e1],labels,{0:'900:1',1:'901:1'},900)
    test('cross_implicit',[anchor,e1],labels,{0:'900:1',1:'901:1'})
    test('key_alias',[anchor,e1],{'900:1':'chuan_bi','900:01':'chuan_bi'},{0:'900:1',1:'900:01'},900)
    y=multi([dict(e1,row=900),dict(e1,row=901)],eye_labels=labels,frame_to_label_key_by_row={900:{1:'900:1'},901:{1:'901:1'}},**opts)
    assert y['rows_evaluated']==2 and all(a['key_alignment']['matched_events']==1 for a in y['by_row'].values())
    extra['two_rows']=y['rows_evaluated']
for action_id in [True,1.0,1,2]:
    key='actionFrame_'+repr(action_id)
    try:
        extra[key]=check(key,[anchor,evt(1,decision=act,executed=True),evt(2,planningBlocked='phase_unverified',liveReceipt={'actionFrame':action_id,'confirmed':True})],{'1':'chuan_bi'})
    except ValueError:extra[key]={'rejected':True}
assert all(extra[k].get('rejected') for k in ('cross_explicit','cross_implicit','key_alias','actionFrame_True','actionFrame_1.0'))
assert extra['actionFrame_1']['ok_count']==1 and extra['actionFrame_2']['ok_count']==0
out=json.dumps(dict(original=p,extra=extra),sort_keys=True,separators=(',',':')).encode()

digest = sha256(out).hexdigest()
print("SHA-256 of canonical synthetic report", digest)
if digest != "856e655106087222fa6dc9d4da26d0c8b226c498eccaad442ebb7552cee7f105":
    raise SystemExit("Synthetic report differs from the pinned result")
