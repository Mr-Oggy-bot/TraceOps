"""Acceptance regressions. Real PostgreSQL; background worker must be stopped."""
import concurrent.futures as futures
import copy
import hashlib
import json
import os
import socket
import time
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.db import engine
from app.ingestion.jsonl import canonical_json
from app.ingestion.service import accept, prepare
from app.worker import claim, publish
from tests.integration.test_runtime import upload

CARD = ''.join(['4111','1111','1111','1111'])


def clean(value):
    if CARD in json.dumps(value,default=str):
        pytest.fail('protected_synthetic_value_exposed',pytrace=False)


@pytest.fixture(scope='module')
def client():
    with httpx.Client(base_url=os.environ['API_URL'],timeout=20) as c:
        result=c.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']})
        if result.status_code!=200: pytest.fail('bootstrap_failed',pytrace=False)
        c.headers['Authorization']='Bearer '+result.json()['access_token']
        yield c


@pytest.fixture(autouse=True)
def reset_test_rate_window():
    with engine('admin').begin() as c:
        c.execute(text("UPDATE rate_limits SET started_at=now()-interval '2 minutes'"))


def small():
    value=upload(130)
    value['incidents']=value['incidents'][:1]; value['deployments']=value['deployments'][:1]
    value['jsonl']=value['jsonl'].splitlines()[0]+'\n'
    return value


def prepared(value=None):
    value=value or small()
    return prepare(value['jsonl'].encode(),value['incidents'],value['deployments'])


def submit(client,value,key=None):
    return client.post('/api/v1/ingest/logs',json=value,headers={'Idempotency-Key':key or str(uuid4())})


def drain():
    while (job:=claim()) is not None:
        assert publish(job)


def test_A01_immutable_exact_byte_count():
    value=prepared(); result=accept(value,str(uuid4()))
    with engine('admin').connect() as c:
        count=c.execute(text('SELECT canonical_bytes FROM jobs WHERE id=:id'),{'id':result['job_id']}).scalar()
    assert count==len(canonical_json(value))
    drain()


@pytest.mark.parametrize('field',['service','release','trace_id'])
def test_A02_log_identifier_fields_reject_protected_patterns(client,field):
    value=small(); row=json.loads(value['jsonl']); row[field]=CARD
    value['jsonl']=json.dumps(row)+'\n'
    result=submit(client,value)
    assert result.status_code==202
    drain()
    result=client.get('/api/v1/jobs/'+result.json()['job_id']).json()
    if result['summary'].get('accepted')!=0 or result['summary'].get('rejected')!=1:
        pytest.fail('protected_identifier_was_not_rejected',pytrace=False)
    clean(result)


@pytest.mark.parametrize('kind,field',[('incidents','service'),('incidents','impacted_services'),('deployments','service'),('deployments','release')])
def test_A02_metadata_fields_reject(client,kind,field):
    value=small()
    if field=='impacted_services': value[kind][0][field].append(CARD)
    elif field=='service' and kind=='incidents':
        value[kind][0][field]=CARD; value[kind][0]['impacted_services'].append(CARD)
    else: value[kind][0][field]=CARD
    result=submit(client,value)
    if result.status_code!=422: pytest.fail('protected_metadata_accepted',pytrace=False)
    clean(result.json())


def test_A03_api_cannot_rewrite_input():
    result=accept(prepared(),str(uuid4()))
    for statement in ("UPDATE jobs SET request_hash='changed' WHERE id=:id", "UPDATE jobs SET payload='{}' WHERE id=:id", 'DELETE FROM jobs WHERE id=:id'):
        with pytest.raises(DBAPIError) as error,engine('api').begin() as c:
            c.execute(text(statement),{'id':result['job_id']})
        assert error.value.orig.sqlstate=='42501'
    drain()


def test_A03_no_reopen_or_terminal_mutation():
    result=accept(prepared(),str(uuid4())); drain()
    with engine('admin').connect() as c:
        dataset=c.execute(text('SELECT dataset_id FROM jobs WHERE id=:id'),{'id':result['job_id']}).scalar()
    for role,statement in [('worker',"UPDATE datasets SET status='PENDING' WHERE id=:id"),('api',"UPDATE datasets SET status='PENDING' WHERE id=:id"),('worker','DELETE FROM datasets WHERE id=:id')]:
        with pytest.raises(DBAPIError) as error,engine(role).begin() as c: c.execute(text(statement),{'id':dataset})
        assert error.value.orig.sqlstate=='42501'


def test_A04_nul_row_is_partial_not_outage(client):
    value=small(); row=json.loads(value['jsonl']); row['id']=str(uuid4()); row['message']='safe\x00invalid'
    value['jsonl']+=json.dumps(row)+'\n'
    result=submit(client,value)
    if result.status_code!=202: pytest.fail('nul_misclassified_as_infrastructure_error',pytrace=False)
    drain(); result=client.get('/api/v1/jobs/'+result.json()['job_id']).json()
    assert result['state']=='PARTIAL' and result['summary']['accepted']==1 and result['summary']['rejected']==1
    assert client.get('/api/v1/ready').status_code==200


def test_A08_reader_no_temporary_writes():
    with pytest.raises(DBAPIError) as error,engine('reader').begin() as c:
        c.execute(text('CREATE TEMP TABLE remediation_denied(id int) ON COMMIT DROP'))
    assert error.value.orig.sqlstate=='42501'


def test_A09_all_early_responses_have_headers(client):
    replies=[client.get('/api/v1/health',headers={'Origin':'https://denied.invalid'}),client.post('/api/v1/ingest/logs',content=b'x'*(6*1024*1024+1))]
    assert [r.status_code for r in replies]==[403,413]
    for reply in replies:
        assert reply.headers.get('X-Correlation-ID')
        assert reply.headers.get('X-Content-Type-Options')=='nosniff'
        assert reply.headers.get('Cache-Control')=='no-store'


def test_A10_nested_reorder_is_idempotent(client):
    value=small(); key=str(uuid4()); changed=copy.deepcopy(value)
    changed['incidents'][0]=dict(reversed(list(value['incidents'][0].items())))
    first=submit(client,value,key); again=submit(client,changed,key)
    assert first.status_code==202 and again.status_code==202
    assert first.json()['job_id']==again.json()['job_id']
    conflict=submit(client,value|{'jsonl':value['jsonl']+'\n'},key)
    assert conflict.status_code==409
    drain()
