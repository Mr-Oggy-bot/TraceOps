"""M1 HTTP boundary. All errors are codes and never echo rejected inputs."""
from __future__ import annotations
import hashlib
import json
import logging
import time
from typing import Annotated
from uuid import UUID, uuid4
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app import auth
from app.db import engine, query_one
from app.ingestion.service import AdmissionError, accept, prepare
from app.schemas.records import RecordError
from app.search import Filters, run_tool
from app.boundary import SecurityBoundary
from app.security import safe_output, REDACTION_VERSION
from app.ingestion.jsonl import canonical_json

app = FastAPI(title="TraceOps M1", docs_url=None, redoc_url=None)
log = logging.getLogger("traceops")
logging.basicConfig(level=logging.INFO, format="%(message)s")
app.add_middleware(SecurityBoundary)
User = Annotated[str, Depends(auth.authenticate)]


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    jsonl: str = Field(max_length=5 * 1024 * 1024)
    incidents: list[dict] = Field(min_length=1, max_length=100)
    deployments: list[dict] = Field(default_factory=list, max_length=100)
    scenario_id: str | None = None


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    return JSONResponse({"error": "invalid_request"}, 422)


@app.exception_handler(ValidationError)
async def invalid_filters(request: Request, exc: ValidationError):
    return JSONResponse({"error": "invalid_filters"}, 422)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, exc.status_code)


@app.exception_handler(RecordError)
async def invalid_record(request: Request, exc: RecordError):
    return JSONResponse({"error": str(exc)}, 422)


@app.get("/api/v1/health")
def health():
    return {"status": "alive", "milestone": "M1"}


@app.get("/api/v1/ready")
def ready():
    with engine("api").connect() as c:
        c.execute(text("SELECT 1 FROM jobs LIMIT 1"))
    with engine("reader").connect() as c:
        c.execute(text("SELECT 1 FROM incidents LIMIT 1"))
    return {"status": "ready", "schema_version": 1}


@app.post("/api/v1/session")
def session(x_bootstrap_secret: Annotated[str, Header(max_length=256)]):
    return {"access_token": auth.bootstrap(x_bootstrap_secret), "token_type": "bearer", "expires_in": 3600}


@app.delete("/api/v1/session", status_code=204)
def logout(user: User):
    with engine("api").begin() as c:
        c.execute(text("DELETE FROM sessions WHERE digest=:digest"), {"digest": user})


@app.post("/api/v1/ingest/logs", status_code=202)
def ingest(upload: Upload, user: User, idempotency_key: Annotated[UUID, Header()]):
    try:
        payload = prepare(upload.jsonl.encode("utf-8"), upload.incidents, upload.deployments)
    except (UnicodeEncodeError, TypeError, AttributeError):
        raise HTTPException(422, "invalid_record") from None
    if upload.scenario_id is not None:
        try:
            scenario = str(UUID(upload.scenario_id))
        except ValueError:
            raise HTTPException(422, "invalid_scenario_id") from None
        if any(row["scenario_id"] != scenario for row in payload["incidents"]):
            raise HTTPException(422, "scenario_mismatch")
    # Hash original validated envelope in memory for exact retry identity; persist only digest.
    legacy = hashlib.sha256(upload.model_dump_json().encode()).hexdigest()
    identity = {"version": "m1-v2", "jsonl": upload.jsonl, "incidents": payload["incidents"],
                "deployments": payload["deployments"], "scenario_id": str(UUID(upload.scenario_id)) if upload.scenario_id else None}
    digest = "v2:" + hashlib.sha256(canonical_json(identity)).hexdigest()
    try:
        result = accept(payload, str(idempotency_key), digest, legacy_hash=legacy)
    except AdmissionError as exc:
        raise HTTPException(exc.status, exc.code) from None
    return result | {"status_url": f"/api/v1/jobs/{result['job_id']}"}


@app.get("/api/v1/jobs/{job_id}")
def job(job_id: UUID, user: User):
    with engine("api").connect() as c:
        row = query_one(c, "SELECT id,dataset_id,state,generation,summary,created_at,completed_at FROM jobs WHERE id=:id", id=job_id)
    if row is None:
        raise HTTPException(404, "job_not_found")
    return safe_output(dict(row)) | {"response_redaction_version": REDACTION_VERSION}


