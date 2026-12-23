"""Real HTTP + PostgreSQL tests. Run only in the dedicated verification project."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import time
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.db import engine
from app.fixtures import generate
from app.ingestion.service import accept, prepare, AdmissionError
from app.worker import claim, publish


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=os.getenv("API_URL", "http://api:8000"), timeout=15) as c:
        for _ in range(40):
            try:
                if c.get("/api/v1/ready").status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        response = c.post("/api/v1/session", headers={"X-Bootstrap-Secret": os.environ["BOOTSTRAP_SECRET"]})
        assert response.status_code == 200, response.status_code
        c.headers["Authorization"] = "Bearer " + response.json()["access_token"]
        yield c


def upload(seed=77):
    bundle = generate(seed=seed).runtime
    rows = lambda name: [json.loads(line) for line in bundle[name].splitlines()]
    return {"jsonl": bundle["logs.jsonl"].decode(), "incidents": rows("incidents.jsonl"),
            "deployments": rows("deployments.jsonl")}


def submit(client, body=None, key=None):
    return client.post("/api/v1/ingest/logs", json=body or upload(), headers={"Idempotency-Key": key or str(uuid4())})


def completed(client, identity):
    for _ in range(100):
        response = client.get(f"/api/v1/jobs/{identity}")
        assert response.status_code == 200
        result = response.json()
        if result["state"] in {"SUCCEEDED", "PARTIAL", "FAILED"}:
            return result
        time.sleep(0.1)
    pytest.fail("worker did not finish within ten seconds")


def test_health_and_readiness(client):
    assert client.get("/api/v1/health").json()["milestone"] == "M1"
    assert client.get("/api/v1/ready").status_code == 200


def test_authentication_and_origin(client):
    with httpx.Client(base_url=client.base_url) as anonymous:
        assert anonymous.get(f"/api/v1/jobs/{uuid4()}").status_code == 401
        assert anonymous.post("/api/v1/session", headers={"X-Bootstrap-Secret": "incorrect"}).status_code == 401
    assert client.get("/api/v1/health", headers={"Origin": "https://evil.example"}).status_code == 403


def test_session_expiry_and_logout(client):
    response = client.post("/api/v1/session", headers={"X-Bootstrap-Secret": os.environ["BOOTSTRAP_SECRET"]})
    token = response.json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    with engine("admin").begin() as c:
        c.execute(text("UPDATE sessions SET expires_at=now()-interval '1 second' WHERE digest=:digest"),
                  {"digest": hashlib.sha256(token.encode()).hexdigest()})
    assert client.get(f"/api/v1/jobs/{uuid4()}", headers=headers).status_code == 401
    token = client.post("/api/v1/session", headers={"X-Bootstrap-Secret": os.environ["BOOTSTRAP_SECRET"]}).json()["access_token"]
    assert client.delete("/api/v1/session", headers={"Authorization": "Bearer " + token}).status_code == 204
    assert client.get(f"/api/v1/jobs/{uuid4()}", headers={"Authorization": "Bearer " + token}).status_code == 401


def test_ingestion_idempotency_and_partial_rows(client):
    body, key = upload(), str(uuid4())
    body["jsonl"] += '{invalid\n'
    first = submit(client, body, key)
    assert first.status_code == 202
    replay = submit(client, body, key)
    assert replay.status_code == 202 and replay.json()["job_id"] == first.json()["job_id"]
    changed = submit(client, body | {"jsonl": body["jsonl"] + "\n"}, key)
    assert changed.status_code == 409
    result = completed(client, first.json()["job_id"])
    assert result["state"] == "PARTIAL"
    assert result["summary"]["accepted"] == 60
    assert result["summary"]["rejected"] == 1
    assert result["summary"]["rejections"][0] == {"line": 61, "code": "invalid_json"}


@pytest.fixture(scope="module")
def dataset(client):
    response = submit(client, upload(78))
    assert response.status_code == 202
    result = completed(client, response.json()["job_id"])
    assert result["state"] == "SUCCEEDED"
    return result["dataset_id"]


def filters(dataset):
    return {"dataset_id": dataset, "start": "2026-01-01T00:00:00Z", "end": "2026-01-08T00:00:00Z"}


def test_search_filters_aggregate_and_citations(client, dataset):
    # Seed 78 is March 20; restrict the declared seven-day query to that period.
    f = filters(dataset) | {"start": "2026-03-19T00:00:00Z", "end": "2026-03-21T00:00:00Z"}
    result = client.post("/api/v1/search/logs", json=f | {"service": "checkout", "severity": "ERROR"})
    assert result.status_code == 200
    items = result.json()["items"]
    assert len(items) == 15
    for row in items:
        source = client.get("/api/v1/evidence/" + row["evidence_id"])
        assert source.status_code == 200 and source.json()["source"]["id"] == row["id"]
    aggregate = client.post("/api/v1/search/aggregate", json=f).json()["items"]
    assert sum(row["count"] for row in aggregate) == 60
    deployments = client.post("/api/v1/search/deployments", json=f).json()["items"]
    assert len(deployments) == 5
    assert len(client.get("/api/v1/incidents", params={"dataset_id": dataset}).json()["items"]) == 5


def test_query_bounds_and_allowlist(client, dataset):
    assert client.post("/api/v1/search/shell", json=filters(dataset)).status_code == 403
    assert client.post("/api/v1/search/logs", json=filters(dataset) | {"limit": 501}).status_code == 422
    assert client.post("/api/v1/search/logs", json=filters(dataset) | {"service": "x'; DROP TABLE jobs;--"}).status_code == 422
    assert client.post("/api/v1/search/logs", json=filters(dataset) | {"sql": "SELECT 1"}).status_code == 422


@pytest.mark.parametrize("sql", ["DELETE FROM log_events", "UPDATE log_events SET service='evil'", "INSERT INTO datasets(id,status) VALUES (gen_random_uuid(),'PENDING')", "SELECT * FROM sessions", "CREATE TABLE evil(id int)"])
def test_reader_database_privileges(sql):
    with pytest.raises(DBAPIError), engine("reader").begin() as c:
        c.execute(text(sql))


def test_api_cannot_write_source_and_worker_cannot_read_sessions():
    with pytest.raises(DBAPIError), engine("api").begin() as c:
        c.execute(text("DELETE FROM incidents"))
    with pytest.raises(DBAPIError), engine("worker").connect() as c:
        c.execute(text("SELECT * FROM sessions"))


def test_published_source_immutable(dataset):
    with pytest.raises(DBAPIError), engine("admin").begin() as c:
        c.execute(text("UPDATE log_events SET service='evil' WHERE dataset_id=:id"), {"id": dataset})


def test_raw_sensitive_text_never_persists(client):
    body = upload(79)
    lines = body["jsonl"].splitlines()
    first = json.loads(lines[0]); first["message"] = "token=SentinelSecret77 a@example.com"
    lines[0] = json.dumps(first)
    body["jsonl"] = "\n".join(lines) + "\n"
    result = submit(client, body)
    assert result.status_code == 202
    done = completed(client, result.json()["job_id"])
    with engine("admin").connect() as c:
        stored = c.execute(text("SELECT payload::text FROM jobs WHERE id=:id"), {"id": done["id"]}).scalar()
        logs = c.execute(text("SELECT data::text FROM log_events WHERE dataset_id=:id"), {"id": done["dataset_id"]}).scalars().all()
    assert "SentinelSecret77" not in stored + str(logs)
    assert "a@example.com" not in stored + str(logs)


def test_payload_limit_and_missing_idempotency(client):
    assert client.post("/api/v1/ingest/logs", json=upload()).status_code == 422
    assert client.post("/api/v1/ingest/logs", content=b"x"*(6*1024*1024+1)).status_code == 413


def test_runtime_image_has_no_label_files():
    assert not Path("data/labels").exists()
    assert not list(Path("/srv").rglob("ground_truth.json"))


def test_pagination_release_and_exact_time_boundary(client, dataset):
    f = filters(dataset) | {"start": "2026-03-20T00:00:00Z", "end": "2026-03-20T00:00:30Z"}
    rows = client.post("/api/v1/search/logs", json=f).json()["items"]
    assert len(rows) == 1 and rows[0]["ts"] == f["start"]
    assert client.post("/api/v1/search/logs", json=f | {"release": "absent"}).json()["items"] == []
    first = client.get("/api/v1/incidents", params={"dataset_id": dataset, "limit": 2}).json()
    second = client.get("/api/v1/incidents", params={"dataset_id": dataset, "limit": 2, "offset": first["next_offset"]}).json()
    assert not {r["id"] for r in first["items"]} & {r["id"] for r in second["items"]}
    assert client.get("/api/v1/evidence/" + first["items"][0]["evidence_id"]).status_code == 200
    assert client.get("/api/v1/incidents", params={"dataset_id": dataset, "release": "absent"}).json()["items"] == []


def test_rate_limiter_is_persistent():
    from app.auth import limited
    from fastapi import HTTPException
    bucket = str(uuid4())
    limited(bucket, 2)
    limited(bucket, 2)
    with pytest.raises(HTTPException) as caught:
        limited(bucket, 2)
    assert caught.value.status_code == 429


def test_migrations_have_checksums_and_are_applied():
    with engine("admin").connect() as c:
        rows = c.execute(text("SELECT version,checksum FROM schema_migrations ORDER BY version")).all()
    assert [version for version,_ in rows] == ['001_foundation.sql','002_publication_guard.sql','003_m1_security.sql','004_retrieval.sql','005_investigations.sql','006_m4_deadlines.sql','007_evaluations.sql','008_evaluation_capabilities.sql']
    for version, checksum in rows:
        assert hashlib.sha256(Path("migrations", version).read_text().encode()).hexdigest() == checksum


def test_cross_type_source_ids_cannot_make_ambiguous_citations(client):
    body = upload(80)
    first_log = json.loads(body["jsonl"].splitlines()[0])
    body["deployments"][0]["id"] = first_log["id"]
    response = submit(client, body)
    assert response.status_code == 422
    assert response.json() == {"error": "cross_type_source_id_collision"}
