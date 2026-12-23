"""Durable admission and immutable canonical inputs; no external side effects."""
from __future__ import annotations
from dataclasses import asdict
import hashlib
import os
from uuid import uuid4
from sqlalchemy import text
from app.db import engine, query_one
from app.ingestion.jsonl import canonical_json, parse_logs, redact
from app.schemas.records import IncidentRecord, DeploymentRecord, RecordError
from app.security import REDACTION_VERSION


class AdmissionError(Exception):
    def __init__(self, code: str, status: int = 409):
        self.code, self.status = code, status


def accept(payload: dict, key: str, request_hash: str | None = None, legacy_hash: str | None = None, *, kind: str = 'logs', on_create=None) -> dict:
    if kind not in {'logs', 'docs', 'retrieval', 'investigation'}:
        raise ValueError('invalid_job_kind')
    encoded = canonical_json(payload)
    digest = request_hash or "v2:" + hashlib.sha256(encoded).hexdigest()
    with engine("api").begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(7002)"))
        old = query_one(c, "SELECT id,request_hash FROM jobs WHERE idempotency_key=:key", key=key)
        if old:
            if old["request_hash"] != digest and not (legacy_hash and not old["request_hash"].startswith("v2:") and old["request_hash"] == legacy_hash):
                raise AdmissionError("idempotency_conflict")
            return {"job_id": str(old["id"]), "replayed": True}
        if c.execute(text("SELECT count(*) FROM jobs WHERE state IN ('QUEUED','RUNNING')")).scalar() >= 10:
            raise AdmissionError("queue_full", 429)
        # Conservative physical database admission ceiling, separate from exact
        # historical logical-byte accounting. Replays remain available above it.
        disk_budget=int(os.getenv('TRACEOPS_DATABASE_BUDGET_BYTES',str(512*1024*1024)))
        if not 64*1024*1024<=disk_budget<=2*1024*1024*1024:
            raise ValueError('invalid_database_budget')
        if c.execute(text('SELECT pg_database_size(current_database())')).scalar()>=disk_budget:
            raise AdmissionError('database_storage_budget_exhausted',429)
        if c.execute(text("SELECT coalesce(sum(canonical_bytes),0) FROM jobs")).scalar() + len(encoded) > 64 * 1024 * 1024:
            raise AdmissionError("storage_budget_exhausted", 429)
        identity, dataset = str(uuid4()), str(uuid4())
        c.execute(text("INSERT INTO datasets(id,status) VALUES (:id,'PENDING')"), {"id": dataset})
        c.execute(text("INSERT INTO jobs(id,dataset_id,idempotency_key,request_hash,payload,canonical_bytes,kind) VALUES (:id,:dataset,:key,:digest,CAST(:body AS jsonb),:size,:kind)"),
                  {"id": identity, "dataset": dataset, "key": key, "digest": digest, "body": encoded.decode(), "size": len(encoded), 'kind':kind})
        if on_create is not None:
            on_create(c,identity)
    return {"job_id": identity, "replayed": False}


def prepare(logs: bytes, incidents: list[dict], deployments: list[dict]) -> dict:
    parsed = parse_logs(logs)
    clean_incidents = [asdict(IncidentRecord.from_dict(row)) for row in incidents]
    clean_deployments = [asdict(DeploymentRecord.from_dict(row)) for row in deployments]
    # Identity metadata must not become an unredacted alternate channel.
    for rows in (clean_incidents, clean_deployments):
        for row in rows:
            for field in ("service", "release"):
                if field in row and redact(row[field]) != row[field]:
                    raise RecordError("unsafe_metadata")
    if not 1 <= len(clean_incidents) <= 100 or len(clean_deployments) > 100:
        raise RecordError("metadata_limit")
    if len({r["id"] for r in clean_incidents}) != len(clean_incidents) or len({r["id"] for r in clean_deployments}) != len(clean_deployments):
        raise RecordError("duplicate_metadata_id")
    all_ids = ([row["id"] for row in clean_incidents] + [row["id"] for row in clean_deployments]
               + [row.id for row in parsed.records])
    if len(set(all_ids)) != len(all_ids):
        raise RecordError("cross_type_source_id_collision")
    return {"schema_version": 1, "redaction_version": REDACTION_VERSION, "incidents": clean_incidents, "deployments": clean_deployments,
            "logs": [row.to_dict() for row in parsed.records],
            "rejections": [asdict(row) for row in parsed.rejections], "duplicates": list(parsed.duplicate_lines)}
