import concurrent.futures as futures
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.db import engine
from app.ingestion.jsonl import canonical_json
from app.ingestion.service import accept
from app.worker import claim,publish
from checks import prepared,small,submit,drain,clean,CARD,client,reset_test_rate_window


def test_A02_message_replay_search_and_evidence(client):
    value=small(); row=json.loads(value['jsonl']); row['message']='card '+CARD+' token=synthetic-secret'
    value['jsonl']=json.dumps(row)+'\n'; key=str(uuid4())
    response=submit(client,value,key); assert response.status_code==202
    repeated=submit(client,value,key); assert repeated.json()['job_id']==response.json()['job_id']
    drain(); job=client.get('/api/v1/jobs/'+response.json()['job_id']).json(); clean(job)
    identity=job['dataset_id']+':'+row['id']
    source=client.get('/api/v1/evidence/'+identity); assert source.status_code==200; clean(source.json())
    from datetime import datetime,timedelta
    start=datetime.fromisoformat(row['ts']); end=start+timedelta(days=1)
    found=client.post('/api/v1/search/logs',json={'dataset_id':job['dataset_id'],'start':start.isoformat(),'end':end.isoformat()})
    assert found.status_code==200 and len(found.json()['items'])==1; clean(found.json())
    with engine('admin').connect() as c:
        payload=c.execute(text('SELECT payload FROM jobs WHERE id=:id'),{'id':job['id']}).scalar(); clean(payload)
    changed=dict(value); changed['jsonl']=value['jsonl'].replace('synthetic-secret','changed-secret')
    assert submit(client,changed,key).status_code==409


def test_A03_effective_roles_and_column_grants():
    with engine('admin').connect() as c:
        flags=c.execute(text("SELECT rolname,rolsuper,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname IN ('traceops_api','traceops_worker','traceops_reader')")).all()
        assert len(flags)==3 and all(not any(row[1:]) for row in flags)
        assert not c.execute(text("SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname LIKE 'traceops_%'")).first()
    for role in ('api','worker','reader'):
        with pytest.raises(DBAPIError) as error,engine(role).begin() as c:
            c.execute(text('DELETE FROM log_events'))
        assert error.value.orig.sqlstate=='42501'
    for column in ('payload','request_hash','idempotency_key','dataset_id','canonical_bytes','created_at'):
        with engine('admin').connect() as c:
            assert not c.execute(text("SELECT has_column_privilege('traceops_worker','jobs',:column,'UPDATE')"),{'column':column}).scalar()


def test_A03_false_publication_without_terminal_job_denied():
    result=accept(prepared(),str(uuid4()))
    with engine('admin').connect() as c:
        dataset=c.execute(text('SELECT dataset_id FROM jobs WHERE id=:id'),{'id':result['job_id']}).scalar()
    with pytest.raises(DBAPIError) as error,engine('worker').begin() as c:
        c.execute(text("UPDATE datasets SET status='READY' WHERE id=:id"),{'id':dataset})
    assert error.value.orig.sqlstate=='42501'
    drain()


def test_A06_body_timeout_and_capacity_have_common_headers():
    connections=[]
    try:
        for _ in range(17):
            s=socket.create_connection(('api',8000),timeout=3); s.settimeout(8)
            s.sendall(b'POST /api/v1/ingest/logs HTTP/1.1\r\nHost: api\r\nContent-Length: 1000\r\nContent-Type: application/json\r\n\r\n{')
            connections.append(s)
        started=time.monotonic(); replies=[s.recv(4096) for s in connections]
        statuses=[int(reply.split(b' ')[1]) for reply in replies]
        assert statuses.count(408)==16 and statuses.count(503)==1
        assert time.monotonic()-started<7
        for reply in replies:
            assert b'x-correlation-id:' in reply.lower() and b'x-content-type-options: nosniff' in reply.lower()
        with httpx.Client(base_url=os.environ['API_URL']) as c: assert c.get('/api/v1/health').status_code==200
    finally:
        for s in connections: s.close()


def test_A07_supervisor_kills_python_stall_and_recovers():
    result=accept(prepared(),str(uuid4()))
    with engine('admin').connect() as c:
        dataset=c.execute(text('SELECT dataset_id FROM jobs WHERE id=:id'),{'id':result['job_id']}).scalar()
    # sitecustomize is a TEST-ONLY delay inside the actual child, not a storage mock.
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as root:
        Path(root,'sitecustomize.py').write_text("import time\ntime.sleep(10)\n")
        code="from app.worker import claim,supervise; import os; j=claim(); os.environ['PYTHONPATH']="+repr(root+':/srv')+"; assert not supervise(j)"
        started=time.monotonic()
        child=subprocess.run([sys.executable,'-c',code],env=os.environ|{'LEASE_SECONDS':'2'},capture_output=True,timeout=8)
        assert child.returncode==0 and time.monotonic()-started<4
    with engine('admin').connect() as c:
        assert c.execute(text('SELECT count(*) FROM log_events WHERE dataset_id=:id'),{'id':dataset}).scalar()==0
    replacement=claim(); assert replacement and replacement['generation']==2 and publish(replacement)


