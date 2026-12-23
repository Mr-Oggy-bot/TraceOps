"""Versioned v4 rescoring. No new investigations; historical aliases untouched."""
import argparse,json,os
from pathlib import Path
from uuid import UUID,uuid5,NAMESPACE_URL
from sqlalchemy import text
from app.db import engine
from app.evaluations.v2 import parse_publication,aggregate_v2
from app.evaluations.v3 import PublicationV3
from app.evaluations.store import publish
from app.investigations.store import evidence
from m5_fixture import build,digest
from m5_score import score,markdown
from m5_claims_v2 import reconcile
from m5_packets_v2 import packets
from m5_protocol_v4 import PROTOCOL
from m5_run import Client
from m5_artifacts import immutable_json,save_reconciliations

def execute(source,output):
    source=str(UUID(source));client=Client(purpose='evaluation')
    try:
        original=parse_publication(client.request('GET','/api/v1/evaluations/'+source)).model_dump(mode='json')
        runtime,labels,frozen=build()
        if any(original['manifest'][key]!=value for key,value in {'manifest_sha256':digest(frozen),'labels_sha256':frozen['labels_sha256'],'runtime_sha256':frozen['runtime_sha256']}.items()):raise ValueError('rescore_frozen_inputs_changed')
        def counts():
            with engine('admin').connect() as connection:
                return dict(connection.execute(text('SELECT (SELECT count(*) FROM investigations) investigations,(SELECT count(*) FROM provider_intents) provider_intents,(SELECT coalesce(sum(http_attempts),0) FROM provider_intents) provider_http_attempts')).mappings().one())
        before=counts();cases={r['id']:r for r in runtime['cases']};lookup={r['case_id']:r for r in labels}
        results=[];reconciliations=[];evidence_by_run={};changes=[]
        for old in original['results']:
            run=client.request('GET','/api/v1/investigations/'+old['investigation_id']);case=cases[old['case_id']]
            if run['snapshot']['incident_id']!=case['incident_id']:raise ValueError('rescore_case_scope_changed')
            items=evidence(run['id']);evidence_by_run[run['id']]=items
            result,_=score(case,lookup[case['id']],old['strategy'],old['repetition'],run,items,old['api_ms'])
            if result['citation_integrity_errors']:raise ValueError('rescore_citation_integrity_failed')
            reconciliations.append(reconcile(case['id'],old['strategy'],old['repetition'],run)|{'repetition':old['repetition']})
            changes.append({'investigation_id':run['id'],'fields':{key:{'before':old.get(key),'after':value} for key,value in result.items() if old.get(key)!=value}})
            results.append(result)
        version=os.environ['TRACEOPS_CODE_VERSION'];protocol_hash=digest(PROTOCOL)
        identity=str(uuid5(NAMESPACE_URL,'traceops/m5-rescore-v4/'+source+'/'+version+'/'+protocol_hash))
        publication=original|{'schema_version':3,'id':identity,'publication_key':identity,'results':results,'metrics':aggregate_v2(results),
            'manifest':original['manifest']|{'metric_version':'m5-metrics-v4','rubric_version':'m5-claims-v2','protocol_sha256':protocol_hash,'code_version':version,'human_audit':'pending'},
            'limitations':original['limitations']+['V4 clause-polarity and cross-field data-context policy over unchanged canonical outputs; no model-performance improvement. Conservative clause grammar can leave interpretation unresolved; human claim and reference review remain pending.']}
        publication=PublicationV3.model_validate(publication).model_dump(mode='json')
        packet,assignments,template=packets(reconciliations,evidence_by_run,protocol_hash)
        archive=Path(output)/identity;archive.mkdir(parents=True,exist_ok=True)
        def save(name,value):
            return immutable_json(archive/name,value)
        save('evaluation.json',publication);save('protocol.json',PROTOCOL)
        index=save_reconciliations(archive/'private'/'source-reconciliation',reconciliations)
        save('reviewer-packet.json',packet);save('private/private-assignments.json',assignments);save('human-response-template.json',template)
        # Prepare every review artifact before committing the publication. The
        # completion marker below is present only after verified publication.
        outcome=publish(publication);after=counts()
        if before!=after:raise ValueError('rescore_unexpected_dispatch')
        save('comparison.json',{'source':source,'publication':identity,'before_counts':before,'after_counts':after,
            'original_metrics':original['metrics'],'corrected_metrics':publication['metrics'],'changed_results':changes,
            'human_audit':'PENDING','new_investigations':0,'new_provider_intents':0,'new_provider_attempts':0})
        (archive/'evaluation.md').write_text(markdown(publication),encoding='utf-8')
        save('complete.json',{'schema_version':3,'publication_id':identity,'publication_sha256':digest(publication),
            'packet_sha256':digest(packet),'reconciliation_index_sha256':digest(index),'run_count':index['run_count'],
            'new_investigations':0,'new_provider_intents':0,'new_provider_attempts':0,'human_audit':'PENDING'})
        print(json.dumps({'event':'v4_rescore_published','id':identity,'replayed':outcome['replayed'],'results':len(results),
            'first_repetition_claims':assignments['included_count'],'source_units':assignments['source_count'],'excluded':assignments['excluded_count'],'new_investigations':0}),flush=True)
    finally:client.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',required=True);parser.add_argument('--output',default='/results/M5_REMEDIATION')
    args=parser.parse_args();execute(args.source,args.output)
