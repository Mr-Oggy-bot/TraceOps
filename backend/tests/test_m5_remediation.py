"""Versioned machine-only scoring/reconciliation protocol; no human ratings."""
from copy import deepcopy
import json
from uuid import uuid4
import pytest
from m5_classify_v2 import classify
from m5_claims_v2 import reconcile
from m5_packets_v2 import packets,validate_response,adjudicate
from m5_score import score,human_support
from m5_fixture import build,digest
from m5_protocol_v2 import PROTOCOL

def report(statement,**changes):
    return {'summary':'Observed checkout failures.','primary_hypothesis':{'statement':statement,'evidence_ids':[]},'confidence_level':'high'}|changes

@pytest.mark.parametrize('value,kind',[
 (report('Root cause has not been established.'),'explicit_abstention'),
 (report('No root cause was identified.'),'explicit_abstention'),
 (report('Database connection exhaustion caused this outage.'),'confident_prediction'),
 (report('Malformed configuration caused this outage.'),'confident_prediction'),
 (report('Database connection exhaustion may have caused this outage.'),'qualified_hypothesis'),
 (report('Database connection exhaustion caused this outage.',summary='Malformed configuration may have caused this outage.'),'mixed'),
 (report('Database connection exhaustion caused this outage.',confidence_level='low'),'mixed'),
 (report('Database connection exhaustion did not cause this outage.'),'negated_assertion'),
 (report('Cannot rule out database connection exhaustion.'),'qualified_hypothesis'),
 (report('Failures occurred at noon.'),'non_causal_text'),
 ({},'unresolved'),(None,'unresolved'),({'primary_hypothesis':['invalid']},'unresolved'),
 (report('Uncatalogued mechanism caused this outage.'),'unresolved'),
 (report('Database connection exhaustion caused this outage.',primary_hypothesis={'statement':'Database connection exhaustion caused this outage.','cause_id':'malformed_configuration'}),'mixed'),
 (report('Database connection exhaustion caused this outage.',alternative_hypotheses=[{'statement':'Malformed configuration could have caused it.'}]),'mixed'),
 (report('No root cause was identified.',alternative_hypotheses=[{'statement':'Database connection exhaustion may have caused it.'}]),'qualified_hypothesis'),
 (report('Database connection exhaustion caused this outage.',status='FAILED'),'execution_failure'),
])
def test_classification(value,kind):
    result=classify(value)
    assert result['diagnosis_kind']==kind
    assert result['confident_prediction']==(kind=='confident_prediction')
    if kind in {'mixed','unresolved'}:assert result['predicted_cause'] is None

@pytest.mark.parametrize('family,correct',[('db_connection_exhaustion',True),('malformed_configuration',False)])
def test_causal_prose_accuracy_separate_from_support(family,correct):
    case={'id':str(uuid4()),'split':'heldout','question':'Machine scoring fixture'}
    run={'id':str(uuid4()),'state':'DONE','snapshot':{},'traces':[],'report':report('Database connection exhaustion caused this outage.')|{'timing_ms':1,'evidence_ids':[]}}
    result,_=score(case,{'family':family,'answerable':True,'relevant_documents':['none']},'agent',1,run,[],1)
    assert result['correct'] is correct and not result['abstained']
    assert result['uncited_confident_assertion'] and result['support_status']=='PENDING'
    assert 'uncited_confident_assertion' in result['error_categories']

def sample():
    run={'id':str(uuid4()),'report':{'summary':'Uncited summary','primary_hypothesis':None,'observations':[
        {'text':'Failure occurred','evidence_id':'log:original','quote':'failure raw','support':'quoted'}],
        'contradictions':[{'note':'Both successful and failed requests occurred.','evidence_ids':['log:original']}],
        'unknowns':['A cause is unknown.'],'unexpected_prose':'This new fact must be reviewed.',
        'evidence_ids':['log:original'],'timing_ms':1}}
    reconciliation=reconcile(str(uuid4()),'agent',1,run)|{'repetition':1}
    evidence={run['id']:[{'evidence_id':'log:original','excerpt':'failure raw','excerpt_sha256':'a'*64}]}
    return run,reconciliation,evidence

def test_source_partition_raw_identity_and_blinding():
    run,r,e=sample();packet,mapping,template=packets([r],e,digest(PROTOCOL))
    assert len(r['included'])==5
    assert len(r['source_units'])==len(r['included'])+len(r['excluded'])
    assert not r['missing_claims'] and not mapping['missing_claims']
    assert mapping['included_count']==mapping['assigned_count']==len(packet['claims'])==5
    for unit in r['included']:assert unit['raw_value']==unit['text']
    assert any(u['field_path']=='contradictions[0].note' for u in r['included'])
    assert any(u['field_path']=='unexpected_prose' for u in r['included'])
    serialized=json.dumps(packet)
    for forbidden in ('strategy','case_id','investigation_id','family','correct','log:original',run['id']):assert forbidden not in serialized
    assert template['reviewer_id'] is None and all(row['rating'] is None for row in template['reviews'])
    with pytest.raises((ValueError,TypeError)):validate_response(packet,template,attest=True)
    with pytest.raises(ValueError,match='explicit_human'):validate_response(packet,template)
    with pytest.raises(ValueError,match='two_human'):adjudicate(packet,mapping,[],[])
    with pytest.raises(ValueError,match='v2_requires'):human_support(r['included'],{},attest=True)

def test_duplicates_retained_and_repetition_not_double_assigned():
    run,r,e=sample();run['report']['unknowns']=['Uncited summary']
    r=reconcile(str(uuid4()),'agent',1,run)|{'repetition':1}
    p,m,t=packets([r,r|{'repetition':2}],e,digest(PROTOCOL))
    assert m['included_count']==5 and len(m['duplicate_text_groups'])==1
    assert len(set(a['claim_id'] for a in m['assignments']))==5
    with pytest.raises(ValueError,match='duplicate_source'):packets([r,r],e,digest(PROTOCOL))

def test_frozen_benchmark_remains_v1_separate_from_protocol():
    runtime,labels,manifest=build()
    assert manifest['version']=='m5-benchmark-v1'
    assert PROTOCOL['version']=='m5-protocol-v2'
    assert 'family' not in runtime['cases'][0] and labels[0]['family']