def test_A10_equivalent_uuid_timestamp_defaults_and_true_conflict(client):
    value=small(); key=str(uuid4()); first=submit(client,value,key); assert first.status_code==202
    equivalent=json.loads(json.dumps(value))
    incident=equivalent['incidents'][0]
    incident['id']=incident['id'].upper()
    incident['started_at']=incident['started_at'].replace('Z','+00:00')
    incident['ended_at']=incident['ended_at'].replace('Z','+00:00')
    again=submit(client,equivalent,key); assert again.status_code==202 and again.json()['job_id']==first.json()['job_id']
    changed=json.loads(json.dumps(value)); changed['incidents'][0]['status']='open'
    assert submit(client,changed,key).status_code==409
    drain()


def test_A04_database_error_taxonomy_and_server_log_configuration():
    from app.boundary import database_error
    from sqlalchemy.exc import DataError,OperationalError
    from psycopg.errors import InvalidTextRepresentation,AdminShutdown
    assert database_error(DataError(None,None,InvalidTextRepresentation()))==(422,'database_input_rejected')
    assert database_error(OperationalError(None,None,AdminShutdown()))==(503,'database_unavailable')
    for role in ('api','worker','reader'):
        with engine(role).connect() as c:
            assert c.execute(text('SHOW log_parameter_max_length_on_error')).scalar()=='0'
            assert c.execute(text('SHOW log_min_error_statement')).scalar()=='panic'


def test_A02_previously_accepted_legacy_job_does_not_republish_protected_values(client):
    data=prepared(); data.pop('redaction_version',None)
    data['logs'][0]['trace_id']=CARD
    identity,dataset,key=uuid4(),uuid4(),uuid4()
    with engine('admin').begin() as c:
        c.execute(text("INSERT INTO datasets(id,status) VALUES (:id,'PENDING')"),{'id':dataset})
        c.execute(text("INSERT INTO jobs(id,dataset_id,idempotency_key,request_hash,payload,canonical_bytes) VALUES (:id,:dataset,:key,'legacy',CAST(:payload AS jsonb),:size)"),
                  {'id':identity,'dataset':dataset,'key':key,'payload':canonical_json(data).decode(),'size':len(canonical_json(data))})
    drain()
    response=client.get('/api/v1/jobs/'+str(identity)); assert response.status_code==200; clean(response.json())
    assert response.json()['state']=='PARTIAL' and response.json()['summary']['accepted']==0
    assert response.json()['summary']['rejected']==1
    with engine('admin').connect() as c:
        assert c.execute(text('SELECT count(*) FROM log_events WHERE dataset_id=:id'),{'id':dataset}).scalar()==0


def test_configured_authenticated_rate_limit_is_enforced(client):
    for _ in range(120):
        assert client.get('/api/v1/jobs/'+str(uuid4())).status_code==404
    response=client.get('/api/v1/jobs/'+str(uuid4()))
    assert response.status_code==429 and response.json()['error']=='rate_limit'


def test_A05_sessions_near_capacity_real_concurrency(client):
    # Last: expire only this isolated project's test sessions, then make a clean
    # 99-session fixture. Application cleanup is not a concurrency barrier.
    with engine('admin').begin() as c:
        c.execute(text("UPDATE sessions SET expires_at=now()-interval '1 second'"))
    with httpx.Client(base_url=os.environ['API_URL'],timeout=15) as c:
        assert c.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']}).status_code==200
    with engine('admin').begin() as c:
        for _ in range(98):
            c.execute(text("INSERT INTO sessions VALUES (:digest,now()+interval '1 hour',now())"),{'digest':hashlib.sha256(uuid4().bytes).hexdigest()})
        c.exec_driver_sql("CREATE FUNCTION remediation_session_delay() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN PERFORM pg_sleep(0.3); RETURN NEW; END $$")
        c.exec_driver_sql('CREATE TRIGGER remediation_session_delay BEFORE INSERT ON sessions FOR EACH ROW EXECUTE FUNCTION remediation_session_delay()')
    with httpx.Client(base_url=os.environ['API_URL'],timeout=15) as c:
        with futures.ThreadPoolExecutor(max_workers=2) as pool:
            codes=list(pool.map(lambda _:c.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']}).status_code,range(2)))
    assert sorted(codes)==[200,429]
    with engine('admin').connect() as c:
        assert c.execute(text('SELECT count(*) FROM sessions WHERE expires_at>now()')).scalar()==100
