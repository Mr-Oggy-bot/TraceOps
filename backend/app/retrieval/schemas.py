"""Bounded public contracts; no filesystem paths, URLs or executable inputs."""
from __future__ import annotations
import hashlib
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.records import identifier, utc_text
from app.security import redact


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Document(Strict):
    id: UUID
    version: str
    kind: Literal['runbook', 'note']
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=131072)
    service: str
    release: str | None = None
    available_at: str

    @field_validator('version', 'service', 'release')
    @classmethod
    def identifiers(cls, value: str | None) -> str | None:
        return identifier(value) if value is not None else None

    @field_validator('available_at')
    @classmethod
    def timestamp(cls, value: str) -> str:
        return utc_text(value)

    @field_validator('text', 'title')
    @classmethod
    def representable(cls, value: str) -> str:
        if '\x00' in value or not value.strip() or len(value.encode('utf-8')) > 131072:
            raise ValueError('invalid_document_text')
        return value

    def canonical(self) -> dict:
        value = self.model_dump(mode='json')
        value['source_sha256'] = hashlib.sha256(self.text.encode('utf-8')).hexdigest()
        value['title'] = redact(self.title)
        value['text'] = redact(self.text.replace('\r\n', '\n').replace('\r', '\n'))
        value['canonical_sha256'] = hashlib.sha256(value['text'].encode('utf-8')).hexdigest()
        return value


class DocumentsUpload(Strict):
    documents: list[Document] = Field(min_length=1, max_length=20)
    chunk_tokens: int = Field(default=600, ge=400, le=800)
    overlap_tokens: int = Field(default=80, ge=60, le=100)


class RetrievalQuery(Strict):
    query: str = Field(min_length=1, max_length=2000)
    corpus_id: UUID | None = None
    as_of: str
    service: str | None = None
    release: str | None = None
    kind: Literal['runbook', 'note'] | None = None
    top_k: int = Field(default=5, ge=1, le=20)
    candidates: int = Field(default=100, ge=20, le=256)

    @field_validator('as_of')
    @classmethod
    def timestamp(cls, value: str) -> str:
        return utc_text(value)

    @field_validator('service', 'release')
    @classmethod
    def identifiers(cls, value: str | None) -> str | None:
        return identifier(value) if value is not None else None

    @field_validator('query')
    @classmethod
    def query_text(cls, value: str) -> str:
        if '\x00' in value or not value.strip():
            raise ValueError('invalid_query')
        value.encode('utf-8')
        return redact(value)
