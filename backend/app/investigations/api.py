"""Protected control API. Secrets stay in existing session/bootstrap boundary."""
from __future__ import annotations
import asyncio
from datetime import datetime,timedelta,timezone
import hashlib
import json
import time
from uuid import UUID,uuid4
from fastapi import APIRouter,Depends,Header,HTTPException,Request
from fastapi.responses import StreamingResponse,Response
from sqlalchemy import text
from app import auth
from app.db import engine,query_one
from app.ingestion.jsonl import canonical_json
from app.ingestion.service import accept,AdmissionError
from app.investigations.schemas import OWNED_VERSIONS,Start,Feedback,TERMINAL,GRAPH_VERSION,PROMPT_VERSION,TOOL_VERSION
from app.investigations.providers import settings,ProviderError
from app.investigations import store
from app.search import Filters
from app.security import safe_output,REDACTION_VERSION
from app.telemetry import correlation_id
from app.telemetry import span
from app.investigations import exports

router=APIRouter(prefix='/api/v1')
streams=0


def check_owner(snapshot, item):
    # Preserve historical records without silently serving known foreign logs.
    if item.get('source_type') not in {'log','aggregate'}:
        return
    source=item.get('source',{})
    owner=source.get('filters',source).get('incident_id')
    if (owner is not None or item.get('tool_version') in OWNED_VERSIONS) and owner!=snapshot.get('incident_id'):
        raise HTTPException(409,'evidence_scope_mismatch')


def get_run(identity: UUID) -> dict:
    with engine('reader').connect() as connection:
        row=query_one(connection,'SELECT * FROM investigations WHERE id=:id',id=identity)
    if not row: raise HTTPException(404,'investigation_not_found')
    return dict(row)


@router.get('/datasets')
def datasets(user=Depends(auth.authenticate)):
    with engine('reader').connect() as connection:
        rows=connection.execute(text("SELECT id,created_at,summary FROM datasets d WHERE status='READY' AND EXISTS(SELECT 1 FROM incidents i WHERE i.dataset_id=d.id) ORDER BY created_at DESC,id LIMIT 50")).mappings().all()
    return {'items':[safe_output(dict(row)) for row in rows]}


@router.post('/investigations',status_code=202)
def start(request: Start,idempotency_key: UUID=Header(),user=Depends(auth.investigator)):
    options=request.options
    try: provider=settings(options.provider)
    except ProviderError as error: raise HTTPException(503,str(error)) from None
    with engine('reader').connect() as connection:
        row=connection.execute(text("SELECT i.data,d.summary FROM incidents i JOIN datasets d ON d.id=i.dataset_id WHERE i.dataset_id=:dataset AND i.id=:id AND d.status='READY'"),
                               {'dataset':options.dataset_id,'id':request.incident_id}).mappings().first()
        corpus=options.corpus_id or connection.execute(text('SELECT corpus_id FROM corpus_head')).scalar()
        if not row: raise HTTPException(404,'incident_not_found')
        if not corpus or not connection.execute(text('SELECT 1 FROM corpora WHERE id=:id'),{'id':corpus}).first():
            raise HTTPException(503,'retrieval_index_not_ready')
    incident=row['data']
    completeness={key:row['summary'][key] for key in ('accepted','rejected') if type(row['summary'].get(key)) is int}
    if isinstance(row['summary'].get('duplicates'),list):
        completeness['duplicates']=len(row['summary']['duplicates'])
    moment=datetime.fromisoformat(incident['started_at'])
    begin=options.start or (moment-timedelta(minutes=10)).isoformat()
    end=options.end or (datetime.fromisoformat(incident['ended_at'])+timedelta(minutes=1)).isoformat()
    filters=Filters(dataset_id=options.dataset_id,start=begin,end=end,service=incident['service'],release=options.release)
    if not datetime.fromisoformat(filters.start)<=moment<datetime.fromisoformat(filters.end): raise HTTPException(422,'window_excludes_incident')
    payload={'incident_id':str(request.incident_id),'dataset_id':str(options.dataset_id),'corpus_id':str(corpus),
             'question':request.question,'start':filters.start,'end':filters.end,'service':incident['service'],'release':options.release,
             'provider_config':provider,'graph_version':GRAPH_VERSION,'prompt_version':PROMPT_VERSION,'tool_version':TOOL_VERSION,
             'redaction_version':REDACTION_VERSION,'schema_version':1,'input_completeness':completeness,
             'request_correlation_id':correlation_id.get(),'planner_input_version':'planner-input-v2'}
    identity=request.model_dump(mode='json')
    # Existing/default-agent retry identities survive this additive option.
    if options.strategy=='agent': identity['options'].pop('strategy')
    else: payload['strategy']='retrieval_only'
    digest='investigation-v1:'+hashlib.sha256(canonical_json(identity)).hexdigest()
    def create(connection,identity):
        auth.investigation_admission(connection)
        connection.execute(text('INSERT INTO investigations(id,snapshot) VALUES (:id,CAST(:snapshot AS jsonb))'),{'id':identity,'snapshot':canonical_json(payload).decode()})
    try: result=accept(payload,str(idempotency_key),digest,kind='investigation',on_create=create)
    except AdmissionError as error: raise HTTPException(error.status,error.code) from None
    return {'investigation_id':result['job_id'],'replayed':result['replayed'],'status_url':'/api/v1/investigations/'+result['job_id']}


