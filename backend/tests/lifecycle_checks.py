"""Container lifecycle assertions orchestrated externally by verify.ps1."""
import os
import time
import httpx
from sqlalchemy import text
from app.db import engine
from tests.integration.test_runtime import client, upload, submit, completed


def identity():
    with engine("admin").connect() as c:
        return c.execute(text("SELECT id,dataset_id,state FROM jobs WHERE idempotency_key=:key"),
                         {"key": os.environ["VERIFY_KEY"]}).mappings().one()


def test_accept_before_api_termination(client):
    response = submit(client, upload(101), os.environ["VERIFY_KEY"])
    assert response.status_code == 202
    assert identity()["state"] == "QUEUED"


def test_database_outage_truthful():
    with httpx.Client(base_url=os.environ["API_URL"], timeout=15) as c:
        assert c.get("/api/v1/health").status_code == 200
        assert c.get("/api/v1/ready").status_code == 503
        response = c.post("/api/v1/ingest/logs", json=upload(101), headers={
            "Authorization": "Bearer unavailable-database-session", "Idempotency-Key": os.environ["VERIFY_KEY"]})
        assert response.status_code == 503
        assert response.json() == {"error": "database_unavailable"}


def test_acknowledged_input_survives_api_and_database_restart(client):
    row = identity()
    assert row["state"] == "QUEUED"
    response = client.get(f"/api/v1/jobs/{row['id']}")
    assert response.status_code == 200 and response.json()["state"] == "QUEUED"
    with engine("admin").connect() as c:
        body = c.execute(text("SELECT payload FROM jobs WHERE id=:id"), {"id": row["id"]}).scalar()
        assert len(body["logs"]) == 60
        assert c.execute(text("SELECT count(*) FROM log_events WHERE dataset_id=:id"), {"id": row["dataset_id"]}).scalar() == 0


def test_restarted_worker_publishes_once(client):
    row = identity()
    result = completed(client, str(row["id"]))
    assert result["state"] == "SUCCEEDED" and result["summary"]["accepted"] == 60
    with engine("admin").connect() as c:
        assert c.execute(text("SELECT count(*) FROM log_events WHERE dataset_id=:id"), {"id": row["dataset_id"]}).scalar() == 60
