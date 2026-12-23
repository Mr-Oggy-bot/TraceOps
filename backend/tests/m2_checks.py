"""M2 acceptance with real PostgreSQL, HTTP, ONNX and persisted FAISS.

Run explicitly on a fresh isolated project after stopping its background worker.
No fixtures are read from evaluator labels by runtime code.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.db import engine
from app.worker import claim,supervise
from app.retrieval.index import index_root,load
from app.retrieval.model import Embedder,MODEL


def doc(text='# Payment timeouts\nInspect gateway latency and authorization errors.', **changes):
    return {'id':str(uuid4()),'version':'v1','kind':'runbook','title':'Payment operations','text':text,
            'service':'payment','release':'r17','available_at':'2026-01-01T00:00:00Z'} | changes


@pytest.fixture(autouse=True)
def rate_window():
    with engine('admin').begin() as connection:
        connection.execute(text("UPDATE rate_limits SET started_at=now()-interval '2 minutes'"))


@pytest.fixture(scope='module')
def client():
    with httpx.Client(base_url=os.environ['API_URL'],timeout=20) as client:
        session=client.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']})
        assert session.status_code==200
        client.headers['Authorization']='Bearer '+session.json()['access_token']
        yield client


def submit(client,path,body,key=None):
    return client.post('/api/v1/'+path,json=body,headers={'Idempotency-Key':key or str(uuid4())})


def complete(client,response,expected='SUCCEEDED'):
    assert response.status_code==202
    identity=response.json()['job_id']
    job=claim(); assert job and str(job['id'])==identity
    assert supervise(job)
    result=client.get('/api/v1/jobs/'+identity)
    assert result.status_code==200 and result.json()['state']==expected
    return result.json()


def ingest(client,documents):
    return complete(client,submit(client,'ingest/docs',{'documents':documents}))


def query(client,**changes):
    value={'query':'payment gateway authorization timeouts','as_of':'2026-01-20T00:00:00Z'} | changes
    return complete(client,submit(client,'search/docs',value))['summary']


def test_00_missing_index_and_protected_routes(client):
    with httpx.Client(base_url=os.environ['API_URL']) as visitor:
        assert visitor.post('/api/v1/ingest/docs',json={'documents':[doc()]}).status_code==401
        assert visitor.post('/api/v1/search/docs',json={'query':'x','as_of':'2026-01-01T00:00:00Z'}).status_code==401
    assert submit(client,'search/docs',{'query':'x','as_of':'2026-01-01T00:00:00Z'}).status_code==503


def test_http_validation_and_input_redaction(client):
    invalid=doc(); invalid['service']='4111'+'1111'+'1111'+'1111'
    response=submit(client,'ingest/docs',{'documents':[invalid]})
    assert response.status_code==422
    invalid=doc(text='x\x00y')
    assert submit(client,'ingest/docs',{'documents':[invalid]}).status_code==422
    assert submit(client,'ingest/docs',{'documents':[doc()],'chunk_tokens':100}).status_code==422
    assert submit(client,'search/docs',{'query':'x','as_of':'2026-01-01T00:00:00Z','top_k':21}).status_code==422
    value=doc(text='# Secrets\r\nContact person@example.test token=synthetic-marker')
    result=ingest(client,[value])
    with engine('reader').connect() as connection:
        stored=connection.execute(text('SELECT data FROM document_versions WHERE id=:id'),{'id':value['id']}).scalar()
    assert 'example.test' not in stored['text'] and 'synthetic-marker' not in stored['text'] and '\r' not in stored['text']
    assert stored['source_sha256']==hashlib.sha256(value['text'].encode()).hexdigest()
    assert result['summary']['chunks']>0


def test_ingest_replay_conflict_and_exact_citation(client):
    value=doc(); key=str(uuid4()); body={'documents':[value]}
    response=submit(client,'ingest/docs',body,key)
    repeat=submit(client,'ingest/docs',body,key)
    assert repeat.status_code==202 and repeat.json()['job_id']==response.json()['job_id']
    complete(client,response)
    changed=value|{'text':value['text']+' changed'}
    assert submit(client,'ingest/docs',{'documents':[changed]},key).status_code==409
    result=query(client,service='payment')
    assert result['vector_candidates']>0 and result['lexical_candidates']>0 and result['items']
    item=next(item for item in result['items'] if item['document_id']==value['id'])
    evidence=client.get('/api/v1/evidence/'+item['evidence_id'])
    assert evidence.status_code==200 and evidence.json()['source']['excerpt']==item['excerpt']
    source=evidence.json()['source']
    assert value['text'][source['start']:source['end']]==source['excerpt']
    assert hashlib.sha256(source['excerpt'].encode()).hexdigest()==source['sha256']
    assert evidence.json()['document']['ingested_at']
    failed=complete(client,submit(client,'ingest/docs',{'documents':[changed]}),'FAILED')
    assert failed['summary']['error']=='document_version_conflict'


def test_pinning_reindex_future_notes_and_historical_citations(client):
    value=doc(text='# Network\nPayment gateway authorization response takes too long.',release='r18')
    future=doc(text='# Postmortem\nPayment gateway timeout investigation.',kind='note',available_at='2026-02-01T00:00:00Z')
    first=ingest(client,[value,future])['summary']['corpus_id']
    old=query(client,corpus_id=first,release='r18')
    assert old['items'] and all(item['document_id']!=future['id'] for item in old['items'])
    item=next(item for item in old['items'] if item['document_id']==value['id'])
    citation=client.get('/api/v1/evidence/'+item['evidence_id']).json()
    second=ingest(client,[value|{'version':'v2','text':'# New procedure\nInspect network route and packet loss.'}])['summary']['corpus_id']
    assert second!=first
    pinned=query(client,corpus_id=first,release='r18')
    assert pinned['corpus_id']==first
    assert next(row for row in pinned['items'] if row['id']==item['id'])['excerpt']==item['excerpt']
    assert client.get('/api/v1/evidence/'+item['evidence_id']).json()==citation
    current=query(client,release='r18')
    assert current['corpus_id']==second and all(row['document_version']=='v2' for row in current['items'])
    assert query(client,service='nonexistent')['items']==[]


def test_actual_embedding_windows_and_persistent_reload():
    import numpy as np
    embedder=Embedder()
    values=embedder.encode(['payment authorization latency','payment authorization latency','banana fruit orchard'])
    assert values.shape==(3,384) and np.allclose(values[0],values[1])
    assert float(values[0]@values[1])>float(values[0]@values[2])
    long='payment latency '*700
    assert not np.allclose(embedder.encode([long])[0],embedder.encode([long+' orchard fruit '*200])[0])
    with engine('reader').connect() as connection:
        manifest=connection.execute(text('SELECT manifest FROM corpora ORDER BY created_at DESC LIMIT 1')).scalar()
    first,chunks=load(manifest); second,again=load(manifest)
    assert first.ntotal==second.ntotal==len(chunks)==len(again)>0
    assert MODEL['dimension']==384


def test_queued_retrieval_pins_generation_before_reindex(client):
    value=doc(service='catalog',text='# Catalog\nValidate payment checkout routing configuration.')
    first=ingest(client,[value])['summary']['corpus_id']
    reindex=submit(client,'ingest/docs',{'documents':[value|{'version':'v2','text':'# Catalog\nNew catalog payment configuration.'}]})
    waiting=submit(client,'search/docs',{'query':'catalog payment configuration','service':'catalog','as_of':'2026-01-20T00:00:00Z'})
    new=complete(client,reindex)['summary']['corpus_id']
    result=complete(client,waiting)['summary']
    assert new!=first and result['corpus_id']==first and result['items']
    assert {item['document_version'] for item in result['items']}=={'v1'}
    assert {item['document_version'] for item in query(client,service='catalog')['items']}=={'v2'}


def test_missing_file_and_model_manifest_mismatch():
    with engine('reader').connect() as connection:
        manifest=connection.execute(text('SELECT manifest FROM corpora ORDER BY created_at DESC LIMIT 1')).scalar()
    bad=manifest|{'model':MODEL|{'dimension':12}}
    with pytest.raises(RuntimeError,match='retrieval_index_missing_or_invalid'): load(bad)
    path=index_root()/manifest['path']/'lexical.json'; hidden=path.with_suffix('.test-saved')
    path.rename(hidden)
    try:
        with pytest.raises(RuntimeError,match='retrieval_index_missing_or_invalid'): load(manifest)
        startup=subprocess.run([sys.executable,'-m','app.worker','--once'],capture_output=True,timeout=15)
        assert startup.returncode==0 and b'retrieval_index_unavailable' in startup.stdout
    finally: hidden.rename(path)
    assert load(manifest)[0].ntotal>0


def test_numeric_uuid_document_identity_survives_output_policy(client):
    value=doc(id='12345678-1234-1234-1234-123456789012',service='numeric',text='# Numeric\nDocument identity verification.')
    ingest(client,[value])
    found=query(client,service='numeric')['items']
    assert len(found)==1 and found[0]['document_id']==value['id']
    result=client.get('/api/v1/evidence/'+found[0]['evidence_id'])
    assert result.status_code==200 and result.json()['document']['id']==value['id']


def test_real_runtime_grants_and_kind_immutability():
    for role in ('api','worker','reader'):
        for table in ('document_versions','document_chunks','corpora','corpus_chunks'):
            with pytest.raises(DBAPIError) as error,engine(role).begin() as connection:
                connection.execute(text(f'DELETE FROM {table}'))
            assert error.value.orig.sqlstate=='42501'
        with pytest.raises(DBAPIError) as error,engine(role).begin() as connection:
            connection.execute(text("UPDATE document_versions SET content_hash='changed'"))
        assert error.value.orig.sqlstate=='42501'
    with engine('reader').connect() as connection:
        corpus=connection.execute(text('SELECT corpus_id FROM corpus_head')).scalar()
    with pytest.raises(DBAPIError) as error,engine('worker').begin() as connection:
        connection.execute(text('UPDATE corpus_head SET corpus_id=:id'),{'id':corpus})
    assert error.value.orig.sqlstate=='42501'
    with pytest.raises(DBAPIError) as error,engine('worker').begin() as connection:
        connection.execute(text("UPDATE jobs SET kind='retrieval' WHERE kind='docs'"))
    assert error.value.orig.sqlstate=='42501'
    with pytest.raises(DBAPIError) as error,engine('api').connect() as connection:
        connection.execute(text('SELECT * FROM document_versions'))
    assert error.value.orig.sqlstate=='42501'


def test_corrupt_generation_fails_and_rebuild_preserves_citation(client):
    value=doc(text='# Restoration\nRebuild index from retained canonical text.')
    result=ingest(client,[value])['summary']
    old=query(client,corpus_id=result['corpus_id'])['items'][0]['evidence_id']
    before=client.get('/api/v1/evidence/'+old).json()
    with engine('reader').connect() as connection:
        manifest=connection.execute(text('SELECT manifest FROM corpora WHERE id=:id'),{'id':result['corpus_id']}).scalar()
    path=index_root()/manifest['path']/'vectors.faiss'
    original=path.read_bytes()
    try:
        path.write_bytes(b'injected-test-corruption')
        response=submit(client,'search/docs',{'query':'restoration','as_of':'2026-01-20T00:00:00Z'})
        failed=complete(client,response,'FAILED')
        assert failed['summary']['error']=='retrieval_index_missing_or_invalid'
        assert client.get('/api/v1/evidence/'+old).json()==before
        rebuilt=ingest(client,[value])['summary']
        assert rebuilt['corpus_id']!=result['corpus_id'] and query(client)['items']
    finally: path.write_bytes(original)


@pytest.mark.parametrize('after_commit',[False,True])
def test_process_death_around_pointer_commit(client,after_commit):
    with engine('reader').connect() as connection:
        previous=connection.execute(text('SELECT corpus_id FROM corpus_head')).scalar()
    response=submit(client,'ingest/docs',{'documents':[doc()]}); assert response.status_code==202
    job=claim(); assert job
    if after_commit:
        injection="original=w.finish\ndef stop(*a,**k):\n r=original(*a,**k)\n os._exit(88)\nw.finish=stop\n"
    else:
        injection="from sqlalchemy import event\ndef stop(conn,cursor,statement,*args):\n if statement.startswith('INSERT INTO corpus_head'): os._exit(88)\nevent.listen(engine('worker'),'after_cursor_execute',stop)\n"
    code="import os\nfrom app.db import engine\nimport app.retrieval.worker as w\nfrom sqlalchemy import text\n"+injection+f"with engine('worker').connect() as c: j=dict(c.execute(text('SELECT * FROM jobs WHERE id=:id'),{{'id':{str(job['id'])!r}}}).mappings().one())\nw.execute(j)\n"
    child=subprocess.run([sys.executable,'-c',code],timeout=30,capture_output=True)
    assert child.returncode==88
    with engine('reader').connect() as connection:
        active=connection.execute(text('SELECT corpus_id FROM corpus_head')).scalar()
    if after_commit:
        assert active==job['dataset_id']
        assert client.get('/api/v1/jobs/'+str(job['id'])).json()['state']=='SUCCEEDED'
        assert claim() is None
    else:
        assert active==previous
        with engine('admin').begin() as connection:
            connection.execute(text("UPDATE jobs SET lease_until=now()-interval '1 second' WHERE id=:id"),{'id':job['id']})
        replacement=claim(); assert replacement['generation']==2 and supervise(replacement)
    assert query(client)['items']
