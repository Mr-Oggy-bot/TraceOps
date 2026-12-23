"""Conservative factual quotation checks; valid references never prove causation."""
from __future__ import annotations
import hashlib
from datetime import datetime
from collections import Counter
from app.investigations.selection import attributable, LEVELS
from app.investigations.schemas import Draft,VERIFY_STEPS,GRAPH_VERSION,PROMPT_VERSION,TOOL_VERSION


def exact_quotation(text: object, quote: object, excerpt: str) -> bool:
    """Compare canonical characters before sanitation, without trimming or folding."""
    return isinstance(quote, str) and bool(quote) and text == quote and quote in excerpt


def breakdown(rows):
    services = {}
    for row in rows:
        name = row['service']
        entry = services.setdefault(name, {'service': name, 'total': 0})
        entry[row['severity']] = row['count']
        entry['total'] += row['count']
    return list(services.values())


def report(identity: str,snapshot: dict,draft: dict,evidence: list[dict],traces: list[dict],*,error: str | None=None) -> dict:
    parsed=Draft.model_validate(draft)
    valid={row['evidence_id']:row for row in evidence
           if attributable(row,snapshot) and row['dataset_id']==snapshot['dataset_id'] and row['corpus_id']==snapshot['corpus_id']
           and hashlib.sha256(row['excerpt'].encode()).hexdigest()==row['excerpt_sha256']}
    observations=[]; rejected=0
    for claim in parsed.observations:
        source=valid.get(claim.evidence_id)
        # Deliberately narrow support: an exact quotation, not lexical overlap.
        if not source or not exact_quotation(claim.text, claim.quote, source['excerpt']):
            rejected+=1; continue
        item=claim.model_dump()|{'support':'exact_quotation'}
        if source['source_type']=='log':
            item.update(severity=source['source']['severity'], truncated=claim.quote!=source['excerpt'])
            if 'service' in source['source']:
                item['service']=source['source']['service']
        observations.append(item)
    def hypothesis(value):
        if value is None or any(identity not in valid for identity in value.evidence_ids): return None
        return value.model_dump()|{'causal_support':'unverified_hypothesis'}
    primary=hypothesis(parsed.primary_hypothesis)
    alternatives=[item for value in parsed.alternative_hypotheses if (item:=hypothesis(value)) is not None]
    errors=[code for trace in traces for code in trace['errors']]
    if error: errors.append(error)
    completeness=snapshot.get('input_completeness',{})
    counts=None
    aggregate=next((r for r in valid.values() if r['source_type']=='aggregate'),None)
    population={}
    if aggregate:
        rows=aggregate['source']['counts']
        counts=Counter()
        for row in rows:
            counts[row['severity']]+=row['count']
        if aggregate['source'].get('query_version')=='aggregate-v3':
            population['service_counts']=breakdown(rows)
    sampled=Counter(r['source']['severity'] for r in valid.values() if r['source_type']=='log')
    if 'incident_id' in snapshot and snapshot.get('strategy','agent')=='agent':
        if counts is None or any(sampled[k]!=min(2,counts.get(k,0)) for k in LEVELS):
            errors.append('Incomplete log coverage. Counts or representative records unavailable.')
    if len(valid)!=len(evidence):
        errors.append('Unverified evidence excluded. Coverage is incomplete.')
    status='PARTIAL' if errors or rejected or completeness.get('rejected',0)>0 else 'DONE' if observations else 'INCONCLUSIVE'
    unknowns=['Causation has not been verified.','Synthetic offline verification does not establish diagnostic accuracy.']
    if not observations: unknowns.append('No sufficiently supported observations were produced.')
    if rejected: unknowns.append(f'{rejected} unsupported or foreign observations were excluded.')
    if completeness.get('rejected',0)>0: unknowns.append(f"The selected ingestion batch rejected {completeness['rejected']} rows; conclusions may be incomplete.")
    if not completeness: unknowns.append('Ingestion completeness counts are not recorded for this snapshot.')
    summary=f'{len(observations)} quotations. No verified diagnosis.'
    if counts is not None:
        totals=', '.join(f'{k} {counts[k]}' for k in LEVELS if counts.get(k))
        summary=f"{sum(counts.values())} incident logs ({totals or 'none'}). {len(observations)} quotations."
        details=', '.join(f'{k} {sampled[k]}/{counts[k]}' for k in LEVELS if counts.get(k))
        unknowns.append(f"Incident log sample / eligible by severity — {details or 'no matching records'}. Severity alone cannot establish request outcomes.")
    else:
        unknowns.append('Incident log totals unavailable. Do not infer absence of failures.')
    if counts and sum(counts.values()) > len(observations):
        unknowns.append('Quotations are selective. Some records or services may have no quotation.')
    if 'start' in snapshot:
        unknowns.append(f"Window [{snapshot['start']}, {snapshot['end']}) UTC across services. "
                        f"Release filter {snapshot['release'] or 'any'}. Other incidents and out-of-window logs excluded. "
                        f"Deployments (first four in window) and retrieved documents are shared context for {snapshot['service']}.")
    if 'duplicates' in completeness:
        unknowns.append(f"Ingestion batch duplicates excluded — {completeness['duplicates']}.")
    if any(r.get('truncated') for r in observations):
        unknowns.append('Truncated quotations can omit decisive context. Read the complete linked messages.')
    unknowns.append('DONE means the workflow completed with quotations. A fault or cause may be absent.')
    unknowns.extend(errors)
    severities=sorted({item['source'].get('severity') for item in valid.values() if item['source'].get('severity')})
    contradictions=[]
    if len(counts if counts is not None else severities)>1:
        contradictions.append({'note':'Multiple severity levels are present; a claim that all requests failed is not established.',
                               'evidence_ids':[key for key,row in valid.items() if row['source_type'] in {'log','aggregate'}]})
    timeline=[{'timestamp':row['source'].get('ts',row['source'].get('deployed_at')),'evidence_id':key}
              for key,row in valid.items() if row['source'].get('ts',row['source'].get('deployed_at'))]
    timeline.sort(key=lambda row:(datetime.fromisoformat(row['timestamp']),row['evidence_id']))
    return {**population,'investigation_id':identity,'status':status,'summary':summary,
            'primary_hypothesis':primary,'alternative_hypotheses':alternatives,'observations':observations,
            'confidence_level':'low','evidence_ids':sorted(valid),'unknowns':unknowns,'contradictions':contradictions,
            'timeline':timeline,'verification_steps':list(VERIFY_STEPS),'model_version':snapshot['provider_config']['model'],
            'prompt_version':PROMPT_VERSION,'tool_version':TOOL_VERSION,'graph_version':GRAPH_VERSION,
            'dataset_version':snapshot['dataset_id'],'corpus_version':snapshot['corpus_id'],
            'input_completeness':completeness,
            'mode':'offline_test_adapter' if snapshot['provider_config']['provider']=='offline' else 'hosted',
            'quality_flags':{'unsupported_observations_removed':rejected,'causal_support_verified':False}}
