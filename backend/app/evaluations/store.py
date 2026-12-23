"""Trusted evaluator publication, never mounted as a model capability."""
import hashlib
import time
from sqlalchemy import text
from app.db import engine
from app.ingestion.jsonl import canonical_json
from app.evaluations.schemas import Publication
from app.evaluations.metrics import aggregate
from app.evaluations.v2 import parse_publication,aggregate_v2

def publish(value: dict) -> dict:
    deadline=time.monotonic()+30
    def budget():
        if time.monotonic()>deadline:raise TimeoutError('evaluation_publication_deadline')
    report=parse_publication(value)
    payload=report.model_dump(mode='json');encoded=canonical_json(payload)
    expected=(aggregate_v2 if report.schema_version>=2 else aggregate)(payload['results'])
    for strategy in expected:
        actual=payload['metrics'][strategy]
        if report.manifest.human_audit=='pending' and actual['human_citation_support']!=expected[strategy]['human_citation_support']:
            raise ValueError('human_audit_not_supplied')
        for key,value in expected[strategy].items():
            if key!='human_citation_support' and actual[key]!=value:raise ValueError('evaluation_metrics_mismatch')
    if len(encoded)>2*1024*1024:raise ValueError('evaluation_payload_limit')
    digest=hashlib.sha256(encoded).hexdigest()
    with engine('admin').begin() as connection:
        connection.execute(text('SET LOCAL ROLE traceops_evaluator'))
        connection.execute(text('SELECT pg_advisory_xact_lock(7020)'))
        old=connection.execute(text('SELECT id,content_hash FROM evaluation_runs WHERE publication_key=:key'),{'key':report.publication_key}).first()
        if old:
            if old.content_hash!=digest:raise ValueError('evaluation_publication_conflict')
            return {'id':str(old.id),'replayed':True}
        if connection.execute(text('SELECT coalesce(sum(canonical_bytes),0) FROM evaluation_runs')).scalar()+len(encoded)>16*1024*1024:raise ValueError('evaluation_storage_limit')
        paired_scopes={}
        for row in report.results:
            budget()
            run=connection.execute(text('SELECT state,snapshot,report FROM investigations WHERE id=:id'),{'id':row.investigation_id}).mappings().first()
            if not run or run['state']!=row.status:raise ValueError('evaluation_run_not_terminal')
            snapshot=run['snapshot']
            scope={key:value for key,value in snapshot.items() if key not in {'strategy','request_correlation_id'}}
            pair=(row.case_id,row.repetition)
            if paired_scopes.setdefault(pair,scope)!=scope:raise ValueError('evaluation_pair_scope_mismatch')
            if (snapshot['dataset_id']!=str(report.manifest.dataset_id) or snapshot['corpus_id']!=str(report.manifest.corpus_id)
                or snapshot.get('strategy','agent')!=row.strategy or snapshot['question']!=row.question
                or snapshot['provider_config']['provider']!='offline'
                or snapshot['provider_config']['model']!=report.manifest.model_version
                or snapshot['graph_version']!=report.manifest.graph_version or snapshot['prompt_version']!=report.manifest.prompt_version
                or snapshot['tool_version']!=report.manifest.tool_version):raise ValueError('evaluation_run_scope_mismatch')
            if row.summary!=run['report'].get('summary','') or row.evidence_ids!=run['report'].get('evidence_ids',[]):raise ValueError('evaluation_report_mismatch')
            if report.schema_version>=2 and row.raw_primary_statement!=(run['report'].get('primary_hypothesis') or {}).get('statement'):
                raise ValueError('evaluation_raw_prose_mismatch')
        connection.execute(text('INSERT INTO evaluation_runs(id,publication_key,content_hash,canonical_bytes,payload) VALUES (:id,:key,:hash,:bytes,CAST(:payload AS jsonb))'),
            {'id':report.id,'key':report.publication_key,'hash':digest,'bytes':len(encoded),'payload':encoded.decode()})
        for row in report.results:
            budget()
            connection.execute(text('INSERT INTO evaluation_links VALUES (:evaluation,:case,:strategy,:repeat,:run)'),
                {'evaluation':report.id,'case':row.case_id,'strategy':row.strategy,'repeat':row.repetition,'run':row.investigation_id})
    return {'id':str(report.id),'replayed':False}
