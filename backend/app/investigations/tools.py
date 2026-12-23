"""Four fixed read-only capabilities. No control/migration handle or URLs."""
from __future__ import annotations
import hashlib
import time
from sqlalchemy import text
from app.db import engine
from app.ingestion.jsonl import canonical_json
from app.search import Filters,run_tool
from app.retrieval.index import hybrid
from app.retrieval.model import Embedder
from app.security import safe_output
from app.investigations.schemas import TOOLS,TOOL_VERSION
from app.telemetry import observed
from app.investigations.selection import chronological


def item(identity: str,source_type: str,excerpt: str,source: dict,scope: dict) -> dict:
    if source_type not in {'log','aggregate'}: excerpt=excerpt[:1000]
    return {'evidence_id':identity,'source_type':source_type,'excerpt':excerpt,
            'excerpt_sha256':hashlib.sha256(excerpt.encode()).hexdigest(),
            'source':source,'dataset_id':scope['dataset_id'],'corpus_id':scope['corpus_id'],
            'tool_version':TOOL_VERSION}


def invocation(name: str, scope: dict, question: str) -> tuple[dict, str]:
    """Record the same requested scope on success, failure and timeout."""
    arguments={key:scope[key] for key in ('dataset_id','corpus_id','start','end','service','release')}
    if name in {'search_logs','sql_incident_aggregation'}:
        if not scope.get('incident_id'):
            raise ValueError('missing_incident')
        arguments['incident_id']=scope['incident_id']
        arguments['service']=None  # Ownership spans services. Context remains primary.
    digest=hashlib.sha256(canonical_json(arguments|{'question':question})).hexdigest()
    return arguments,digest


@observed('tool')
def execute(name: str,scope: dict,question: str) -> dict:
    if name not in TOOLS: raise ValueError('tool_not_allowlisted')
    started=time.monotonic()
    arguments,digest=invocation(name,scope,question)
    filters=Filters(dataset_id=scope['dataset_id'],start=scope['start'],end=scope['end'],
                    service=arguments['service'],release=scope['release'],incident_id=arguments.get('incident_id'))
    evidence=[]
    if name=='sql_incident_aggregation':
        result=run_tool('incident_counts',filters)
        identity='agg:'+scope['investigation_id']+':'+digest[:16]
        evidence=[item(identity,'aggregate',canonical_json(result).decode(),
                       {'counts':result,'filters':filters.model_dump(mode='json'),'query_version':'aggregate-v3'},scope)]
    elif name in {'search_logs','deployment_timeline'}:
        if name=='search_logs':
            rows=sorted(run_tool('representatives',filters),key=lambda r:chronological({'source':r,'evidence_id':r['evidence_id']}))
        else:
            rows=run_tool('deployments',filters)[:4]
        for row in rows:
            excerpt=row['message'] if name=='search_logs' else canonical_json(row).decode()
            evidence.append(item(row['evidence_id'],'log' if name=='search_logs' else 'deployment',excerpt,row,scope))
    else:
        with engine('reader').connect() as connection:
            manifest=connection.execute(text('SELECT manifest FROM corpora WHERE id=:id'),{'id':scope['corpus_id']}).scalar()
        if not manifest: raise RuntimeError('retrieval_index_not_ready')
        found=hybrid(manifest,{'query':question,'dataset_id':scope['dataset_id'],'corpus_id':scope['corpus_id'],
                            'as_of':scope['end'],'service':scope['service'],
                            'release':scope['release'],'kind':None,'top_k':5,'candidates':256},Embedder())
        with engine('reader').connect() as connection:
            for row in found['items']:
                stored=connection.execute(text('''SELECT ch.data FROM document_chunks ch JOIN corpus_chunks cc ON ch.id=cc.chunk_id
                    WHERE cc.corpus_id=:corpus AND ch.id=:id'''),{'corpus':scope['corpus_id'],'id':row['id']}).scalar()
                if not stored or stored['excerpt']!=row['excerpt'] or stored['sha256']!=row['sha256']:
                    raise RuntimeError('document_evidence_mismatch')
                evidence.append(item(row['evidence_id'],'document',row['excerpt'],stored,scope))
    return safe_output({'tool_name':name,'args_digest':digest,'arguments':arguments,'status':'SUCCEEDED',
                        'evidence_items':evidence,'errors':[],'elapsed_ms':round((time.monotonic()-started)*1000,2),
                        'tool_version':TOOL_VERSION})
