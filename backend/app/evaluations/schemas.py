"""Bounded, versioned evaluator publication contracts. No arbitrary metadata."""
from __future__ import annotations
from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from app.investigations.schemas import clean_text

FAMILIES=('deployment_regression','db_connection_exhaustion','timeout_cascade','malformed_configuration','third_party_api_failure')

class Strict(BaseModel):model_config=ConfigDict(extra='forbid',allow_inf_nan=False)

class Measure(Strict):
    numerator: float=Field(ge=0)
    denominator: int=Field(ge=0,le=10000)
    value: float | None=Field(default=None,ge=0,le=1)
    interval_95: list[float] | None=Field(default=None,min_length=2,max_length=2)

    @model_validator(mode='after')
    def ratio(self):
        if self.numerator>self.denominator:raise ValueError('invalid_denominator')
        if not self.denominator:
            if self.value is not None or self.interval_95 is not None:raise ValueError('undefined_metric')
        elif self.value is None or abs(self.value-self.numerator/self.denominator)>1e-8:raise ValueError('metric_mismatch')
        if self.interval_95 is not None and not 0<=self.interval_95[0]<=self.value<=self.interval_95[1]<=1:raise ValueError('invalid_interval')
        return self

class Metrics(Strict):
    top1_generator_agreement: Measure
    hit_at_5: Measure
    set_recall_at_5: Measure
    mrr: Measure
    citation_coverage: Measure
    human_citation_support: Measure
    abstention: Measure
    controls_abstention: Measure
    repeat_consistency: Measure
    citation_integrity_errors: int=Field(ge=0,le=10000)
    error_count: int=Field(ge=0,le=360)
    p50_ms: float=Field(ge=0)
    p95_ms: float=Field(ge=0)
    api_p50_ms: float=Field(ge=0)
    api_p95_ms: float=Field(ge=0)
    peak_child_rss_mib: float=Field(ge=0)
    input_bytes_upper_bound: int=Field(ge=0)
    output_bytes_upper_bound: int=Field(ge=0)
    external_calls: Literal[0]=0
    reserved_usd: Literal['0']='0'
    retrieval_hits: int=Field(ge=0)
    retrieval_requests: int=Field(ge=0)

class Result(Strict):
    case_id: UUID
    split: Literal['heldout','controls']
    family: Literal['deployment_regression','db_connection_exhaustion','timeout_cascade','malformed_configuration','third_party_api_failure']
    strategy: Literal['agent','retrieval_only']
    repetition: int=Field(ge=1,le=3)
    investigation_id: UUID
    status: Literal['DONE','INCONCLUSIVE','PARTIAL','FAILED']
    question: str=Field(min_length=1,max_length=2000)
    summary: str=Field(max_length=2000)
    predicted_cause: str | None=Field(default=None,max_length=80)
    correct: bool
    abstained: bool
    error_categories: list[Literal['abstention','retrieval_miss','tool_error','unsupported_claim','citation_error','execution_failure','wrong_cause']]=Field(max_length=7)
    elapsed_ms: float=Field(ge=0)
    api_ms: float=Field(ge=0)
    hit_at_5: Literal[0,1]
    set_recall_at_5: float=Field(ge=0,le=1)
    reciprocal_rank: float=Field(ge=0,le=1)
    substantive_claims: int=Field(ge=0,le=32)
    cited_claims: int=Field(ge=0,le=32)
    evidence_ids: list[str]=Field(max_length=30)
    citation_integrity_errors: int=Field(ge=0,le=30)
    peak_child_rss_mib: float=Field(ge=0)
    input_bytes_upper_bound: int=Field(ge=0)
    output_bytes_upper_bound: int=Field(ge=0)
    retrieval_hits: int=Field(ge=0,le=1)

    @field_validator('question','summary','predicted_cause')
    @classmethod
    def safe(cls,value):return clean_text(value) if value else value

class Manifest(Strict):
    benchmark_version: Literal['m5-benchmark-v1']='m5-benchmark-v1'
    metric_version: Literal['m5-metrics-v1']='m5-metrics-v1'
    rubric_version: Literal['m5-claims-v1']='m5-claims-v1'
    manifest_sha256: str=Field(pattern='^[0-9a-f]{64}$')
    labels_sha256: str=Field(pattern='^[0-9a-f]{64}$')
    runtime_sha256: str=Field(pattern='^[0-9a-f]{64}$')
    corpus_id: UUID
    dataset_id: UUID
    label_provenance: Literal['generator_assigned_not_human_adjudicated']='generator_assigned_not_human_adjudicated'
    relevance_provenance: Literal['provisional_engineer_specified_not_human_adjudicated']='provisional_engineer_specified_not_human_adjudicated'
    human_audit: Literal['pending','human_attested_not_independently_verified']='pending'
    mode: Literal['offline_test_adapter']='offline_test_adapter'
    model_version: Literal['deterministic-test-v1']='deterministic-test-v1'
    graph_version: str=Field(max_length=80)
    prompt_version: str=Field(max_length=80)
    tool_version: str=Field(max_length=80)
    code_version: str=Field(max_length=100)
    repetitions: int=Field(ge=1,le=3)
    answerable_cases: int=Field(ge=1,le=100)
    control_cases: int=Field(ge=0,le=20)
    candidate_limit: Literal[256]=256
    top_k: Literal[5]=5
    input_byte_bound: Literal[8000]=8000
    output_token_bound: Literal[1000]=1000
    run_deadline_seconds: Literal[120]=120

class Publication(Strict):
    schema_version: Literal[1]=1
    id: UUID
    publication_key: UUID
    manifest: Manifest
    metrics: dict[Literal['agent','retrieval_only'],Metrics]
    results: list[Result]=Field(min_length=2,max_length=360)
    limitations: list[str]=Field(min_length=1,max_length=20)

    @field_validator('limitations')
    @classmethod
    def safe_limits(cls,values):
        if any(len(value)>1000 for value in values):raise ValueError('limitation_limit')
        return [clean_text(value) for value in values]

    @model_validator(mode='after')
    def complete(self):
        if set(self.metrics)!={'agent','retrieval_only'}:raise ValueError('missing_strategy')
        groups={}
        for row in self.results:
            key=(row.case_id,row.repetition)
            group=groups.setdefault(key,{})
            if row.strategy in group:raise ValueError('duplicate_result')
            group[row.strategy]=row
        if len(groups)!=(self.manifest.answerable_cases+self.manifest.control_cases)*self.manifest.repetitions:raise ValueError('case_count_mismatch')
        for group in groups.values():
            if set(group)!={'agent','retrieval_only'}:raise ValueError('unpaired_result')
            a,b=group.values()
            if (a.question,a.split,a.family)!=(b.question,b.split,b.family):raise ValueError('pair_input_mismatch')
        cases={}
        for row in self.results:
            identity=(row.split,row.family,row.question)
            previous=cases.setdefault(row.case_id,identity)
            if previous!=identity:raise ValueError('case_input_changed')
        if sum(row[0]=='heldout' for row in cases.values())!=self.manifest.answerable_cases or sum(row[0]=='controls' for row in cases.values())!=self.manifest.control_cases:
            raise ValueError('split_count_mismatch')
        for case_id in cases:
            if {repeat for case,repeat in groups if case==case_id}!=set(range(1,self.manifest.repetitions+1)):
                raise ValueError('missing_repetition')
        if len({row.investigation_id for row in self.results})!=len(self.results):raise ValueError('duplicate_run')
        return self
