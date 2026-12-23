"""M6 public projection/rendering: no database or provider is required."""
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import io
import json
import os
import subprocess
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.investigations import exports as x
from app.config import validate_runtime


def fixture(state='DONE',text='Observed timeout: café Δ checkout'):
    identity,dataset,corpus=map(str,(uuid4(),uuid4(),uuid4()))
    ref=f'{dataset}:{uuid4()}'
    evidence={'evidence_id':ref,'dataset_id':dataset,'corpus_id':corpus,'source_type':'log','excerpt':text,
              'excerpt_sha256':hashlib.sha256(text.encode()).hexdigest(),'tool_version':'evidence-tools-v1',
              'source':{'id':str(uuid4()),'service':'checkout','ts':'2026-11-01T00:00:00+00:00','severity':'ERROR','message':text}}
    report={'investigation_id':identity,'status':state,'summary':'Cause remains unverified.','confidence_level':'low',
            'observations':[{'text':text,'quote':text,'evidence_id':ref,'support':'exact_quotation'}],
            'primary_hypothesis':{'statement':'Timing may be associated.','evidence_ids':[ref],'causal_support':'unverified_hypothesis'},
            'alternative_hypotheses':[],'evidence_ids':[ref],'unknowns':['Causation has not been verified.'],
            'contradictions':[{'note':'Successful controls also exist.','evidence_ids':[ref]}],
            'verification_steps':['Compare the cited records.'],'timeline':[{'timestamp':'2026-11-01T00:00:00+00:00','evidence_id':ref}],
            'dataset_version':dataset,'corpus_version':corpus,'model_version':'offline-v1','prompt_version':'grounded-quotes-v1',
            'tool_version':'evidence-tools-v1','timing_ms':12.3,'usage':[{'phase':'synthesize','status':'COMPLETE','reserved_usd':'0',
                'usage':{'external_calls':0,'input_tokens_upper_bound':50,'output_tokens_upper_bound':30,'cost_usd':'0','mode':'offline_test_adapter'}}]}
    run={'id':identity,'state':state,'report':report,'versions':{'dataset_id':dataset,'corpus_id':corpus,'model_version':'offline-v1'},
         'created_at':datetime(2026,11,1,tzinfo=timezone.utc),'completed_at':datetime(2026,11,1,0,1,tzinfo=timezone.utc)}
    return run,[evidence]


@pytest.mark.parametrize('state',sorted(x.TERMINAL))
def test_terminal_fidelity_and_no_mutation(state):
    run,evidence=fixture(state); before=deepcopy((run,evidence)); doc=x.project(run,evidence)
    assert (run,evidence)==before
    assert doc['terminal_status']==state
    assert doc['report']['summary']==run['report']['summary']
    assert doc['report']['observations']==run['report']['observations']
    assert doc['report']['primary_hypothesis']['causal_support']=='unverified_hypothesis'
    assert doc['report']['contradictions']==run['report']['contradictions']
    assert doc['report']['unknowns']==run['report']['unknowns']
    assert doc['report']['usage']==run['report']['usage']
    assert doc['evidence'][0]['excerpt']==evidence[0]['excerpt']
    assert doc['evidence'][0]['source']==evidence[0]['source']
    assert doc['evidence'][0]['projected_excerpt_sha256']==evidence[0]['excerpt_sha256']
    markdown=x.markdown(doc).decode();assert state in markdown and 'unverified_hypothesis' in markdown
    if state=='FAILED': assert 'not a completed diagnosis' in markdown


def test_minimal_failed_report_is_not_filled_in():
    run,_=fixture('FAILED');run['report']={'status':'FAILED','error':'execution_deadline_exhausted','unknowns':['execution_deadline_exhausted']}
    doc=x.project(run,[]);assert doc['evidence']==[] and set(doc['report'])=={'status','error','unknowns'}
    data=x.markdown(doc).decode();assert 'execution_deadline_exhausted' in data and 'Not recorded.' in data
    assert 'supported quoted observations' not in data


@pytest.mark.parametrize('state',['NEW','PLANNING','GATHERING','SYNTHESIS','VERIFY'])
def test_nonterminal_refused(state):
    run,evidence=fixture(state)
    with pytest.raises(x.ExportError,match='investigation_not_complete'):x.project(run,evidence)


@pytest.mark.parametrize('mutation,code',[
    ('missing','investigation_report_unavailable'),('status','export_report_identity_mismatch'),
    ('identity','export_report_identity_mismatch'),('hash','export_evidence_integrity_failed'),
    ('scope','export_evidence_scope_mismatch'),('foreign','export_evidence_not_in_investigation'),
    ('quote','export_quote_integrity_failed'),('nested_foreign','export_evidence_not_in_report'),
    ('nan','export_invalid_report'),('oversize','export_input_too_large')])
