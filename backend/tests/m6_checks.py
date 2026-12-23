"""Real local M6 API/DB checks. Queue owned by fixtures; worker must be stopped."""
import hashlib
import io
import json
import os
import time
from uuid import uuid4
from urllib.parse import quote

import httpx
import pytest
from sqlalchemy import text

from app.db import engine
from app.investigations import exports
from tests import m3_checks as m3

client=m3.client
scope=m3.scope
reset_window=m3.reset_window


def path(identity,format='markdown'):
    return f'/api/v1/investigations/{identity}/export?format={quote(format,safe="")}'


@pytest.fixture(scope='module')
def completed(client,scope):
    return m3.finish(client,m3.start(client,scope))


@pytest.mark.parametrize('format',['markdown','pdf'])
def test_real_export_canonical_fidelity_no_inference(client,completed,format):
    from pypdf import PdfReader
    identity=completed['id']
    with engine('admin').connect() as c:
        before=c.execute(text('SELECT count(*) FROM provider_intents')).scalar()
        events=c.execute(text('SELECT count(*) FROM investigation_events')).scalar()
    response=client.get(path(identity,format));assert response.status_code==200,response.text[:100]
    if format=='markdown':data=response.text
    else:data='\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(response.content)).pages)
    assert identity in data and completed['report']['summary'] in data
    assert 'unverified_hypothesis' in data and 'Causation has not been verified.' in data
    for observation in completed['report']['observations']:
        if format=='markdown':assert json.dumps(observation['quote'],ensure_ascii=False) in data
        else:assert observation['quote'].replace('\n',' ') in data.replace('\n',' ')
    for ref in completed['report']['evidence_ids']:
        assert ref in data
        canonical=client.get(f'/api/v1/investigations/{identity}/evidence/{ref}').json()
        if format=='markdown':assert json.dumps(canonical['excerpt'],ensure_ascii=False) in data
    assert response.headers['cache-control']=='no-store'
    assert response.headers['content-disposition'].endswith('.pdf"' if format=='pdf' else '.md"')
    with engine('admin').connect() as c:
        assert c.execute(text('SELECT count(*) FROM provider_intents')).scalar()==before
        assert c.execute(text('SELECT count(*) FROM investigation_events')).scalar()==events


def test_real_authentication_scope_expiry_revocation_and_capabilities(client,completed):
    identity=completed['id']
    with httpx.Client(base_url=os.environ['API_URL'],timeout=20) as visitor:
        assert visitor.get(path(identity)).status_code==401
        assert visitor.get(path(identity),headers={'Authorization':'Bearer invalid'}).status_code==401
        token=visitor.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']}).json()['access_token']
        header={'Authorization':'Bearer '+token}
        assert visitor.get(path(identity),headers=header|{'X-Resource-Scope':'foreign'}).status_code==403
        assert visitor.get(path(uuid4()),headers=header).status_code==404
        # Shared single-user scope intentionally permits another investigator.
        assert visitor.get(path(identity),headers=header).status_code==200
        with engine('admin').begin() as c:
            c.execute(text("UPDATE sessions SET expires_at=now()-interval '1 second' WHERE digest=:digest"),{'digest':hashlib.sha256(token.encode()).hexdigest()})
        assert visitor.get(path(identity,'pdf'),headers=header).status_code==401
        token=visitor.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']}).json()['access_token'];header={'Authorization':'Bearer '+token}
        assert visitor.delete('/api/v1/session',headers=header).status_code==204
        assert visitor.get(path(identity),headers=header).status_code==401
        evaluation=visitor.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET'],'X-Session-Purpose':'evaluation'})
        assert evaluation.status_code==200
        header={'Authorization':'Bearer '+evaluation.json()['access_token']}
        for suffix in ('/export?format=markdown','/export?format=pdf','/export-authorization'):
            assert visitor.get(f'/api/v1/investigations/{identity}'+suffix,headers=header).status_code==403


def test_nonterminal_unavailable_and_all_terminal_outcomes(client,scope):
    accepted=m3.start(client,scope);identity=accepted.json()['investigation_id']
    assert client.get(path(identity)).status_code==409
    result=m3.finish(client,accepted);assert client.get(path(identity)).status_code==200
    inconclusive=m3.finish(client,m3.start(client,scope,options={'dataset_id':scope['dataset_id'],'corpus_id':scope['corpus_id'],'release':'no-matching-release'}))
    assert inconclusive['state']=='INCONCLUSIVE'
    assert client.get(path(inconclusive['id'],'pdf')).status_code==200


def test_run_membership_and_terminal_minimal_failure_via_real_store(client,scope):
    from app.worker import claim
    from app.investigations import store
    accepted=m3.start(client,scope);job=claim();assert str(job['id'])==accepted.json()['investigation_id']
    assert store.finalize(job,{'status':'FAILED','unknowns':['synthetic_execution_failure']})
    for format in ('markdown','pdf'):
        response=client.get(path(job['id'],format));assert response.status_code==200
        if format=='markdown':assert 'synthetic_execution_failure' in response.text and 'not a completed diagnosis' in response.text
    other=m3.finish(client,m3.start(client,scope))
    original=exports.load(other['id']);run,evidence=original
    run['report']=run['report']|{'evidence_ids':['doc:'+str(uuid4())]}
    with pytest.raises(exports.ExportError,match='not_in_investigation'):exports.project(run,evidence)


def test_response_error_codes_and_server_header_injection_refused(client,completed):
    identity=completed['id']
    for format in ('html','../../secret','https://exfil.invalid', 'pdf\r\nX-Evil:yes'):
        response=client.get(path(identity,format));assert response.status_code==422
        assert 'X-Evil' not in response.headers
    response=client.get(path(identity),headers={'Host':'public.example','X-Forwarded-Host':'localhost'})
    assert response.status_code==403
    response=client.get(path(identity),headers={'Origin':'https://evil.example','X-Forwarded-Proto':'https'})
    assert response.status_code==403


def test_runtime_reader_has_no_private_or_write_capabilities(client,completed):
    from sqlalchemy.exc import DBAPIError
    for query in ('SELECT * FROM evaluation_runs','SELECT * FROM provider_intents','SELECT * FROM checkpoints','DELETE FROM investigations'):
        with pytest.raises(DBAPIError) as error,engine('reader').begin() as c:c.execute(text(query))
        assert error.value.orig.sqlstate=='42501'
