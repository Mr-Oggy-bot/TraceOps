"""Explicit, fail-closed human review import. Never generate reviewer judgments.

Only trusted evaluator context may publish; all canonical sources are rechecked.
"""
import argparse,json
from pathlib import Path
from uuid import UUID,uuid5,NAMESPACE_URL
from sqlalchemy import text
from app.db import engine
from app.evaluations.v2 import parse_publication,aggregate_v2
from app.evaluations.store import publish
from app.investigations.store import evidence
from m5_claims_v2 import reconcile
from m5_packets_v2 import packets,adjudicate,digest,canonical_identity,reference_independent
from m5_protocol_v2 import PROTOCOL as PROTOCOL_V2
from m5_protocol_v3 import PROTOCOL as PROTOCOL_V3
from m5_protocol_v4 import PROTOCOL as PROTOCOL_V4
from m5_archive import ArchiveReader,validate_complete_archive
from m5_run import durable

def read(path):
    path=Path(path)
    if path.stat().st_size>8*1024*1024:raise ValueError('review_input_limit')
    return json.loads(path.read_bytes())

def validate_reference_audit(value,manifest,attest):
    if not attest:raise ValueError('explicit_human_attestation_required')
    if set(value)!={'schema_version','source','reviewer_id','independent_of_implementation','labels_sha256','manifest_sha256','labels_accepted','relevance_accepted','rationale'}:raise ValueError('invalid_reference_audit')
    canonical_identity(value['reviewer_id'])
    if value['schema_version']!=2 or value['source']!='human_attested' or value['independent_of_implementation'] is not True:raise ValueError('invalid_reference_provenance')
    if value['labels_sha256']!=manifest['labels_sha256'] or value['manifest_sha256']!=manifest['manifest_sha256']:raise ValueError('reference_binding_mismatch')
    if value['labels_accepted'] is not True or value['relevance_accepted'] is not True:raise ValueError('reference_review_requires_new_benchmark')
    if not isinstance(value['rationale'],str) or not 1<=len(value['rationale'])<=2000:raise ValueError('reference_rationale_required')

def execute(directory,response_paths,decision_path,reference_path,attest):
    directory=Path(directory);reader=ArchiveReader(directory)
    raw=reader.json('evaluation.json');source=parse_publication(raw).model_dump(mode='json')
    if raw!=source or source['schema_version'] not in (2,3):raise ValueError('review_publication_schema')
    if source['manifest']['human_audit']!='pending':raise ValueError('source_already_reviewed')
    supported=(PROTOCOL_V3,PROTOCOL_V4) if source['schema_version']==3 else (PROTOCOL_V2,)
    protocol=next((p for p in supported if digest(p)==source['manifest']['protocol_sha256']
                   and p['metric_version']==source['manifest']['metric_version']),None)
    if protocol is None:raise ValueError('review_protocol_changed')
    protocol_hash=digest(protocol)
    if source['manifest']['protocol_sha256']!=protocol_hash:raise ValueError('review_protocol_changed')
    reconciliations=[];by_run={}
    with engine('admin').connect() as connection:
        canonical=connection.execute(text('SELECT payload FROM evaluation_runs WHERE id=:id'),{'id':source['id']}).scalar()
        if canonical!=source:raise ValueError('review_publication_changed')
        for row in source['results']:
            run=dict(connection.execute(text('SELECT id,report FROM investigations WHERE id=:id'),{'id':row['investigation_id']}).mappings().one());run['id']=str(run['id'])
            reconciliations.append(reconcile(row['case_id'],row['strategy'],row['repetition'],run)|{'repetition':row['repetition']})
            if row['repetition']==1:by_run[run['id']]=evidence(run['id'])
    packet,mapping,_=packets(reconciliations,by_run,protocol_hash)
    validate_complete_archive(reader,source,reconciliations,packet,mapping)
    responses=[read(path) for path in response_paths];decisions=read(decision_path);reference=read(reference_path)
    validate_reference_audit(reference,source['manifest'],attest)
    reference_independent(reference,responses)
    human=adjudicate(packet,mapping,responses,decisions,attest=attest)
    identity=str(uuid5(NAMESPACE_URL,'traceops/m5-human-v2/'+source['id']+'/'+digest([responses,decisions,reference])))
    value=source|{'id':identity,'publication_key':identity,'manifest':source['manifest']|{'human_audit':'human_attested_not_independently_verified'},
        'results':[r|{'support_status':'REVIEWED_HUMAN_ATTESTED' if r['repetition']==1 else 'PENDING'} for r in source['results']]}
    value['metrics']=aggregate_v2(value['results'],human=human)
    value=parse_publication(value).model_dump(mode='json');publish(value)
    archive=directory.parent/identity;archive.mkdir(exist_ok=True)
    (archive/'private').mkdir(exist_ok=True)
    for name,body in [('evaluation.json',value),('private/responses.json',responses),('private/adjudications.json',decisions),('private/reference-audit.json',reference)]:
        path=archive/name
        if path.exists() and read(path)!=body:raise ValueError('immutable_human_archive_conflict')
        durable(path,body)
    print(json.dumps({'id':identity,'human_audit':'human_attested_not_independently_verified'}))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--directory',required=True);parser.add_argument('--responses',nargs=2,required=True)
    parser.add_argument('--adjudications',required=True);parser.add_argument('--reference-audit',required=True);parser.add_argument('--attest-human-review',action='store_true')
    args=parser.parse_args();execute(args.directory,args.responses,args.adjudications,args.reference_audit,args.attest_human_review)
