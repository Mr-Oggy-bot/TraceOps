"""Real DB/HTTP version compatibility and local-user capability boundaries."""
from copy import deepcopy
import hashlib,os
from uuid import uuid4
from unittest.mock import patch
import httpx,pytest
from sqlalchemy import text
from app import auth
from app.db import engine
from app.ingestion.jsonl import canonical_json
from app.ingestion.service import accept
from app.investigations import providers
from app.investigations.schemas import TOOLS
from app.worker import claim,supervise
from tests.m3_checks import client,scope,reset_window,start,finish

@pytest.fixture(scope='module')
def snapshot(client,scope):return finish(client,start(client,scope))['snapshot']

def synthetic(snapshot,version):
    payload=deepcopy(snapshot);payload['question']='Compatibility '+str(uuid4())
    if version:payload['planner_input_version']=version
    else:payload.pop('planner_input_version',None)
    def create(connection,identity):
        auth.investigation_admission(connection)
        connection.execute(text('INSERT INTO investigations(id,snapshot) VALUES (:id,CAST(:snapshot AS jsonb))'),{'id':identity,'snapshot':canonical_json(payload).decode()})
    value=accept(payload,str(uuid4()),kind='investigation',on_create=create)
    job=claim();assert str(job['id'])==value['job_id'];return job

def takeover(job):
    with engine('admin').begin() as connection:connection.execute(text("UPDATE jobs SET lease_until=now()-interval '1 second' WHERE id=:id"),{'id':job['id']})
    replacement=claim();assert replacement['generation']==job['generation']+1
    return replacement

@pytest.mark.parametrize('version,compact',[(None,False),(None,True),('planner-input-v2',False)])
def test_committed_identity_replays_without_adapter_after_takeover(client,snapshot,version,compact):
    job=synthetic(snapshot,version);payload={'question':job['payload']['question']}
    if not compact:payload['allowed_tools']=list(TOOLS)
    expected=hashlib.sha256(canonical_json(payload)).hexdigest()
    original=providers.offline
    with patch.object(providers,'offline',wraps=original) as dispatch:
        first=providers.call(job,'plan',payload)
        assert providers.call(job,'plan',payload)==first and dispatch.call_count==1
    replacement=takeover(job)
    assert providers.planner_input(replacement,list(TOOLS))==payload
    with patch.object(providers,'offline',side_effect=AssertionError('duplicate effect')):
        assert providers.call(replacement,'plan',payload)==first
        assert providers.call(replacement,'plan',payload)==first
    with pytest.raises(RuntimeError):providers.call(job,'plan',payload)
    assert supervise(replacement)
    run=client.get('/api/v1/investigations/'+str(job['id'])).json();assert run['state']=='DONE'
    with engine('admin').connect() as connection:
        row=connection.execute(text("SELECT input_hash,status,http_attempts FROM provider_intents WHERE investigation_id=:id AND phase='plan'"),{'id':job['id']}).one()
        assert row.input_hash==expected and row.status=='COMPLETE' and row.http_attempts==0

def test_changed_input_rejected_without_hash_rewrite(client,snapshot):
    job=synthetic(snapshot,None);payload=providers.planner_input(job,list(TOOLS));providers.call(job,'plan',payload)
    changed=deepcopy(job);changed['payload']['question']='Actually changed input'
    with pytest.raises(providers.ProviderError,match='provider_input_changed'):providers.planner_input(changed,list(TOOLS))
    with pytest.raises(providers.ProviderError,match='provider_input_changed'):providers.call(job,'plan',payload|{'question':'Actually changed input'})
    assert supervise(takeover(job))

def test_ambiguous_effect_never_redispatched(snapshot):
    job=synthetic(snapshot,None);payload=providers.planner_input(job,list(TOOLS))
    with patch.object(providers,'offline',side_effect=RuntimeError('lost response')):
        with pytest.raises(providers.ProviderError,match='unknown_no_redispatch'):providers.call(job,'plan',payload)
    replacement=takeover(job)
    with patch.object(providers,'offline',side_effect=AssertionError('duplicate effect')):
        with pytest.raises(providers.ProviderError,match='unknown_no_redispatch'):providers.call(replacement,'plan',providers.planner_input(replacement,list(TOOLS)))
    assert supervise(replacement)

def login(purpose='evaluation'):
    value=httpx.Client(base_url=os.environ['API_URL'],timeout=30)
    response=value.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET'],'X-Session-Purpose':purpose})
    assert response.status_code==200,response.text
    value.headers['Authorization']='Bearer '+response.json()['access_token'];return value

def test_server_role_scope_active_revocation_and_postrun_access(client,scope):
    for path in ('/api/v1/evaluations','/api/v1/evaluations/'+str(uuid4())):
        denied=client.get(path);assert denied.status_code==403 and 'family' not in denied.text and 'metrics' not in denied.text
    evaluator=login()
    assert evaluator.get('/api/v1/evaluations').status_code==200
    assert evaluator.get('/api/v1/evaluations',headers={'X-Resource-Scope':'foreign-tenant'}).status_code==403
    assert evaluator.post('/api/v1/investigations',json={'incident_id':scope['incident_id'],'question':'Forbidden control','options':{'dataset_id':scope['dataset_id']}},headers={'Idempotency-Key':str(uuid4())}).status_code==403
    response=start(client,scope);assert response.status_code==202
    assert evaluator.get('/api/v1/evaluations').status_code==401
    with httpx.Client(base_url=os.environ['API_URL']) as owner:
        rejected=owner.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET'],'X-Session-Purpose':'evaluation'})
        assert rejected.status_code==409 and 'family' not in rejected.text
    completed=finish(client,response)
    post=login();assert post.get('/api/v1/evaluations').status_code==200
    feedback={'investigation_id':completed['id'],'rating':'partially_correct','notes':'Capability regression fixture'}
    assert post.post('/api/v1/feedback',json=feedback).status_code==403
    assert client.post('/api/v1/feedback',json=feedback).status_code==201
    assert evaluator.get('/api/v1/evaluations').status_code==401
    assert post.delete('/api/v1/session').status_code==204
    evaluator.close();post.close()
