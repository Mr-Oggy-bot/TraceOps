"""Trusted publication/control writes; evidence reads use separate credentials."""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import os
import resource
from uuid import UUID
from sqlalchemy import text
from app.db import engine, query_one
from app.ingestion.jsonl import canonical_json
from app.retrieval.chunks import chunk_document
from app.retrieval.index import build, hybrid, load
from app.retrieval.model import Embedder


def verify_active() -> bool:
    """Validate the referenced generation on worker start; allow repair ingestion."""
    with engine('reader').connect() as connection:
        manifest = connection.execute(text('SELECT c.manifest FROM corpora c JOIN corpus_head h ON h.corpus_id=c.id')).scalar()
    if manifest:
        load(manifest)
    return manifest is not None


def finish(job: dict, summary: dict, *, failure: bool = False, publish=None) -> bool:
    with engine('worker').begin() as connection:
        current = query_one(connection, "SELECT generation,state,lease_until>clock_timestamp() AS live FROM jobs WHERE id=:id FOR UPDATE", id=job['id'])
        if not current or current['generation'] != job['generation'] or current['state'] != 'RUNNING' or not current['live']:
            return False
        if publish:
            publish(connection)
        summary['peak_rss_mib'] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024, 2)
        changed = connection.execute(text("UPDATE jobs SET state=:state,summary=CAST(:summary AS jsonb),completed_at=now() WHERE id=:id AND generation=:g AND lease_until>clock_timestamp()"),
                                     {'state':'FAILED' if failure else 'SUCCEEDED','summary':canonical_json(summary).decode(),'id':job['id'],'g':job['generation']})
        if changed.rowcount != 1:
            raise RuntimeError('retrieval_lease_expired')
        connection.execute(text("UPDATE datasets SET status=:status,summary=CAST(:summary AS jsonb) WHERE id=:id"),
                           {'status':'FAILED' if failure else 'READY','summary':canonical_json(summary).decode(),'id':job['dataset_id']})
    return True


def corpus(job: dict, embedder: Embedder) -> bool:
    import shutil
    from app.retrieval.index import index_root
    if shutil.disk_usage(index_root()).free<512*1024*1024:
        return finish(job,{'error':'index_disk_headroom_exhausted'},failure=True)
    payload = job['payload']
    with engine('reader').connect() as connection:
        previous = connection.execute(text('SELECT corpus_id FROM corpus_head')).scalar()
        existing = connection.execute(text('''SELECT DISTINCT d.id,d.version,d.data,d.ingested_at FROM document_versions d
            JOIN document_chunks ch ON ch.document_id=d.id AND ch.document_version=d.version
            JOIN corpus_chunks cc ON cc.chunk_id=ch.id WHERE cc.corpus_id=:corpus'''), {'corpus':previous}).mappings().all()
        versions = {}
        for document in payload['documents']:
            old = query_one(connection,'SELECT content_hash,ingested_at FROM document_versions WHERE id=:id AND version=:version',id=document['id'],version=document['version'])
            digest = hashlib.sha256(canonical_json(document)).hexdigest()
            if old and old['content_hash'] != digest:
                return finish(job, {'error':'document_version_conflict'},failure=True)
            versions[(document['id'],document['version'])] = (digest,old)
    documents = {str(row['id']):(row['data'],row['ingested_at'].isoformat()) for row in existing}
    for document in payload['documents']:
        old = versions[(document['id'],document['version'])][1]
        stamp = old['ingested_at'].isoformat() if old else datetime.now(timezone.utc).isoformat()
        documents[document['id']] = (document,stamp)
    chunks = []
    for document,stamp in documents.values():
        chunks.extend([row | {'ingested_at':stamp} for row in chunk_document(document,payload['chunk_tokens'],payload['overlap_tokens'])])
    chunks.sort(key=lambda row:row['id'])
    if not 1 <= len(chunks) <= 1024:
        return finish(job,{'error':'corpus_chunk_limit'},failure=True)
    relative = f"{job['dataset_id']}/{job['generation']}"
    manifest = build(relative,chunks,embedder)
    load(manifest)  # verify durable generation before any pointer transaction

    def publish(connection):
        active = connection.execute(text('SELECT corpus_id FROM corpus_head FOR UPDATE')).scalar()
        if active != previous:
            raise RuntimeError('corpus_changed_before_publication')
        for document in payload['documents']:
            digest,old = versions[(document['id'],document['version'])]
            if not old:
                connection.execute(text('INSERT INTO document_versions(id,version,content_hash,data,ingested_at,created_job) VALUES (:id,:version,:hash,CAST(:data AS jsonb),:stamp,:job)'),
                                   {'id':document['id'],'version':document['version'],'hash':digest,'data':canonical_json(document).decode(),
                                    'stamp':documents[document['id']][1],'job':job['id']})
        for row in chunks:
            connection.execute(text('INSERT INTO document_chunks(id,document_id,document_version,data,created_job) VALUES (:id,:document,:version,CAST(:data AS jsonb),:job) ON CONFLICT(id) DO NOTHING'),
                               {'id':row['id'],'document':row['document_id'],'version':row['document_version'],'data':canonical_json(row).decode(),'job':job['id']})
        connection.execute(text('INSERT INTO corpora(id,created_job,manifest) VALUES (:id,:job,CAST(:manifest AS jsonb))'),
                           {'id':job['dataset_id'],'job':job['id'],'manifest':canonical_json(manifest).decode()})
        for row in chunks:
            connection.execute(text('INSERT INTO corpus_chunks VALUES (:corpus,:chunk)'), {'corpus':job['dataset_id'],'chunk':row['id']})
        connection.execute(text('INSERT INTO corpus_head VALUES (true,:id) ON CONFLICT(singleton) DO UPDATE SET corpus_id=EXCLUDED.corpus_id'),{'id':job['dataset_id']})
    return finish(job,{'corpus_id':str(job['dataset_id']),'documents':len(documents),'chunks':len(chunks),'model':manifest['model']},publish=publish)


def retrieve(job: dict, embedder: Embedder) -> bool:
    request = job['payload']
    with engine('reader').connect() as connection:
        manifest = connection.execute(text('SELECT manifest FROM corpora WHERE id=:id'), {'id':request['corpus_id']}).scalar()
    if not manifest:
        return finish(job,{'error':'retrieval_corpus_not_found'},failure=True)
    result = hybrid(manifest,request,embedder)
    return finish(job,result | {'corpus_id':request['corpus_id']})


def execute(job: dict) -> bool:
    # Parent supervisor owns whole-attempt cancellation and bounded retries.
    try:
        embedder = Embedder()
        return corpus(job,embedder) if job['kind']=='docs' else retrieve(job,embedder)
    except (OSError,ValueError,RuntimeError) as error:
        allowed = {'retrieval_index_missing_or_invalid','embedding_model_missing_or_invalid','invalid_embedding'}
        code = str(error) if str(error) in allowed else 'retrieval_processing_failed'
        return finish(job,{'error':code},failure=True)
