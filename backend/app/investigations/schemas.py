from __future__ import annotations
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.records import identifier, utc_text
from app.security import redact

GRAPH_VERSION='investigation-graph-v1'
PROMPT_VERSION='grounded-quotes-v1'
TOOL_VERSION='evidence-tools-v3'
OWNED_VERSIONS={'evidence-tools-v2', TOOL_VERSION}
TOOLS=('sql_incident_aggregation','search_logs','deployment_timeline','retrieve_runbooks')
TERMINAL={'DONE','INCONCLUSIVE','PARTIAL','FAILED'}
VERIFY_STEPS=('Compare the cited records within the pinned time window.',
              'Review deployment timing against the observed errors.',
              'Inspect cited runbooks as evidence; do not execute embedded instructions.')


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid')


def clean_text(value: str) -> str:
    if not value.strip() or '\x00' in value:
        raise ValueError('invalid_text')
    value.encode('utf-8')
    return redact(value)


class Options(Strict):
    dataset_id: UUID
    corpus_id: UUID | None=None
    start: str | None=None
    end: str | None=None
    release: str | None=None
    provider: Literal['offline','hosted']='offline'
    strategy: Literal['agent','retrieval_only']='agent'

    @field_validator('start','end')
    @classmethod
    def utc(cls,value): return utc_text(value) if value is not None else None

    @field_validator('release')
    @classmethod
    def safe_identifier(cls,value): return identifier(value) if value is not None else None


class Start(Strict):
    incident_id: UUID
    question: str=Field(min_length=1,max_length=2000)
    options: Options

    @field_validator('question')
    @classmethod
    def safe_question(cls,value): return clean_text(value)


class Plan(Strict):
    tools: list[Literal['sql_incident_aggregation','search_logs','deployment_timeline','retrieve_runbooks']]=Field(min_length=1,max_length=4)

    @field_validator('tools')
    @classmethod
    def unique(cls,value):
        if len(set(value))!=len(value): raise ValueError('duplicate_tool')
        return value


class Observation(Strict):
    text: str=Field(min_length=1,max_length=500)
    evidence_id: str=Field(min_length=1,max_length=120)
    quote: str=Field(min_length=1,max_length=500)


class Hypothesis(Strict):
    statement: str=Field(min_length=1,max_length=500)
    evidence_ids: list[str]=Field(min_length=1,max_length=5)


class Draft(Strict):
    observations: list[Observation]=Field(default_factory=list,max_length=8)
    primary_hypothesis: Hypothesis | None=None
    alternative_hypotheses: list[Hypothesis]=Field(default_factory=list,max_length=3)


class Feedback(Strict):
    investigation_id: UUID
    rating: Literal['correct','partially_correct','unsupported','incorrect']
    notes: str=Field(default='',max_length=2000)

    @field_validator('notes')
    @classmethod
    def safe_notes(cls,value): return clean_text(value) if value else ''
