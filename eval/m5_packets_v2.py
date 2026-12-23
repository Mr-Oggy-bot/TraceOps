"""Blinded claim review packets and private, exact source assignments.

No ratings are inferred. A template cannot become human evidence accidentally.
"""
import hashlib,re
from uuid import UUID
from app.ingestion.jsonl import canonical_json
from app.evaluations.metrics import ratio

VERSION='m5-claims-v2'
def digest(value):return hashlib.sha256(canonical_json(value)).hexdigest()

def canonical_identity(value):
    if not isinstance(value,str):raise ValueError('invalid_reviewer_identity')
    return str(UUID(value))

def reference_independent(reference,responses):
    if canonical_identity(reference['reviewer_id']) in {canonical_identity(r.get('reviewer_id')) for r in responses}:
        raise ValueError('reference_reviewer_must_not_unblind_claim_reviewers')

def packets(reconciliations,evidence_by_run,protocol_hash):
    selected=[r for r in reconciliations if r['repetition']==1]
    source=[unit for r in selected for unit in r['source_units']]
    claims=[unit for unit in source if unit['included']]
    excluded=[unit for unit in source if not unit['included']]
    if len({r['claim_id'] for r in source})!=len(source):raise ValueError('duplicate_source_identity')
    public=[];assignments=[]
    contexts={r['source_units'][0]['investigation_id']:r.get('context',{}) for r in selected if r['source_units']}
    def blind(value):
        # Reversible identifier redaction only; semantic wording is retained.
        return re.sub(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b','[opaque identifier]',value,flags=re.I)
    # Opaque stable ordering does not expose benchmark order, arm or run IDs.
    for claim in sorted(claims,key=lambda r:digest(['review-order-v2',r['claim_id']])):
        identity=digest(['blinded-claim-v2',claim['claim_id']])
        lookup={row['evidence_id']:row for row in evidence_by_run[claim['investigation_id']]}
        refs=[];mapping=[]
        for number,reference in enumerate(claim['evidence_ids']):
            if reference not in lookup:raise ValueError('review_evidence_missing')
            item=lookup[reference];opaque='E'+str(number+1)
            excerpt=blind(item['excerpt'])
            refs.append({'reference':opaque,'excerpt':excerpt,'display_sha256':hashlib.sha256(excerpt.encode()).hexdigest()})
            mapping.append({'reference':opaque,'evidence_id':reference,'excerpt_sha256':item['excerpt_sha256']})
        public.append({'packet_id':identity,'claim_text':blind(claim['text']),'claim_kind':claim['kind'],
            'report_context':{key:blind(value) if isinstance(value,str) else value for key,value in contexts[claim['investigation_id']].items()},
            'evidence':refs,'citation_status':'cited' if refs else 'uncited'})
        assignments.append({'packet_id':identity,'claim_id':claim['claim_id'],'investigation_id':claim['investigation_id'],
            'field_path':claim['field_path'],'raw_text':claim['text'],'strategy':claim['strategy'],'case_id':claim['case_id'],
            'evidence':mapping,'reviewer_ids':[],'status':'UNASSIGNED'})
    packet={'schema_version':2,'rubric_version':VERSION,'protocol_sha256':protocol_hash,'claims':public}
    duplicates={}
    for row in claims:duplicates.setdefault(row['text'],[]).append(row['claim_id'])
    reconciliation={'rubric_version':VERSION,'source_count':len(source),'included_count':len(claims),
        'excluded_count':len(excluded),'assigned_count':len(assignments),'missing_claims':[],
        'duplicate_text_groups':[ids for ids in duplicates.values() if len(ids)>1],
        'excluded':excluded,'packet_sha256':digest(packet),'assignments':assignments}
    assert len(source)==len(claims)+len(excluded) and len(assignments)==len(claims)
    template={'schema_version':2,'packet_sha256':digest(packet),'protocol_sha256':protocol_hash,
        'source':'human_attested','reviewer_id':None,'independent_of_implementation':None,
        'conflicts':None,'reviews':[{'packet_id':r['packet_id'],'rating':None,'rationale':None} for r in public]}
    return packet,reconciliation,template

def validate_response(packet,response,*,attest=False):
    if not attest:raise ValueError('explicit_human_attestation_required')
    expected={'schema_version','packet_sha256','protocol_sha256','source','reviewer_id','independent_of_implementation','conflicts','reviews'}
    if set(response)!=expected or response['schema_version']!=2 or response['source']!='human_attested':raise ValueError('invalid_human_provenance')
    canonical_identity(response['reviewer_id'])
    if response['independent_of_implementation'] is not True or not isinstance(response['conflicts'],str):raise ValueError('human_independence_required')
    if response['packet_sha256']!=digest(packet) or response['protocol_sha256']!=packet['protocol_sha256']:raise ValueError('review_binding_mismatch')
    ids={r['packet_id'] for r in packet['claims']};found={}
    for row in response['reviews']:
        if set(row)!={'packet_id','rating','rationale'} or row['packet_id'] not in ids or row['packet_id'] in found or row['rating'] not in {'supported','unsupported','uncertain'} or not isinstance(row['rationale'],str) or not 1<=len(row['rationale'])<=2000:raise ValueError('invalid_claim_review')
        found[row['packet_id']]=row['rating']
    if set(found)!=ids:raise ValueError('human_review_incomplete')
    return found

def adjudicate(packet,reconciliation,responses,decisions,*,attest=False):
    """Retain raw responses externally; require independent second review.

    Decisions bind disagreements to a third human, never silently majority-vote.
    Reference-label/relevance adjudication is a separate mandatory gate.
    """
    if len(responses)!=2:raise ValueError('two_human_reviewers_required')
    reviewed=[validate_response(packet,r,attest=attest) for r in responses]
    reviewers={canonical_identity(r['reviewer_id']) for r in responses}
    if len(reviewers)!=2:raise ValueError('distinct_reviewers_required')
    final={};needed={key for key in reviewed[0] if reviewed[0][key]!=reviewed[1][key]}
    if {r['packet_id'] for r in decisions}!=needed or len(decisions)!=len(needed):raise ValueError('unresolved_disagreement')
    for row in decisions:
        if set(row)!={'packet_id','rating','rationale','adjudicator_id'} or row['rating'] not in {'supported','unsupported','uncertain'} or not isinstance(row['rationale'],str) or not row['rationale'].strip():raise ValueError('invalid_adjudication')
        if canonical_identity(row['adjudicator_id']) in reviewers:raise ValueError('independent_adjudicator_required')
        final[row['packet_id']]=row['rating']
    for key in reviewed[0]:final.setdefault(key,reviewed[0][key])
    return {strategy:ratio(sum(final[a['packet_id']]=='supported' and bool(a['evidence']) for a in reconciliation['assignments'] if a['strategy']==strategy),
        sum(a['strategy']==strategy for a in reconciliation['assignments'])) for strategy in ('agent','retrieval_only')}
