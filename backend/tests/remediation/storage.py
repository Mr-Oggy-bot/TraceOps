"""A01 real 64 MiB boundary, compressed payload and atomic admission checks."""
import concurrent.futures as futures
import math
from uuid import uuid4
import pytest
from sqlalchemy import event,text
from app.db import engine
from app.ingestion.jsonl import canonical_json
from app.ingestion.service import accept,AdmissionError
from app.worker import claim,publish
from checks import prepared,drain

CAP=64*1024*1024


def used():
    with engine('admin').connect() as c:
        return int(c.execute(text('SELECT coalesce(sum(canonical_bytes),0) FROM jobs')).scalar())


def counts():
    with engine('admin').connect() as c:
        return (c.execute(text('SELECT count(*) FROM jobs')).scalar(),c.execute(text('SELECT count(*) FROM datasets')).scalar(),used())


def sized(target):
    value=prepared(); original=value['logs'][0]
    value['logs']=[original|{'id':str(uuid4()),'message':'x'} for _ in range(max(1,math.ceil(target/8000)))]
    remaining=target-len(canonical_json(value)); assert remaining>=0
    for row in value['logs']:
        extra=min(8191,remaining); row['message']+='x'*extra; remaining-=extra
    assert remaining==0 and len(canonical_json(value))==target
    return value


def test_rollback_duplicate_and_recovery_do_not_change_charge():
    value=prepared(); before=counts()
    def fail(conn,cursor,statement,parameters,context,executemany):
        if statement.startswith('INSERT INTO jobs'): raise RuntimeError('test_failure_after_dataset_insert')
    event.listen(engine('api'),'before_cursor_execute',fail)
    try:
        with pytest.raises(RuntimeError): accept(value,str(uuid4()))
    finally: event.remove(engine('api'),'before_cursor_execute',fail)
    assert counts()==before
    key=str(uuid4()); result=accept(value,key); charged=used()
    assert charged==before[2]+len(canonical_json(value))
    assert accept(value,key)['job_id']==result['job_id'] and used()==charged
    drain(); assert used()==charged
    with engine('admin').connect() as c:
        for row in c.execute(text('SELECT canonical_bytes,payload FROM jobs')):
            assert row[0]==len(canonical_json(row[1]))


def test_exact_cap_concurrent_near_boundary_and_replay():
    small=prepared(); size=len(canonical_json(small))
    big=sized(4*1024*1024)
    while CAP-used()>len(canonical_json(big))+2*size:
        accept(big,str(uuid4())); drain()
    fill=CAP-used()-(2*size-1)
    assert fill>1000
    accept(sized(fill),str(uuid4())); drain()
    keys=[str(uuid4()),str(uuid4())]
    def request(key):
        try: return (202,accept(small,key))
        except AdmissionError as exc: return (exc.status,exc.code)
    with futures.ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(request,keys))
    assert sorted(row[0] for row in results)==[202,429]
    assert CAP-used()==size-1
    drain()
    # Fill the final byte-exact gap with a valid payload, not a fake counter.
    final=sized(size-1); key=str(uuid4()); accepted=accept(final,key); drain()
    assert used()==CAP
    before=counts()
    with pytest.raises(AdmissionError) as exc: accept(small,str(uuid4()))
    assert exc.value.status==429 and exc.value.code=='storage_budget_exhausted'
    assert counts()==before
    assert accept(final,key)['job_id']==accepted['job_id'] and counts()==before
    # Also verify the public boundary at the real cap. Expire only isolated
    # fixture sessions left by the separate session-cap test, then bootstrap.
    import os,httpx
    from checks import small as upload_small
    with engine('admin').begin() as c:
        c.execute(text("UPDATE sessions SET expires_at=now()-interval '1 second'"))
    with httpx.Client(base_url=os.environ['API_URL'],timeout=15) as client:
        token=client.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']}).json()['access_token']
        response=client.post('/api/v1/ingest/logs',json=upload_small(),headers={'Authorization':'Bearer '+token,'Idempotency-Key':str(uuid4())})
        assert response.status_code==429 and response.json()['error']=='storage_budget_exhausted'
    assert counts()==before
    with engine('admin').connect() as c:
        assert sum(len(canonical_json(row[0])) for row in c.execute(text('SELECT payload FROM jobs')))==CAP
        # Compression remains present, but no longer determines the charged unit.
        assert c.execute(text('SELECT sum(pg_column_size(payload)) FROM jobs')).scalar()<CAP
