"""No live provider calls; all synthetic adapter/verifier contracts are explicit."""
import hashlib
import json
import os
from unittest.mock import patch
from uuid import uuid4
import httpx
import pytest
from pydantic import ValidationError
from app.investigations.schemas import Plan,Start,Draft,TOOLS
from app.investigations.providers import offline,settings,ProviderError,hosted
from app.investigations.verify import report
from app.investigations.checkpoints import JSONSerializer


def fixture():
    scope={'dataset_id':str(uuid4()),'corpus_id':str(uuid4()),'provider_config':settings('offline')}
    row={'evidence_id':'a','dataset_id':scope['dataset_id'],'corpus_id':scope['corpus_id'],'excerpt':'Observed timeout',
         'excerpt_sha256':hashlib.sha256(b'Observed timeout').hexdigest(),'source_type':'log','source':{'severity':'ERROR'}}
    return scope,row


@pytest.mark.parametrize('tools',[['shell'],['search_logs','search_logs'],[],list(TOOLS)+['search_logs']])
def test_plan_rejects_non_allowlisted_or_unbounded_tools(tools):
    with pytest.raises(ValidationError): Plan(tools=tools)


def test_question_and_feedback_boundary_redacts_and_rejects_extra():
    value=Start(incident_id=uuid4(),question='email person@example.test token=synthetic',options={'dataset_id':str(uuid4())})
    assert 'example.test' not in value.question and 'synthetic' not in value.question
    with pytest.raises(ValidationError): Start(**(value.model_dump()|{'tool':'shell'}))


def test_genuine_id_wrong_claim_is_not_supported():
    scope,row=fixture()
    draft={'observations':[{'text':'The deployment caused the outage','quote':'Observed timeout','evidence_id':'a'}]}
    result=report('r',scope,draft,[row],[])
    assert result['status']=='PARTIAL' and result['observations']==[]
    assert result['quality_flags']['unsupported_observations_removed']==1


def test_foreign_scope_and_bad_hash_are_rejected():
    scope,row=fixture(); draft={'observations':[{'text':'Observed timeout','quote':'Observed timeout','evidence_id':'a'}]}
    for bad in (row|{'dataset_id':str(uuid4())},row|{'excerpt_sha256':'bad'}):
        assert report('r',scope,draft,[bad],[])['evidence_ids']==[]


def test_exact_quote_and_hypothesis_uncertainty():
    scope,row=fixture(); draft=offline('synthesize',{'evidence':[row]})
    result=report('r',scope,draft,[row],[])
    assert result['status']=='DONE' and result['observations'][0]['support']=='exact_quotation'
    assert result['primary_hypothesis']['causal_support']=='unverified_hypothesis'
    assert result['alternative_hypotheses'] and result['confidence_level']=='low'


def test_empty_and_conflicting_evidence_remain_visible():
    scope,row=fixture()
    assert report('r',scope,{},[],[])['status']=='INCONCLUSIVE'
    other=row|{'evidence_id':'b','source':{'severity':'INFO'}}
    assert report('r',scope,{},[row,other],[])['contradictions']


def test_checkpoint_serializer_only_loads_json():
    serde=JSONSerializer(); value={'phase':'PLANNING','selected_tools':['search_logs']}
    assert serde.loads_typed(serde.dumps_typed(value))==value
    with pytest.raises(ValueError): serde.loads_typed(('pickle',b'not executed'))


def test_numeric_evidence_ids_remain_stable_in_lists_and_aggregates():
    from app.security import safe_output
    value='agg:12345678-1234-1234-1234-123456789012:1234567890123456'
    assert safe_output({'evidence_ids':[value]})['evidence_ids']==[value]


def test_hosted_is_disabled_without_explicit_configuration():
    with patch.dict(os.environ,{'TRACEOPS_HOSTED_ENABLED':'0'}):
        with pytest.raises(ProviderError,match='hosted_disabled'): settings('hosted')


def test_hosted_requires_budget_and_sends_only_defined_contract():
    env={'TRACEOPS_HOSTED_ENABLED':'1','TRACEOPS_HOSTED_ENDPOINT':'https://provider.invalid/structured',
         'TRACEOPS_HOSTED_API_KEY':'synthetic-unit-test-key','TRACEOPS_HOSTED_MODEL':'configured-test-model',
         'TRACEOPS_INPUT_USD_PER_MILLION':'1','TRACEOPS_OUTPUT_USD_PER_MILLION':'2',
         'TRACEOPS_RUN_BUDGET_USD':'0.10','TRACEOPS_TOTAL_BUDGET_USD':'1'}
    def handler(request):
        body=json.loads(request.content)
        assert body['max_output_tokens']==1000 and 'output_schema' in body
        return httpx.Response(200,json={'output':{'tools':['search_logs']},'usage':{'input_tokens':20,'output_tokens':10},'request_id':'test-request'})
    with patch.dict(os.environ,env):
        config=settings('hosted'); assert config['reservation_usd']=='0.010000'
        result,usage,identity=hosted('plan',{'question':'Synthetic question'},config,httpx.MockTransport(handler))
        assert result['tools']==['search_logs'] and identity=='test-request'
        with patch.dict(os.environ,{'TRACEOPS_TOTAL_BUDGET_USD':'0'}):
            with pytest.raises(ProviderError): settings('hosted')
