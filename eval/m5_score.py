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
    from m5_claims_v2 import inventory as complete_inventory
    return complete_inventory(case_id,strategy,repetition,run)


def score(case,label,strategy,repetition,run,evidence,api_ms,*,classifier=None):
    from m5_score_v1 import score as legacy_score
    from m5_classify_v4 import classify
    result,_=legacy_score(case,label,strategy,repetition,run,evidence,api_ms)
    report=run['report']
    classification=(classifier or classify)(report | {'status':run['state']})
    claims=inventory(case['id'],strategy,repetition,run)
    classification['qualified_label_match']=classification['diagnosis_kind']=='qualified_hypothesis' and classification['predicted_cause']==label['family']
    result.update(classification)
    result['raw_primary_statement']=(report.get('primary_hypothesis') or {}).get('statement')
    result['support_status']='PENDING'
    result['abstained']=classification['diagnosis_kind']=='explicit_abstention'
    result['correct']=(classification['confident_prediction'] and classification['predicted_cause']==label['family']) if label['answerable'] else result['abstained']
    result['substantive_claims']=len(claims);result['cited_claims']=sum(bool(row['evidence_ids']) for row in claims)
    errors=[code for code in result['error_categories'] if code not in ('abstention','wrong_cause')]
    if label['answerable'] and result['abstained']:errors.append('abstention')
    if classification['confident_prediction'] and not result['correct']:errors.append('wrong_cause')
    if classification['diagnosis_kind']=='qualified_hypothesis':errors.append('qualified_hypothesis')
    if classification['diagnosis_kind'] in ('mixed','unresolved'):errors.append('classification_review_required')
    if classification['uncited_confident_assertion']:errors.append('uncited_confident_assertion')
    result['error_categories']=list(dict.fromkeys(errors))
    return result,claims


def human_support(claims,review,*,attest=False):
    if any(row.get('included') is not None for row in claims):
        raise ValueError('v2_requires_blinded_packet_review_and_adjudication')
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