@app.get("/api/v1/incidents")
def incidents(user: User, dataset_id: UUID, service: str | None = None, status: str | None = None,
              limit: int = 100, offset: int = 0, start: str | None = None, end: str | None = None,
              release: str | None = None, severity: str | None = None):
    if not 1 <= limit <= 500 or not 0 <= offset <= 10000 or status not in {None, "open", "resolved"}:
        raise HTTPException(422, "invalid_filters")
    from app.schemas.records import identifier, SEVERITIES
    if service is not None:
        identifier(service)
    if release is not None:
        identifier(release)
    if severity is not None and severity not in SEVERITIES:
        raise HTTPException(422, "invalid_severity")
    if (start is None) != (end is None):
        raise HTTPException(422, "window_requires_start_and_end")
    if start is not None:
        checked = Filters(dataset_id=dataset_id, start=start, end=end)
        start, end = checked.start, checked.end
    with engine("reader").connect() as c:
        rows = c.execute(text("""SELECT i.data FROM incidents i JOIN datasets d ON d.id=i.dataset_id
            WHERE d.status='READY' AND i.dataset_id=:dataset
            AND (CAST(:service AS text) IS NULL OR i.service=:service)
            AND (CAST(:status AS text) IS NULL OR i.status=:status)
            AND (CAST(:start AS timestamptz) IS NULL OR i.started_at>=CAST(:start AS timestamptz))
            AND (CAST(:end AS timestamptz) IS NULL OR i.started_at<CAST(:end AS timestamptz))
            AND ((CAST(:release AS text) IS NULL AND CAST(:severity AS text) IS NULL) OR EXISTS
                (SELECT 1 FROM log_events l WHERE l.dataset_id=i.dataset_id AND l.incident_id=i.id
                AND (CAST(:release AS text) IS NULL OR l.release=:release)
                AND (CAST(:severity AS text) IS NULL OR l.severity=:severity)))
            ORDER BY i.started_at,i.id LIMIT :limit OFFSET :offset"""),
            {"dataset": dataset_id, "service": service, "status": status, "start": start, "end": end,
             "release": release, "severity": severity, "limit": limit, "offset": offset}).mappings().all()
    return {"items": [safe_output({"evidence_id": f"{dataset_id}:{row['data']['id']}", **row["data"]}) for row in rows],
            "next_offset": offset+limit if len(rows)==limit else None, "response_redaction_version": REDACTION_VERSION}


@app.post("/api/v1/search/{tool}")
def search(tool: str, filters: Filters, user: User):
    try:
        return {"items": run_tool(tool, filters), "dataset_id": str(filters.dataset_id),
                "query_version": f"{tool}-v1", "filters": filters.model_dump(mode="json"),
                "response_redaction_version": REDACTION_VERSION}
    except ValueError:
        raise HTTPException(403, "tool_not_allowlisted") from None


@app.get("/api/v1/evidence/{evidence_id}")
def evidence(evidence_id: str, user: User):
    try:
        dataset, identity = (UUID(part) for part in evidence_id.split(":"))
    except ValueError:
        raise HTTPException(422, "invalid_evidence_id") from None
    with engine("reader").connect() as c:
        row = query_one(c, """SELECT l.data FROM log_events l JOIN datasets d ON l.dataset_id=d.id
            WHERE l.dataset_id=:dataset AND l.id=:id AND d.status='READY'
            UNION ALL SELECT l.data FROM deployments l JOIN datasets d ON l.dataset_id=d.id
            WHERE l.dataset_id=:dataset AND l.id=:id AND d.status='READY'
            UNION ALL SELECT l.data FROM incidents l JOIN datasets d ON l.dataset_id=d.id
            WHERE l.dataset_id=:dataset AND l.id=:id AND d.status='READY'""", dataset=dataset, id=identity)
    if not row:
        raise HTTPException(404, "evidence_not_found")
    return safe_output({"evidence_id": evidence_id, "dataset_id": str(dataset), "schema_version": 1, "source": row["data"]}) | {"response_redaction_version": REDACTION_VERSION}
