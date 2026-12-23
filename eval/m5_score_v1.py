"""Offline scoring and human audit workflow; not copied into runtime images."""
import hashlib
import json
from datetime import datetime
from uuid import UUID
from app.ingestion.jsonl import canonical_json
from app.evaluations.metrics import ratio
from app.evaluations.schemas import FAMILIES

def elapsed(run):
    if 'timing_ms' in run['report']:return run['report']['timing_ms']
    # Deadline reconciliation has a minimal FAILED report. Missing duration is
    # not a zero-ms measurement: retain actual canonical wall-clock lifetime.
    if run['state']!='FAILED':raise ValueError('terminal_timing_missing')
    value=(datetime.fromisoformat(run['completed_at'])-datetime.fromisoformat(run['created_at'])).total_seconds()*1000
    if value<0:raise ValueError('terminal_timing_invalid')
    return value

def inventory(case_id,strategy,repetition,run):
    report=run['report'];claims=[]
    def add(kind,text,evidence):
        if not text:return
        identifier=hashlib.sha256(canonical_json([run['id'],kind,len(claims),text])).hexdigest()
        claims.append({'claim_id':identifier,'case_id':case_id,'strategy':strategy,'repetition':repetition,
                       'investigation_id':run['id'],'kind':kind,'text':text,'evidence_ids':evidence})
    add('summary',report.get('summary'),[])
    for row in report.get('observations',[]):add('observation',row['text'],[row['evidence_id']])
    primary=report.get('primary_hypothesis')
    if primary:add('primary_hypothesis',primary['statement'],primary['evidence_ids'])
    for row in report.get('alternative_hypotheses',[]):add('alternative_hypothesis',row['statement'],row['evidence_ids'])
    return claims

def score(case,label,strategy,repetition,run,evidence,api_ms):
    report=run['report'];claims=inventory(case['id'],strategy,repetition,run)
    primary=report.get('primary_hypothesis') or {}
    statement=primary.get('statement','')
    predicted=statement if statement in FAMILIES else None
    errors=[];integrity=0
    members={row['evidence_id']:row for row in evidence}
    for identity in report.get('evidence_ids',[]):
        row=members.get(identity)
        if (not row or hashlib.sha256(row['excerpt'].encode()).hexdigest()!=row['excerpt_sha256']
            or row['dataset_id']!=run['snapshot']['dataset_id'] or row['corpus_id']!=run['snapshot']['corpus_id']):integrity+=1
    for observation in report.get('observations',[]):
        row=members.get(observation['evidence_id'])
        if not row or observation['text']!=observation['quote'] or observation['quote'] not in row['excerpt']:integrity+=1
    document_trace=next((row for row in run['traces'] if row['tool_name']=='retrieve_runbooks'),None)
    documents=list(dict.fromkeys(row['source']['document_id'] for row in (document_trace or {}).get('evidence_items',[])))[:5]
    relevant=set(label['relevant_documents']);hits=relevant.intersection(documents)
    rank=next((1/number for number,identity in enumerate(documents,1) if identity in relevant),0)
    correct=predicted==label['family'] if label['answerable'] else predicted is None
    if label['answerable'] and predicted is None:errors.append('abstention')
    elif not correct:errors.append('wrong_cause')
    if not hits:errors.append('retrieval_miss')
    if any(row['status']!='SUCCEEDED' for row in run['traces']):errors.append('tool_error')
    if report.get('quality_flags',{}).get('unsupported_observations_removed'):errors.append('unsupported_claim')
    if integrity:errors.append('citation_error')
    if run['state']=='FAILED':errors.append('execution_failure')
    usage=report.get('usage',[])
    if any((row.get('usage') or {}).get('external_calls',0) or float(row['reserved_usd']) for row in usage):raise ValueError('non_offline_usage')
    result={'case_id':case['id'],'split':case['split'],'family':label['family'],'strategy':strategy,'repetition':repetition,
      'investigation_id':run['id'],'status':run['state'],'question':case['question'],'summary':report.get('summary',''),
      'predicted_cause':predicted,'correct':correct,'abstained':predicted is None,'error_categories':errors,
      'elapsed_ms':elapsed(run),'api_ms':api_ms,'hit_at_5':int(bool(hits)),
      'set_recall_at_5':len(hits)/len(relevant),'reciprocal_rank':rank,'substantive_claims':len(claims),
      'cited_claims':sum(bool(row['evidence_ids']) for row in claims),'evidence_ids':report.get('evidence_ids',[]),
      'citation_integrity_errors':integrity,'peak_child_rss_mib':report.get('peak_rss_mib',0),
      'input_bytes_upper_bound':sum((row.get('usage') or {}).get('input_tokens_upper_bound',0) for row in usage),
      'output_bytes_upper_bound':sum((row.get('usage') or {}).get('output_tokens_upper_bound',0) for row in usage),
      'retrieval_hits':report.get('cache',{}).get('retrieval_hit',0)}
    return result,claims