def test_invalid_canonical_report_refused(mutation,code):
    run,evidence=fixture()
    if mutation=='missing':run['report']=None
    if mutation=='status':run['report']['status']='PARTIAL'
    if mutation=='identity':run['report']['investigation_id']=str(uuid4())
    if mutation=='hash':evidence[0]['excerpt_sha256']='0'*64
    if mutation=='scope':evidence[0]['corpus_id']=str(uuid4())
    if mutation=='foreign':run['report']['evidence_ids']=['foreign']
    if mutation=='quote':run['report']['observations'][0]['quote']='Invented quotation'
    if mutation=='nested_foreign':run['report']['primary_hypothesis']['evidence_ids']=['foreign']
    if mutation=='nan':run['report']['timing_ms']=float('nan')
    if mutation=='oversize':run['report']['summary']='x'*(x.MAX_INPUT+1)
    with pytest.raises(x.ExportError,match=code):x.project(run,evidence)


def test_unknown_private_fields_and_structured_secrets_are_excluded():
    run,evidence=fixture();run['snapshot']={'provider_config':{'api_key':'PRIVATE_KEY'}}
    run['report'].update({'checkpoint':'PRIVATE_CHECKPOINT','ground_truth':'PRIVATE_LABEL','review_map':'PRIVATE_MAPPING','credentials':'PRIVATE_CREDS'})
    evidence[0]['source'].update({'private_review':'PRIVATE_REVIEW','password':'PRIVATE_PASSWORD','metadata':{'email':'PRIVATE_EMAIL'}})
    data=json.dumps(x.project(run,evidence))
    assert 'PRIVATE_' not in data


def test_legacy_projection_is_redacted_and_hash_is_not_misrepresented():
    run,evidence=fixture(text='Contact person@example.test token=synthetic-secret')
    doc=x.project(run,evidence);data=json.dumps(doc)
    assert 'person@example.test' not in data and 'synthetic-secret' not in data
    item=doc['evidence'][0];assert item['read_projection_changed']
    assert item['excerpt_sha256']==evidence[0]['excerpt_sha256']
    assert item['projected_excerpt_sha256']==hashlib.sha256(item['excerpt'].encode()).hexdigest()
    assert item['excerpt_sha256']!=item['projected_excerpt_sha256']


def test_hostile_markdown_is_literal_and_fence_cannot_be_closed():
    text='```\n<img src="https://exfil.invalid/image"> [link](file:///etc/passwd)\n```\n<script>attack()</script>'
    run,evidence=fixture(text=text);data=x.markdown(x.project(run,evidence)).decode()
    assert '````json' in data
    assert json.dumps(text,ensure_ascii=False) in data
    assert '\n<img' not in data and '\n<script' not in data


def test_capacity_is_nonwaiting_and_released_after_error():
    with x.admitted(),x.admitted():
        with pytest.raises(x.ExportError,match='export_capacity_exhausted'):
            with x.admitted():pass
    with pytest.raises(RuntimeError):
        with x.admitted():raise RuntimeError('synthetic')
    with x.admitted(),x.admitted():pass


@pytest.mark.parametrize('failure,status,code',[
    ('timeout',504,'export_render_timeout'),('os',503,'export_renderer_unavailable'),
    ('exit',503,'export_render_failed'),('pages',413,'export_output_too_large'),
    ('size',413,'export_output_too_large')])
def test_renderer_failures_are_bounded_and_safe(failure,status,code):
    run,evidence=fixture();doc=x.project(run,evidence)
    if failure=='timeout':effect=subprocess.TimeoutExpired(['fixed'],10)
    elif failure=='os':effect=OSError('SECRET_PATH')
    else:effect=None
    result=subprocess.CompletedProcess([],3 if failure=='pages' else 2 if failure=='exit' else 0,
        b'%PDF-'+b'x'*x.MAX_OUTPUT if failure=='size' else b'')
    with patch.object(x.subprocess,'run',side_effect=effect,return_value=result) as invoked:
        with pytest.raises(x.ExportError) as error:x.pdf(doc)
        assert (error.value.status,error.value.code)==(status,code)
        kwargs=invoked.call_args.kwargs
        assert kwargs['timeout']==10 and kwargs['close_fds']
        assert not any(key.startswith(('DB_','BOOTSTRAP','TRACEOPS_HOSTED')) for key in kwargs['env'])


@pytest.mark.parametrize('text',['Observed café Δ','Long unbroken '+('Z'*10000),'中文 नमस्ते 😀',
    '<img src="https://exfil.invalid/x"><a href="file:///etc/passwd">private</a> & </para>',
    'Line one\nLine two\tTabbed\u202eevil'])
