"""Metric denominators and audit boundaries, independent of live services."""
from copy import deepcopy
from uuid import uuid4
from unittest.mock import patch
from datetime import datetime,timedelta,timezone
import pytest
from pydantic import ValidationError
from app.evaluations.metrics import aggregate,ratio,percentile
from app.evaluations.schemas import Measure,Publication
from app.investigations.schemas import Start
from app.investigations.providers import offline
from app.investigations.workflow import compile_graph
from app.retrieval.schemas import DocumentsUpload
from m5_fixture import build,freeze,FAMILIES
from m5_score_v1 import inventory,human_support,elapsed
from m5_audit import template

def row(strategy='agent',repetition=1,split='heldout'):
    return {'case_id':'case','strategy':strategy,'repetition':repetition,'split':split,'status':'DONE',
      'predicted_cause':None,'correct':False,'abstained':True,'hit_at_5':1,'set_recall_at_5':.5,'reciprocal_rank':.5,
      'cited_claims':2,'substantive_claims':3,'citation_integrity_errors':0,'error_categories':['abstention'],
      'elapsed_ms':100,'api_ms':10,'peak_child_rss_mib':50,'input_bytes_upper_bound':20,'output_bytes_upper_bound':10,'retrieval_hits':0}

def test_repeats_and_controls_do_not_inflate_quality_denominators():
    rows=[row(),row(repetition=2),row(split='controls')|{'case_id':'control','correct':True}]
    metrics=aggregate(rows)['agent']
    assert metrics['top1_generator_agreement']['denominator']==1
    assert metrics['top1_generator_agreement']['value']==0
    assert metrics['controls_abstention']['value']==1
    assert metrics['citation_coverage']['value']==2/3
    assert metrics['human_citation_support']['value'] is None
    assert metrics['repeat_consistency']['denominator']==1

@pytest.mark.parametrize('n,d',[(0,50),(50,50),(1,50),(25,50)])
def test_ratio_intervals_and_undefined(n,d):
    assert Measure.model_validate(ratio(n,d,wilson=True)).value==n/d
    assert Measure.model_validate(ratio(0,0)).value is None
    with pytest.raises(ValidationError):Measure(numerator=2,denominator=1,value=1)
    assert percentile([10,40,20,30],.95)==40

def test_frozen_split_reproducibility_and_corruption(tmp_path):
    runtime,labels,manifest=freeze(tmp_path/'frozen')
    assert (runtime,labels,manifest)==build()==freeze(tmp_path/'frozen')
    assert len([r for r in runtime['cases'] if r['split']=='heldout'])==50
    assert {family:sum(row['answerable'] and row['family']==family for row in labels) for family in FAMILIES}==dict.fromkeys(FAMILIES,10)
    assert all('family' not in case for case in runtime['cases'])
    documents=runtime['documents']['documents']
    for offset in range(0,len(documents),20):DocumentsUpload(documents=documents[offset:offset+20])
    (tmp_path/'frozen'/'labels.json').write_text('[]')
    with pytest.raises(ValueError,match='frozen_fixture_changed'):freeze(tmp_path/'frozen')

def claims():
    return inventory(str(uuid4()),'agent',1,{'id':str(uuid4()),'report':{'summary':'Uncited summary',
        'observations':[{'text':'Observation','evidence_id':'log:1'}],
        'primary_hypothesis':{'statement':'Possible cause','evidence_ids':['log:1']},
        'alternative_hypotheses':[{'statement':'Alternative','evidence_ids':[]}]}})

def test_human_review_template_cannot_be_misreported_as_audit():
    items=claims();review=template({'rubric_version':'m5-claims-v1','labels_sha256':'a'*64,'claims':items})
    assert len(items)==4 and len({r['claim_id'] for r in items})==4
    with pytest.raises(ValueError,match='explicit_human'):human_support(items,review)
    review.update(reviewer_id=str(uuid4()),labels_accepted=True,relevance_accepted=True)
    with pytest.raises(ValueError,match='invalid_or_duplicate'):human_support(items,review,attest=True)
    for r in review['reviews']:r['rating']='uncertain'
    valid=deepcopy(review)
    review['reviews']=review['reviews'][1:]
    with pytest.raises(ValueError,match='including_uncited'):human_support(items,review,attest=True)
    assert human_support(items,valid,attest=True)['agent']['value']==0
    assert human_support(items,valid,attest=True)['retrieval_only']['value'] is None

def test_baseline_strategy_is_explicit_and_does_not_change_default_tools():
    default=Start(incident_id=uuid4(),question='Investigate checkout',options={'dataset_id':str(uuid4())})
    assert default.options.strategy=='agent'
    assert len(offline('plan',{'question':'x'})['tools'])==4
    assert offline('plan',{'question':'x','allowed_tools':['retrieve_runbooks']})=={'tools':['retrieve_runbooks']}
    with pytest.raises(ValidationError):Start(incident_id=uuid4(),question='x',options={'dataset_id':str(uuid4()),'strategy':'shell'})

@pytest.mark.parametrize('strategy',['agent','retrieval_only'])
def test_planner_preserves_legacy_input_hash_and_baseline_allowlist(strategy):
    job={'id':uuid4(),'payload':{'question':'Legacy input','strategy':strategy,'planner_input_version':'planner-input-v2'},'lease_until':datetime.now(timezone.utc)+timedelta(seconds=120)}
    captured=[]
    def call(job,stage,payload):
        captured.append(payload);raise RuntimeError('captured_before_dispatch')
    with patch('app.investigations.workflow.store.phase'),patch('app.investigations.workflow.providers.call',side_effect=call):
        with pytest.raises(RuntimeError,match='captured_before_dispatch'):compile_graph(job,None).invoke({'phase':'NEW'})
    from app.investigations.schemas import TOOLS
    assert captured==[{'question':'Legacy input','allowed_tools':list(TOOLS) if strategy=='agent' else ['retrieve_runbooks']}]

def test_baseline_rejects_model_request_for_other_allowlisted_tools():
    job={'id':uuid4(),'payload':{'question':'Do not expand tool scope','strategy':'retrieval_only','planner_input_version':'planner-input-v2'},'lease_until':datetime.now(timezone.utc)+timedelta(seconds=120)}
    with patch('app.investigations.workflow.store.phase'),patch('app.investigations.workflow.providers.call',return_value={'tools':['search_logs']}),patch('app.investigations.workflow.tools.execute') as execute:
        with pytest.raises(ValueError,match='strategy_tool_scope_violation'):compile_graph(job,None).invoke({'phase':'NEW'})
        execute.assert_not_called()

def test_minimal_deadline_failure_uses_actual_utc_lifetime_not_zero():
    run={'state':'FAILED','report':{'error':'execution_deadline_exhausted'},'created_at':'2026-11-15T19:30:17.729976+00:00','completed_at':'2026-11-16T02:32:51.410898+00:00'}
    assert elapsed(run)==pytest.approx(25353680.922)
    assert elapsed(run|{'report':{'timing_ms':3123.4}})==3123.4
    with pytest.raises(ValueError,match='terminal_timing_missing'):elapsed(run|{'state':'DONE'})