@router.get('/investigations/{identity}')
def status(identity: UUID,user=Depends(auth.authenticate)):
    row=get_run(identity)
    traces=store.traces(identity)
    for trace in traces:
        for item in trace.get('evidence_items',[]):
            check_owner(row['snapshot'],item)
    return safe_output(row|{'traces':traces,'response_redaction_version':REDACTION_VERSION})


@router.get('/investigations/{identity}/evidence/{evidence_id}')
def evidence(identity: UUID,evidence_id: str,user=Depends(auth.authenticate)):
    run=get_run(identity)
    with engine('reader').connect() as connection:
        row=connection.execute(text('SELECT data FROM investigation_evidence WHERE investigation_id=:id AND evidence_id=:evidence'),{'id':identity,'evidence':evidence_id}).scalar()
    if not row: raise HTTPException(404,'evidence_not_in_investigation')
    check_owner(run['snapshot'],row)
    return safe_output(row)


@router.get('/investigations/{identity}/export')
def export_report(identity: UUID,format: str='markdown',user=Depends(auth.investigator)):
    if format not in {'markdown','pdf'}: raise HTTPException(422,'invalid_export_format')
    try:
        with span('report.export',format=format) as measured,exports.admitted():
            exports.authorize(user)
            row,evidence=exports.load(identity)
            document=exports.project(row,evidence)
            content=exports.markdown(document) if format=='markdown' else exports.pdf(document)
            exports.authorize(user)
            measured.set_attribute('output_bytes',len(content))
            measured.set_attribute('status','success')
    except exports.ExportError as error:
        raise HTTPException(error.status,error.code) from None
    extension='md' if format=='markdown' else 'pdf'
    return Response(content,media_type='text/markdown; charset=utf-8' if format=='markdown' else 'application/pdf',
                    headers={'Content-Disposition':f'attachment; filename="traceops-investigation-{identity}.{extension}"',
                             'X-Export-Version':exports.EXPORT_VERSION})


@router.get('/investigations/{identity}/export-authorization',status_code=204)
def export_authorization(identity: UUID,user=Depends(auth.investigator)):
    exports.authorize(user)
    with engine('reader').connect() as connection:
        row=connection.execute(text('SELECT state,report IS NOT NULL AS available FROM investigations WHERE id=:id'),{'id':identity}).mappings().first()
    if not row: raise HTTPException(404,'investigation_not_found')
    if row['state'] not in TERMINAL or not row['available']:
        raise HTTPException(409,'investigation_report_unavailable')


@router.post('/feedback',status_code=201)
def feedback(request: Feedback,user=Depends(auth.investigator)):
    row=get_run(request.investigation_id)
    if row['state'] not in TERMINAL: raise HTTPException(409,'investigation_not_complete')
    identity=uuid4()
    with engine('api').begin() as connection:
        connection.execute(text('INSERT INTO feedback(id,investigation_id,rating,comment) VALUES (:id,:run,:rating,:comment)'),
                           {'id':identity,'run':request.investigation_id,'rating':request.rating,'comment':request.notes})
    return {'feedback_id':str(identity)}


@router.get('/investigations/{identity}/events')
async def events(identity: UUID,request: Request,last_event_id: str | None=Header(default=None),user=Depends(auth.investigator)):
    global streams
    await asyncio.to_thread(get_run,identity)
    if last_event_id is not None and (not last_event_id.isascii() or not last_event_id.isdecimal() or len(last_event_id)>3 or int(last_event_id)>64):
        raise HTTPException(422,'invalid_event_cursor')
    if streams>=2: raise HTTPException(503,'event_stream_capacity')
    streams+=1
    def batch(cursor):
        with engine('api').connect() as connection:
            valid=connection.execute(text("SELECT 1 FROM sessions WHERE digest=:digest AND expires_at>now() AND resource_scope='local-user-v1' AND purpose='investigation'"),{'digest':user}).first()
        with engine('reader').connect() as connection:
            rows=connection.execute(text('SELECT seq,data FROM investigation_events WHERE investigation_id=:id AND seq>:cursor ORDER BY seq LIMIT 64'),{'id':identity,'cursor':cursor}).mappings().all()
            state=connection.execute(text('SELECT state FROM investigations WHERE id=:id'),{'id':identity}).scalar()
        return bool(valid),rows,state
    async def stream():
        global streams
        cursor=int(last_event_id or 0); deadline=time.monotonic()+20
        try:
            while time.monotonic()<deadline and not await request.is_disconnected():
                valid,rows,state=await asyncio.to_thread(batch,cursor)
                if not valid:
                    yield 'event: authentication_expired\ndata: {}\n\n'; return
                for row in rows:
                    cursor=row['seq']
                    yield f"id: {cursor}\nevent: progress\ndata: {json.dumps(safe_output(row['data']))}\n\n"
                if state in TERMINAL:
                    yield 'event: terminal\ndata: '+json.dumps({'state':state})+'\n\n'; return
                yield ': heartbeat\n\n'
                await asyncio.sleep(1)
        finally: streams-=1
    return StreamingResponse(stream(),media_type='text/event-stream',headers={'X-Accel-Buffering':'no'})