def human_support(claims,review,*,attest=False):
    if not attest:raise ValueError('explicit_human_attestation_required')
    if set(review)!={'schema_version','source','reviewer_id','rubric_version','labels_sha256','labels_accepted','relevance_accepted','reviews'}:
        raise ValueError('invalid_human_review_schema')
    if review['schema_version']!=1 or review['source']!='human_attested' or review['rubric_version']!='m5-claims-v1':raise ValueError('invalid_human_provenance')
    UUID(review['reviewer_id'])
    if review['labels_accepted'] is not True or review['relevance_accepted'] is not True:raise ValueError('label_review_requires_new_benchmark_or_acceptance')
    expected={row['claim_id']:row for row in claims if row['repetition']==1}
    found={}
    for row in review['reviews']:
        if set(row)!={'claim_id','rating'} or row['claim_id'] in found or row['claim_id'] not in expected or row['rating'] not in {'supported','unsupported','uncertain'}:
            raise ValueError('invalid_or_duplicate_claim_review')
        found[row['claim_id']]=row['rating']
    if set(found)!=set(expected):raise ValueError('human_review_incomplete_including_uncited_claims')
    return {strategy:ratio(sum(found[key]=='supported' and bool(row['evidence_ids']) for key,row in expected.items() if row['strategy']==strategy),
        sum(row['strategy']==strategy for row in expected.values())) for strategy in ('agent','retrieval_only')}

def markdown(publication):
    manifest=publication['manifest']
    lines=['# TraceOps offline evaluation',f"Evaluation: {publication['id']}",f"Metric version: {manifest['metric_version']}",
      f"Human audit: {manifest['human_audit']}",'Generator agreement is provisional; offline outputs do not measure hosted model diagnosis quality.',
      '', '| Strategy | Generator top-1 | Hit@5 | Set Recall@5 | MRR | Human support | Full run p95 ms |',
      '|---|---:|---:|---:|---:|---:|---:|']
    for name,metrics in publication['metrics'].items():
        def value(key):
            item=metrics[key];return 'NOT AUDITED' if item['value'] is None else f"{item['numerator']}/{item['denominator']} ({item['value']:.4f})"
        lines.append(f"| {name} | {value('top1_generator_agreement')} | {value('hit_at_5')} | {value('set_recall_at_5')} | {value('mrr')} | {value('human_citation_support')} | {metrics['p95_ms']:.2f} |")
    lines+=['','## Per-case outcomes','| Case | Strategy | Repeat | Correct vs generator | Errors |','|---|---|---:|---|---|']
    for row in publication['results']:lines.append(f"| {row['case_id']} | {row['strategy']} | {row['repetition']} | {row['correct']} | {', '.join(row['error_categories']) or 'none'} |")
    lines+=['','## Limitations',*['- '+value for value in publication['limitations']]]
    return '\n'.join(lines)+'\n'
