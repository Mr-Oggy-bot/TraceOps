"""Run after an actual 002->003 upgrade of the pre-fix baseline project."""
import json
import os
from datetime import datetime,timedelta
import httpx
from sqlalchemy import text
from app.db import engine
from checks import CARD,clean


def test_legacy_evidence_and_search_are_sanitized_without_rewriting():
    with httpx.Client(base_url=os.environ['API_URL'],timeout=20) as client:
        result=client.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']})
        assert result.status_code==200
        client.headers['Authorization']='Bearer '+result.json()['access_token']
        with engine('admin').connect() as c:
            rows=c.execute(text("SELECT l.dataset_id,l.id,l.data FROM log_events l JOIN datasets d ON d.id=l.dataset_id WHERE d.status='READY' AND l.data::text LIKE :pattern"),{'pattern':'%'+CARD+'%'}).all()
        assert rows, 'legacy fixture must actually contain sensitive synthetic bytes'
        for dataset,identity,data in rows:
            response=client.get(f'/api/v1/evidence/{dataset}:{identity}'); assert response.status_code==200; clean(response.json())
            stamp=datetime.fromisoformat(data['ts']); start=stamp-timedelta(minutes=1); end=stamp+timedelta(minutes=1)
            response=client.post('/api/v1/search/logs',json={'dataset_id':str(dataset),'start':start.isoformat(),'end':end.isoformat()})
            assert response.status_code==200 and response.json()['items']; clean(response.json())
            response=client.get('/api/v1/incidents',params={'dataset_id':str(dataset)})
            assert response.status_code==200; clean(response.json())


def test_backfill_is_exact_and_runtime_updates_denied():
    from app.ingestion.jsonl import canonical_json
    from sqlalchemy.exc import DBAPIError
    import pytest
    with engine('admin').connect() as c:
        for row in c.execute(text('SELECT canonical_bytes,payload FROM jobs')):
            assert row[0]==len(canonical_json(row[1]))
    with pytest.raises(DBAPIError) as error,engine('api').begin() as c:
        c.execute(text("UPDATE jobs SET request_hash='changed'"))
    assert error.value.orig.sqlstate=='42501'


def test_over_budget_legacy_data_is_preserved_and_new_admission_refused():
    from checks import small
    from app.api import Upload
    import hashlib
    from uuid import uuid4
    value=small()
    with httpx.Client(base_url=os.environ['API_URL'],timeout=15) as client:
        token=client.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']}).json()['access_token']
        client.headers['Authorization']='Bearer '+token
        with engine('admin').connect() as c:
            charged=c.execute(text('SELECT sum(canonical_bytes) FROM jobs')).scalar()
            before=c.execute(text('SELECT count(*) FROM jobs')).scalar()
            digest=hashlib.sha256(Upload(**value).model_dump_json().encode()).hexdigest()
            existing=c.execute(text('SELECT id,idempotency_key FROM jobs WHERE request_hash=:digest LIMIT 1'),{'digest':digest}).first()
        assert charged>64*1024*1024
        response=client.post('/api/v1/ingest/logs',json=value,headers={'Idempotency-Key':str(uuid4())})
        assert response.status_code==429 and response.json()['error']=='storage_budget_exhausted'
        assert existing, 'legacy replay fixture must exist'
        response=client.post('/api/v1/ingest/logs',json=value,headers={'Idempotency-Key':str(existing[1])})
        assert response.status_code==202 and response.json()['job_id']==str(existing[0])
        with engine('admin').connect() as c:
            assert c.execute(text('SELECT count(*) FROM jobs')).scalar()==before