def test_real_pdf_text_and_no_active_objects(text):
    from pypdf import PdfReader
    run,evidence=fixture(text=text);doc=x.project(run,evidence);data=x.pdf(doc)
    reader=PdfReader(io.BytesIO(data));extracted='\n'.join(page.extract_text() for page in reader.pages)
    assert doc['investigation_id'] in extracted and 'unverified_hypothesis' in extracted
    assert 'Causation has not been verified.' in extracted
    assert len(reader.pages)>=2 and len(data)<=x.MAX_OUTPUT
    if '中文' in text:assert 'Font coverage notice' in extracted and '\\u{4E2D}' in extracted
    if 'exfil.invalid' in text:assert 'exfil.invalid' in extracted
    assert '/OpenAction' not in reader.trailer['/Root'] and '/AcroForm' not in reader.trailer['/Root']
    for page in reader.pages:assert not page.get('/Annots')


def test_long_pdf_pages_wrap_and_preserve_last_content():
    from pypdf import PdfReader
    run,evidence=fixture();run['report']['unknowns']=['Unknown '+str(i)+' '+('Long text '*60) for i in range(100)]
    data=x.pdf(x.project(run,evidence));reader=PdfReader(io.BytesIO(data))
    assert 8<len(reader.pages)<160
    text='\n'.join(page.extract_text() for page in reader.pages)
    assert 'Unknown 99' in text and evidence[0]['evidence_id'] in text


def test_real_pdf_page_ceiling_fails_without_partial_download():
    run,evidence=fixture();run['report']['unknowns']=['W'*3500]*255
    with pytest.raises(x.ExportError,match='export_output_too_large'):x.pdf(x.project(run,evidence))


def test_export_route_delivery_rechecks_authorization_and_headers():
    from app.api import app
    from app import auth
    run,evidence=fixture();app.dependency_overrides[auth.investigator]=lambda:'digest'
    try:
        with patch.object(x,'authorize') as check,patch.object(x,'load',return_value=(run,evidence)):
            with TestClient(app) as client:
                response=client.get(f"/api/v1/investigations/{run['id']}/export?format=markdown")
                assert response.status_code==200 and check.call_count==2
                assert response.headers['content-type'].startswith('text/markdown')
                assert response.headers['content-disposition']==f'attachment; filename="traceops-investigation-{run["id"]}.md"'
                assert response.headers['cache-control']=='no-store' and response.headers['x-content-type-options']=='nosniff'
                assert client.get(f"/api/v1/investigations/{run['id']}/export?format=file:///etc/passwd").status_code==422
    finally:app.dependency_overrides.clear()


def test_post_render_revocation_discards_content():
    from fastapi import HTTPException
    from app.api import app
    from app import auth
    run,evidence=fixture();app.dependency_overrides[auth.investigator]=lambda:'digest'
    try:
        with patch.object(x,'authorize',side_effect=[None,HTTPException(401,'session_expired_or_invalid')]),patch.object(x,'load',return_value=(run,evidence)):
            with TestClient(app) as client:
                response=client.get(f"/api/v1/investigations/{run['id']}/export")
                assert response.status_code==401 and run['report']['summary'] not in response.text
    finally:app.dependency_overrides.clear()


@pytest.mark.parametrize('change,code',[
    ({'BOOTSTRAP_SECRET':'short'},'staging_secret_configuration_invalid'),
    ({'TRACEOPS_HOSTED_ENABLED':'1'},'staging_external_calls_disabled'),
    ({'LANGSMITH_TRACING':'true'},'staging_external_calls_disabled'),
    ({'DB_HOST':'public.example'},'staging_private_service_configuration_required'),
    ({'TRACEOPS_ENV':'production'},'invalid_runtime_environment')])
def test_staging_configuration_fails_closed(change,code):
    env={'TRACEOPS_ENV':'staging','DB_API_PASSWORD':'a'*32,'DB_READER_PASSWORD':'b'*32,'BOOTSTRAP_SECRET':'c'*32,
         'TRACEOPS_HOSTED_ENABLED':'0','LANGSMITH_TRACING':'false','LANGCHAIN_TRACING_V2':'false','DB_HOST':'db'}
    with patch.dict(os.environ,env|change,clear=True):
        with pytest.raises(ValueError,match=code):validate_runtime('api')


def test_valid_staging_api_and_worker_configuration():
    env={'TRACEOPS_ENV':'staging','DB_API_PASSWORD':'a'*32,'DB_READER_PASSWORD':'b'*32,'DB_WORKER_PASSWORD':'d'*32,
         'BOOTSTRAP_SECRET':'c'*32,'TRACEOPS_HOSTED_ENABLED':'0','DB_HOST':'db'}
    with patch.dict(os.environ,env,clear=True):validate_runtime('api');validate_runtime('worker')
