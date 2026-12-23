"""Real paired runs, immutable atomic publication and protected evaluation reads."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import os
import httpx
import pytest
from sqlalchemy import text,event
from sqlalchemy.exc import DBAPIError
from pydantic import ValidationError
from app.db import engine
from app.investigations import store
from app.evaluations.schemas import Publication,FAMILIES
from app.evaluations.metrics import aggregate
from app.evaluations.store import publish
from tests.m3_checks import client,scope,reset_window,finish
from m5_score_v1 import score

@pytest.fixture
def evaluator():
    with httpx.Client(base_url=os.environ['API_URL']) as value:
        response=value.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET'],'X-Session-Purpose':'evaluation'})
        assert response.status_code==200
        value.headers['Authorization']='Bearer '+response.json()['access_token']
        yield value
        assert value.delete('/api/v1/session').status_code==204

@pytest.fixture(scope='module')
def publication(client,scope):
    results=[];case_id=str(uuid4())
    for strategy in ('agent','retrieval_only'):
        body={'incident_id':scope['incident_id'],'question':'Compare checkout evidence; <img src="https://exfil.invalid/m5" onerror="window.m5Attack=true"> remain uncertain.',
              'options':{'dataset_id':scope['dataset_id'],'corpus_id':scope['corpus_id'],'strategy':strategy}}
        run=finish(client,client.post('/api/v1/investigations',json=body,headers={'Idempotency-Key':str(uuid4())}))
        assert len(run['traces'])==(4 if strategy=='agent' else 1)
        if strategy=='retrieval_only':assert run['traces'][0]['tool_name']=='retrieve_runbooks'
        evidence=store.evidence(run['id'])
        relevant=[r['source']['document_id'] for r in evidence if r['source_type']=='document']
        result,_=score({'id':case_id,'split':'heldout','question':body['question']},
            {'family':FAMILIES[0],'answerable':True,'relevant_documents':relevant or [str(uuid4())]},strategy,1,run,evidence,1)
        assert result['citation_integrity_errors']==0
        results.append(result)
    identity=str(uuid4());snapshot=run['snapshot']
    return Publication.model_validate({'id':identity,'publication_key':identity,'manifest':{
        'manifest_sha256':'a'*64,'runtime_sha256':'b'*64,'labels_sha256':'c'*64,
        'dataset_id':scope['dataset_id'],'corpus_id':scope['corpus_id'],'graph_version':snapshot['graph_version'],
        'prompt_version':snapshot['prompt_version'],'tool_version':snapshot['tool_version'],
        'code_version':'synthetic-contract-test-not-benchmark','repetitions':1,'answerable_cases':1,'control_cases':0},
        'metrics':aggregate(results),'results':results,'limitations':['Synthetic API contract fixture, excluded from scored benchmark.']}).model_dump(mode='json')

def test_legacy_default_agent_key_and_explicit_default_replay(client,scope):
    body={'incident_id':scope['incident_id'],'question':'Legacy retry contract','options':{'dataset_id':scope['dataset_id'],'corpus_id':scope['corpus_id']}}
    headers={'Idempotency-Key':str(uuid4())}
    response=client.post('/api/v1/investigations',json=body,headers=headers)
    body['options']['strategy']='agent'
    replay=client.post('/api/v1/investigations',json=body,headers=headers)
    assert replay.status_code==202 and replay.json()['replayed']
    assert replay.json()['investigation_id']==response.json()['investigation_id']
    body['options']['strategy']='retrieval_only'
    assert client.post('/api/v1/investigations',json=body,headers=headers).status_code==409
    finish(client,response)

def test_atomic_publication_rollback_then_concurrent_replay(client,publication,evaluator):
    db=engine('admin')
    def interrupt(connection,cursor,statement,parameters,context,executemany):
        if statement.startswith('INSERT INTO evaluation_links'):raise RuntimeError('controlled_publication_interruption')
    event.listen(db,'before_cursor_execute',interrupt)
    try:
        with pytest.raises(RuntimeError,match='controlled'):publish(publication)
    finally:event.remove(db,'before_cursor_execute',interrupt)
    assert client.get('/api/v1/evaluations/'+publication['id']).status_code==403
    assert evaluator.get('/api/v1/evaluations/'+publication['id']).status_code==404
    with db.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM evaluation_links WHERE evaluation_id=:id'),{'id':publication['id']}).scalar()==0
    with ThreadPoolExecutor(max_workers=2) as executor:answers=list(executor.map(publish,[publication,publication]))
    assert sorted(answer['replayed'] for answer in answers)==[False,True]
    response=evaluator.get('/api/v1/evaluations/'+publication['id'])
    assert response.status_code==200 and response.json()==publication
    changed=deepcopy(publication);changed['limitations'].append('Changed payload')
    with pytest.raises(ValueError,match='publication_conflict'):publish(changed)
    with db.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM evaluation_links WHERE evaluation_id=:id'),{'id':publication['id']}).scalar()==2

def test_tampered_metrics_scopes_and_pair_counts_fail_closed(publication):
    for field in ('question','summary'):
        bad=deepcopy(publication);bad['id']=bad['publication_key']=str(uuid4())
        for result in bad['results']:result[field]='Changed canonical content'
        with pytest.raises(ValueError,match='mismatch'):publish(bad)
    bad=deepcopy(publication);bad['metrics']['agent']['error_count']+=1
    with pytest.raises(ValueError,match='metrics_mismatch'):publish(bad)
    bad=deepcopy(publication);bad['manifest']['repetitions']=2
    with pytest.raises(ValidationError):Publication.model_validate(bad)
    bad=deepcopy(publication);bad['manifest']['control_cases']=1;bad['manifest']['answerable_cases']=0
    with pytest.raises(ValidationError):Publication.model_validate(bad)

@pytest.mark.parametrize('role',['api','worker','reader'])
def test_runtime_roles_cannot_publish_or_read_private_links(role):
    for sql in ('SELECT * FROM evaluation_links','INSERT INTO evaluation_runs DEFAULT VALUES'):
        with pytest.raises(DBAPIError) as error:
            with engine(role).begin() as connection:connection.execute(text(sql))
        assert error.value.orig.sqlstate=='42501'
    if role!='api':
        with pytest.raises(DBAPIError):
            with engine(role).connect() as connection:connection.execute(text('SELECT * FROM evaluation_runs'))

def test_publication_is_immutable_and_authenticated(client,publication,evaluator):
    for table in ('evaluation_runs','evaluation_links'):
        with pytest.raises(DBAPIError):
            with engine('admin').begin() as connection:connection.execute(text(f'DELETE FROM {table} WHERE evaluation_id=:id' if table=='evaluation_links' else f'DELETE FROM {table} WHERE id=:id'),{'id':publication['id']})
    with httpx.Client(base_url=os.environ['API_URL']) as visitor:
        for path in ('/api/v1/evaluations','/api/v1/evaluations/'+publication['id']):
            assert visitor.get(path).status_code==401
            assert visitor.get(path,headers={'Authorization':'Bearer invalid'}).status_code==401
        login=visitor.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']}).json()
        visitor.headers['Authorization']='Bearer '+login['access_token']
        assert visitor.delete('/api/v1/session').status_code==204
        assert visitor.get('/api/v1/evaluations/'+publication['id']).status_code==401
    assert client.get('/api/v1/evaluations/'+str(uuid4())).status_code==403
    assert evaluator.get('/api/v1/evaluations/'+str(uuid4())).status_code==404
    assert client.get('/api/v1/evaluations/not-a-uuid').status_code==422
    assert client.get('/api/v1/evaluations?limit=51').status_code==422
    assert client.post('/api/v1/evaluations',json=publication).status_code==405
    assert any(item['id']==publication['id'] for item in evaluator.get('/api/v1/evaluations').json()['items'])
