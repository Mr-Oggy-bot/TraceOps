"""Authentication is installed by the existing HTTP app; CPU work is queued."""
from __future__ import annotations
import hashlib
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import text
from app.db import engine, query_one
from app.ingestion.jsonl import canonical_json
from app.ingestion.service import accept, AdmissionError
from app.retrieval.schemas import DocumentsUpload, RetrievalQuery
from app.security import REDACTION_VERSION


def enqueue(payload: dict, key: UUID, kind: str, identity: dict | None = None) -> dict:
    digest = f'{kind}-v1:' + hashlib.sha256(canonical_json(identity or payload)).hexdigest()
    try:
        result = accept(payload,str(key),digest,kind=kind)
    except AdmissionError as error:
        raise HTTPException(error.status,error.code) from None
    return result | {'status_url':f"/api/v1/jobs/{result['job_id']}"}


def upload(request: DocumentsUpload, key: UUID) -> dict:
    documents = [row.canonical() for row in request.documents]
    if len({row['id'] for row in documents}) != len(documents):
        raise HTTPException(422,'duplicate_document_id')
    payload = {'documents':documents,'chunk_tokens':request.chunk_tokens,'overlap_tokens':request.overlap_tokens,
               'schema_version':1,'redaction_version':REDACTION_VERSION}
    return enqueue(payload,key,'docs')


def search(request: RetrievalQuery, key: UUID) -> dict:
    identity = request.model_dump(mode='json')
    payload = dict(identity)
    with engine('reader').connect() as connection:
        corpus = request.corpus_id or connection.execute(text('SELECT corpus_id FROM corpus_head')).scalar()
        if not corpus or not connection.execute(text('SELECT 1 FROM corpora WHERE id=:id'),{'id':corpus}).first():
            raise HTTPException(503,'retrieval_index_not_ready')
    payload['corpus_id'] = str(corpus)
    return enqueue(payload,key,'retrieval',identity)


def evidence(identity: str) -> dict:
    try:
        chunk = UUID(identity)
    except ValueError:
        raise HTTPException(422,'invalid_evidence_id') from None
    with engine('reader').connect() as connection:
        row = query_one(connection,'''SELECT ch.data,d.data AS document,d.ingested_at FROM document_chunks ch
            JOIN document_versions d ON ch.document_id=d.id AND ch.document_version=d.version WHERE ch.id=:id''',id=chunk)
    if not row:
        raise HTTPException(404,'evidence_not_found')
    source,document = row['data'],row['document']
    if (document['text'][source['start']:source['end']] != source['excerpt'] or
        hashlib.sha256(source['excerpt'].encode()).hexdigest() != source['sha256']):
        raise HTTPException(500,'evidence_integrity_failure')
    return {'evidence_id':'doc:'+str(chunk),'source':source,'document':{'id':document['id'],'version':document['version'],
            'canonical_sha256':document['canonical_sha256'],'source_sha256':document['source_sha256'],
            'ingested_at':row['ingested_at']},'schema_version':1,'response_redaction_version':REDACTION_VERSION}
