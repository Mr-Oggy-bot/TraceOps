"""Additive v2 publication contract. V1 classes and hashes remain unchanged."""
from typing import Literal
from pydantic import Field
from app.evaluations.schemas import Result,Metrics,Manifest,Publication,Measure
from app.evaluations.metrics import aggregate,ratio

Kind=Literal['explicit_abstention','qualified_hypothesis','confident_prediction','mixed','non_causal_text','unresolved','negated_assertion','execution_failure']

class ResultV2(Result):
    substantive_claims: int=Field(ge=0,le=256)
    cited_claims: int=Field(ge=0,le=256)
    diagnosis_kind: Kind
    diagnosis_attempted: bool
    confident_prediction: bool
    uncited_confident_assertion: bool
    qualified_label_match: bool
    classification_flags: list[str]=Field(max_length=8)
    raw_primary_statement: str | None=Field(max_length=500)
    support_status: Literal['PENDING','REVIEWED_HUMAN_ATTESTED']='PENDING'
    error_categories: list[Literal['abstention','retrieval_miss','tool_error','unsupported_claim','citation_error','execution_failure','wrong_cause','qualified_hypothesis','classification_review_required','uncited_confident_assertion']]=Field(max_length=12)

class MetricsV2(Metrics):
    diagnosis_attempts: Measure
    explicit_abstentions: Measure
    qualified_hypotheses: Measure
    confident_predictions: Measure
    confident_correct: Measure
    confident_incorrect: Measure
    classification_unresolved: Measure
    uncited_confident_assertions: Measure
    classification_counts: dict[Kind,int]

class ManifestV2(Manifest):
    metric_version: Literal['m5-metrics-v2']='m5-metrics-v2'
    rubric_version: Literal['m5-claims-v2']='m5-claims-v2'
    protocol_sha256: str=Field(pattern='^[0-9a-f]{64}$')

class PublicationV2(Publication):
    schema_version: Literal[2]=2
    manifest: ManifestV2
    results: list[ResultV2]=Field(min_length=2,max_length=360)
    metrics: dict[Literal['agent','retrieval_only'],MetricsV2]

def parse_publication(value):
    if value.get('schema_version')==3:
        from app.evaluations.v3 import PublicationV3
        return PublicationV3.model_validate(value)
    return (PublicationV2 if value.get('schema_version')==2 else Publication).model_validate(value)

def aggregate_v2(results,*,human=None):
    answer=aggregate(results,human=human)
    for strategy,metrics in answer.items():
        rows=[r for r in results if r['strategy']==strategy and r['repetition']==1 and r['split']=='heldout']
        confident=[r for r in rows if r['confident_prediction']]
        metrics.update({
            'diagnosis_attempts':ratio(sum(r['diagnosis_attempted'] for r in rows),len(rows)),
            'explicit_abstentions':ratio(sum(r['diagnosis_kind']=='explicit_abstention' for r in rows),len(rows)),
            'qualified_hypotheses':ratio(sum(r['diagnosis_kind']=='qualified_hypothesis' for r in rows),len(rows)),
            'confident_predictions':ratio(len(confident),len(rows)),
            'confident_correct':ratio(sum(r['correct'] for r in confident),len(confident)),
            'confident_incorrect':ratio(sum(not r['correct'] for r in confident),len(confident)),
            'classification_unresolved':ratio(sum(r['diagnosis_kind'] in {'mixed','unresolved'} for r in rows),len(rows)),
            'uncited_confident_assertions':ratio(sum(r['uncited_confident_assertion'] for r in rows),len(rows)),
            'classification_counts':{kind:sum(r['diagnosis_kind']==kind for r in rows) for kind in ('explicit_abstention','qualified_hypothesis','confident_prediction','mixed','non_causal_text','unresolved','negated_assertion','execution_failure')}})
        assert sum(metrics['classification_counts'].values())==len(rows)
    return answer
