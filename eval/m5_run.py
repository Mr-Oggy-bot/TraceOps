"""Bounded paired offline benchmark. Labels mount only in this evaluator.

Run journal and frozen inputs live in the evaluator's private named volume.
Only validated completed publication/claims/manifest copies go to results.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import time
from uuid import UUID,uuid5,NAMESPACE_URL
import httpx
from app.ingestion.jsonl import canonical_json
from app.investigations.store import evidence as canonical_evidence
from app.evaluations.v2 import aggregate_v2 as aggregate
from app.evaluations.v3 import PublicationV3 as Publication
from app.evaluations.store import publish
from m5_fixture import freeze,digest
from m5_score import score,human_support,markdown
from m5_protocol_v5 import PROTOCOL
from m5_classify_v5 import classify

def durable(path,value):
    encoded=canonical_json(value)
    if len(encoded)>8*1024*1024:raise ValueError('evaluation_journal_limit')
    temporary=path.with_suffix('.next')
    with temporary.open('wb') as stream:
        stream.write(encoded);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)
    descriptor=os.open(path.parent,os.O_RDONLY)
    try:os.fsync(descriptor)
    finally:os.close(descriptor)

class Client:
    def __init__(self,purpose='investigation'):
        self.client=httpx.Client(base_url=os.getenv('API_URL','http://api:8000'),timeout=15,trust_env=False)
        self.purpose=purpose;self.last=0;self.login()
    def request(self,method,path,**kwargs):
        # Stay below existing 120 authenticated requests/minute without resetting
        # server counters. Measurement excludes this caller pacing from API time.
        time.sleep(max(0,.6-(time.monotonic()-self.last)))
        self.last=time.monotonic();begun=time.monotonic()
        response=self.client.request(method,path,**kwargs)
        self.elapsed_ms=(time.monotonic()-begun)*1000
        if response.status_code not in (200,201,202,204):raise RuntimeError('evaluation_http_'+str(response.status_code))
        return response.json() if response.status_code!=204 else None
    def login(self):
        result=self.request('POST','/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET'],'X-Session-Purpose':self.purpose})
        self.client.headers['Authorization']='Bearer '+result['access_token']
    def close(self):
        try:self.request('DELETE','/api/v1/session')
        finally:self.client.close()

def execute(campaign: str,repetitions=2,smoke=False,human_file=None,attest=False,stop_after=None):
    if human_file or attest:raise ValueError('use_m5_review_v2_after_publication')
    campaign=str(UUID(campaign))
    if not 1<=repetitions<=3:raise ValueError('invalid_repetitions')
    root=Path(os.getenv('EVAL_ROOT','/var/lib/traceops/evaluation'))
    root.mkdir(parents=True,exist_ok=True)
    runtime,labels,frozen=freeze(root/'frozen-v1')
    directory=root/campaign;directory.mkdir(exist_ok=True)
    progress=directory/'progress.json'
    mode={'campaign':campaign,'manifest_hash':digest(frozen),'metric_version':'m5-metrics-v5','repetitions':repetitions,'smoke':smoke,
          'code_version':os.getenv('TRACEOPS_CODE_VERSION','unrecorded')}
    journal=json.loads(progress.read_bytes()) if progress.exists() else mode|{'runs':{},'resolved_sources':[]}
    if any(journal[key]!=value for key,value in mode.items()):raise ValueError('incompatible_evaluation_resume')
    durable(progress,journal)
    client=Client()
    def key(name):return str(uuid5(NAMESPACE_URL,campaign+'/'+name))
    def wait(path):
        deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            value=client.request('GET',path)
            if value['state'] in {'SUCCEEDED','DONE','INCONCLUSIVE','PARTIAL','FAILED','EXPIRED'}:return value
        raise RuntimeError('evaluation_operation_deadline')
    def job(name,path,body):
        # Key is stable even if the response was lost; accepted work is replayed.
        accepted=client.request('POST',path,json=body,headers={'Idempotency-Key':key(name)})
        result=wait(accepted['status_url'])
        if result['state']!='SUCCEEDED':raise RuntimeError('evaluation_setup_failed')
        return result
    try:
        if 'dataset_id' not in journal:
            value=job('dataset','/api/v1/ingest/logs',runtime['upload'])
            journal['dataset_id']=value['dataset_id'];durable(progress,journal)
        if 'corpus_id' not in journal:
            documents=runtime['documents']['documents']
            for offset in range(0,len(documents),20):
                value=job('corpus/'+str(offset),'/api/v1/ingest/docs',{'documents':documents[offset:offset+20]})
            journal['corpus_id']=value['summary']['corpus_id'];durable(progress,journal)
        cases=runtime['cases']
        if smoke:cases=[row for row in cases if row['split']=='heldout'][:5]+[row for row in cases if row['split']=='controls'][:1]
        lookup={row['case_id']:row for row in labels};resolved=set(journal['resolved_sources'])
        for repetition in range(1,repetitions+1):
            for case in cases:
                order=('retrieval_only','agent') if repetition%2 else ('agent','retrieval_only')
                for strategy in order:
                    name=f"{case['id']}/{strategy}/{repetition}"
                    if name in journal['runs']:continue
                    body={'incident_id':case['incident_id'],'question':case['question'],
                        'options':{'dataset_id':journal['dataset_id'],'corpus_id':journal['corpus_id'],'provider':'offline','strategy':strategy}}
                    accepted=client.request('POST','/api/v1/investigations',json=body,headers={'Idempotency-Key':key(name)})
                    api_ms=client.elapsed_ms
                    run=wait(accepted['status_url'])
                    if run['state']=='EXPIRED':raise RuntimeError('evaluation_run_expired')
                    # Independent canonical-store membership read for every run.
                    # Each unique source is also resolved through authenticated
                    # HTTP; aggregate IDs are run-specific and always resolved.
                    evidence=canonical_evidence(run['id'])
                    for item in evidence:
                        identity=item['evidence_id']
                        if identity not in resolved:
                            opened=client.request('GET',f"/api/v1/investigations/{run['id']}/evidence/{identity}")
                            if opened['excerpt_sha256']!=item['excerpt_sha256'] or opened['excerpt']!=item['excerpt']:raise ValueError('citation_resolution_changed')
                            resolved.add(identity)
                    result,claims=score(case,lookup[case['id']],strategy,repetition,run,evidence,api_ms,classifier=classify)
                    if result['citation_integrity_errors']:raise ValueError('citation_integrity_blocks_publication')
                    journal['runs'][name]={'result':result,'claims':claims,'snapshot':run['snapshot']}
                    journal['resolved_sources']=sorted(resolved);durable(progress,journal)
                    print(json.dumps({'event':'evaluation_progress','completed':len(journal['runs']),'total':len(cases)*repetitions*2}),flush=True)
                    if stop_after and len(journal['runs'])>=stop_after:raise RuntimeError('controlled_evaluator_interruption')
        ordered=[journal['runs'][name] for name in sorted(journal['runs'])]
        results=[value['result'] for value in ordered]
        claims=[row for value in ordered for row in value['claims']]
        human=None;human_state='pending'
        if human_file:
            path=Path(human_file)
            if path.stat().st_size>2*1024*1024:raise ValueError('human_review_limit')
            review=json.loads(path.read_bytes())
            if review['labels_sha256']!=frozen['labels_sha256']:raise ValueError('human_review_label_version_mismatch')
            human=human_support(claims,review,attest=attest);human_state='human_attested_not_independently_verified'
        snapshot=next(iter(journal['runs'].values()))['snapshot']
        identity=key('publication/'+(hashlib.sha256(Path(human_file).read_bytes()).hexdigest() if human_file else 'pending'))
        publication={'schema_version':3,'id':identity,'publication_key':identity,
          'manifest':{'manifest_sha256':digest(frozen),'runtime_sha256':frozen['runtime_sha256'],'labels_sha256':frozen['labels_sha256'],
             'metric_version':'m5-metrics-v5','rubric_version':'m5-claims-v2','protocol_sha256':digest(PROTOCOL),
             'corpus_id':journal['corpus_id'],'dataset_id':journal['dataset_id'],'human_audit':human_state,
             'graph_version':snapshot['graph_version'],'prompt_version':snapshot['prompt_version'],'tool_version':snapshot['tool_version'],
             'code_version':os.getenv('TRACEOPS_CODE_VERSION','unrecorded'),'repetitions':repetitions,
             'answerable_cases':sum(row['split']=='heldout' for row in cases),'control_cases':sum(row['split']=='controls' for row in cases)},
          'metrics':aggregate(results,human=human),'results':results,
          'limitations':['Offline deterministic test adapter; not hosted AI diagnosis quality.',
             'Generator-assigned causes and provisional engineer relevance; not human adjudicated.',
             'Five simple heldout templates repeated across ten cases per family; no real-world generalization.',
             'First repetition quality denominators; repeats measure consistency and timing only.',
             'Wilson intervals assume iid cases, which is not established for this synthetic generator.',
             'All substantive claims, including uncited summary text, are inventoried; human support remains null until human review.',
             'API client pacing respects 120 requests/min; server report timing excludes later evidence resolution.',
             'Cold/warm mixed real Redis retrieval; no answer replay; alternating strategy order by repeat.',
             'Smoke run only, not fifty-case acceptance.' if smoke else '50 heldout answerable cases plus five separately scored abstention controls.']}
        publication=Publication.model_validate(publication).model_dump(mode='json')
        outcome=publish(publication)
        outputs=Path(os.getenv('EVAL_RESULTS','/results'))/'M5_V3';outputs.mkdir(parents=True,exist_ok=True)
        archive=outputs/identity;archive.mkdir(exist_ok=True)
        if (archive/'evaluation.json').exists() and json.loads((archive/'evaluation.json').read_bytes())!=publication:
            raise ValueError('immutable_evaluation_archive_conflict')
        durable(archive/'evaluation.json',publication)
        durable(archive/'claims.json',{'rubric_version':'m5-claims-v2','labels_sha256':frozen['labels_sha256'],'human_audit':human_state,'claims':claims})
        (archive/'evaluation.md').write_text(markdown(publication))
        # Evaluator-only claim inventory is copied for explicit human review;
        # it is never mounted into API/worker or sent to the provider.
        durable(outputs/'M5_EVALUATION.json',publication)
        durable(outputs/'M5_CLAIM_INVENTORY.json',{'rubric_version':'m5-claims-v2','labels_sha256':frozen['labels_sha256'],
            'human_audit':human_state,'claims':claims})
        durable(outputs/'M5_MANIFEST.json',frozen)
        (outputs/'M5_EVALUATION.md').write_text(markdown(publication))
        journal['publication']=outcome;durable(progress,journal)
        print(json.dumps({'event':'evaluation_published','id':identity,'cases':len(cases),'runs':len(results),'human_audit':human_state,'replayed':outcome['replayed']}),flush=True)
        return publication
    finally:client.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--campaign',required=True);parser.add_argument('--repetitions',type=int,default=2)
    parser.add_argument('--smoke',action='store_true');parser.add_argument('--human-review');parser.add_argument('--attest-human-review',action='store_true')
    parser.add_argument('--stop-after',type=int)
    args=parser.parse_args()
    try:execute(args.campaign,args.repetitions,args.smoke,args.human_review,args.attest_human_review,args.stop_after)
    except Exception as error:
        code=str(error)
        safe=code if code in {'evaluation_setup_failed','evaluation_operation_deadline','evaluation_run_expired','controlled_evaluator_interruption'} or re.fullmatch(r'evaluation_http_[1-5][0-9]{2}',code) else 'evaluation_validation_or_storage_failed'
        print(json.dumps({'event':'evaluation_failed','exception':type(error).__name__,'code':safe}),flush=True)
        raise SystemExit(1) from None
