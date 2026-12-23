"""Trusted fenced persistence; model-facing evidence tools never use this module."""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
from sqlalchemy import text
from app.db import engine, query_one
from app.ingestion.jsonl import canonical_json
from app.investigations.schemas import TERMINAL


@contextmanager
def owned(job: dict):
    with engine('worker').begin() as connection:
        row=query_one(connection,'SELECT state,generation,lease_until>clock_timestamp() AS live FROM jobs WHERE id=:id FOR UPDATE',id=job['id'])
        if not row or row['state']!='RUNNING' or row['generation']!=job['generation'] or not row['live']:
            raise RuntimeError('stale_investigation_attempt')
        yield connection


def append_event(connection,job: dict,data: dict) -> None:
    sequence=connection.execute(text('SELECT coalesce(max(seq),0)+1 FROM investigation_events WHERE investigation_id=:id'),{'id':job['id']}).scalar()
    if sequence>64: raise RuntimeError('event_budget_exhausted')
    connection.execute(text('INSERT INTO investigation_events VALUES (:id,:seq,:attempt,CAST(:data AS jsonb))'),
                       {'id':job['id'],'seq':sequence,'attempt':job['generation'],'data':canonical_json(data).decode()})


def phase(job: dict,state: str) -> None:
    with owned(job) as connection:
        connection.execute(text('UPDATE investigations SET state=:state,attempt=:attempt WHERE id=:id'),
                           {'id':job['id'],'state':state,'attempt':job['generation']})
        append_event(connection,job,{'type':'phase','state':state})


def tool_result(job: dict,result: dict) -> None:
    with owned(job) as connection:
        for item in result['evidence_items']:
            connection.execute(text('INSERT INTO investigation_evidence VALUES (:id,:evidence,:attempt,CAST(:data AS jsonb)) ON CONFLICT DO NOTHING'),
                               {'id':job['id'],'evidence':item['evidence_id'],'attempt':job['generation'],'data':canonical_json(item).decode()})
        connection.execute(text('INSERT INTO investigation_tools VALUES (:id,:tool,:attempt,CAST(:data AS jsonb)) ON CONFLICT DO NOTHING'),
                           {'id':job['id'],'tool':result['tool_name'],'attempt':job['generation'],'data':canonical_json(result).decode()})
        append_event(connection,job,{'type':'tool','tool':result['tool_name'],'status':result['status'],'elapsed_ms':result['elapsed_ms']})


def evidence(identity) -> list[dict]:
    with engine('reader').connect() as connection:
        return list(connection.execute(text('SELECT data FROM investigation_evidence WHERE investigation_id=:id ORDER BY evidence_id'),{'id':identity}).scalars())


def traces(identity) -> list[dict]:
    with engine('reader').connect() as connection:
        return list(connection.execute(text('SELECT data FROM investigation_tools WHERE investigation_id=:id ORDER BY tool'),{'id':identity}).scalars())


def finalize(job: dict,report: dict) -> bool:
    with owned(job) as connection:
        existing=query_one(connection,'SELECT state FROM investigations WHERE id=:id',id=job['id'])
        if existing['state'] in TERMINAL: return False
        state=report['status']
        connection.execute(text('UPDATE investigations SET state=:state,attempt=:attempt,report=CAST(:report AS jsonb),completed_at=now() WHERE id=:id'),
                           {'id':job['id'],'state':state,'attempt':job['generation'],'report':canonical_json(report).decode()})
        append_event(connection,job,{'type':'terminal','state':state})
        job_state='FAILED' if state=='FAILED' else 'PARTIAL' if state=='PARTIAL' else 'SUCCEEDED'
        connection.execute(text('UPDATE jobs SET state=:state,summary=CAST(:data AS jsonb),completed_at=now() WHERE id=:id'),
                           {'id':job['id'],'state':job_state,'data':canonical_json({'investigation_id':str(job['id']),'status':state}).decode()})
        connection.execute(text('UPDATE datasets SET status=:state,summary=CAST(:data AS jsonb) WHERE id=:id'),
                           {'id':job['dataset_id'],'state':'FAILED' if job_state=='FAILED' else 'READY',
                            'data':canonical_json({'investigation_id':str(job['id']),'status':state}).decode()})
    return True
