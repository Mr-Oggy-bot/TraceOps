"""Complete source-unit reconciliation; metadata exclusions are explicit."""
import hashlib,json,re
from app.ingestion.jsonl import canonical_json
from app.investigations.schemas import VERIFY_STEPS

VERSION='m5-claims-v2'
METADATA={'investigation_id','status','confidence_level','model_version','prompt_version','tool_version','graph_version',
 'dataset_version','corpus_version','input_completeness','mode','quality_flags','usage','cache','peak_rss_mib','attempt_timing_ms','timing_ms','error'}

def reconcile(case_id,strategy,repetition,run):
    report=run['report']
    if not isinstance(report,dict):raise ValueError('invalid_canonical_report')
    units=[]
    def leaf(value,path,top,evidence=()):
        text=value if isinstance(value,str) else canonical_json(value).decode()
        excluded=None
        if top in METADATA or top=='evidence_ids':excluded='measurements' if top in {'status','confidence_level','input_completeness','mode','quality_flags','usage','cache','peak_rss_mib','attempt_timing_ms','timing_ms','error'} else 'provenance'
        elif top=='observations' and path.endswith('.quote'):excluded='quotation_backing'
        elif top=='timeline' and (path.endswith('.timestamp') or path.endswith('.evidence_id')):excluded='event_projection'
        elif path.endswith(('.evidence_id','.evidence_ids','.support','.causal_support')) or '.evidence_ids[' in path:excluded='provenance'
        elif top=='verification_steps' and value in VERIFY_STEPS:excluded='verification_action'
        elif value is None or text=='':excluded='empty_value'
        identity=hashlib.sha256(canonical_json([VERSION,run['id'],path,value,list(evidence)])).hexdigest()
        units.append({'claim_id':identity,'case_id':case_id,'strategy':strategy,'repetition':repetition,'investigation_id':run['id'],
            'kind':top,'field_path':path,'text':text,'raw_value':value,'evidence_ids':list(evidence),
            'included':excluded is None,'exclusion_reason':excluded})
    def walk(value,path,top,evidence=()):
        if isinstance(value,dict):
            refs=value.get('evidence_ids',[]) or ([value['evidence_id']] if value.get('evidence_id') else [])
            for key,item in value.items():walk(item,path+'.'+key,top,refs)
        elif isinstance(value,list):
            for index,item in enumerate(value):walk(item,f'{path}[{index}]',top,evidence)
        else:leaf(value,path,top,evidence)
    for key,value in report.items():walk(value,key,key)
    assert len({row['claim_id'] for row in units})==len(units)
    included=[row for row in units if row['included']]
    duplicates={}
    for row in included:duplicates.setdefault(row['text'],[]).append(row['claim_id'])
    primary=report.get('primary_hypothesis') or {}
    context={'summary':report.get('summary',''),'confidence_level':report.get('confidence_level'),
        'primary_statement':primary.get('statement') if isinstance(primary,dict) else None}
    return {'version':VERSION,'context':context,'source_units':units,'included':included,'excluded':[row for row in units if not row['included']],
        'duplicate_text_groups':[ids for ids in duplicates.values() if len(ids)>1],'missing_claims':[]}

def inventory(case_id,strategy,repetition,run):return reconcile(case_id,strategy,repetition,run)['included']
