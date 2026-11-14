"""Run with the background worker STOPPED, against a dedicated test project."""
import json
import os
import subprocess
import sys
import time
from uuid import uuid4
import pytest
from sqlalchemy import text
from app.db import engine
from app.ingestion.service import accept, prepare, AdmissionError
from app.worker import claim, publish
from tests.integration.test_runtime import client, upload, submit


def payload(seed=91):
    body = upload(seed)
    return prepare(body["jsonl"].encode(), body["incidents"], body["deployments"])


def test_process_death_after_claim_and_stale_generation():
    result = accept(payload(), str(uuid4()))
    code = "from app.worker import claim; import json,os; print(json.dumps(claim(),default=str),flush=True); os._exit(9)"
    crashed = subprocess.run([sys.executable, "-c", code], env=os.environ | {"LEASE_SECONDS": "2"}, capture_output=True, text=True)
    assert crashed.returncode == 9
    old = json.loads(crashed.stdout)
    assert str(old["id"]) == result["job_id"]
    assert claim() is None  # no simultaneous active attempt
    time.sleep(2.2)
    replacement = claim()
    assert replacement["generation"] == old["generation"] + 1
    assert publish(old) is False
    assert publish(replacement) is True
    assert publish(replacement) is False  # terminal finalization is not repeated
    with engine("admin").connect() as c:
        assert c.execute(text("SELECT count(*) FROM log_events WHERE dataset_id=:id"), {"id": replacement["dataset_id"]}).scalar() == 60


def test_process_death_during_source_transaction_rolls_back():
    result = accept(payload(92), str(uuid4()))
    code = '''
from sqlalchemy import event
from app.db import engine
from app.worker import claim,publish
import os
job=claim()
@event.listens_for(engine("worker"), "before_cursor_execute")
def die(conn,cursor,statement,parameters,context,executemany):
    if "UPDATE jobs SET state=" in statement and "summary=" in statement:
        os._exit(9)
publish(job)
'''
    crashed = subprocess.run([sys.executable, "-c", code], env=os.environ | {"LEASE_SECONDS": "2"}, capture_output=True)
    assert crashed.returncode == 9
    with engine("admin").connect() as c:
        dataset = c.execute(text("SELECT dataset_id FROM jobs WHERE id=:id"), {"id": result["job_id"]}).scalar()
        assert c.execute(text("SELECT count(*) FROM log_events WHERE dataset_id=:id"), {"id": dataset}).scalar() == 0
    time.sleep(2.2)
    assert publish(claim()) is True


def test_ten_job_admission_cap(client):
    ids = []
    for _ in range(10):
        response = submit(client, upload(93))
        assert response.status_code == 202
        ids.append(response.json()["job_id"])
    assert submit(client, upload(93)).status_code == 429
    for _ in ids:
        assert publish(claim()) is True


def test_expired_queued_job_visible():
    result = accept(payload(94), str(uuid4()))
    with engine("admin").begin() as c:
        c.execute(text("UPDATE jobs SET created_at=now()-interval '31 minutes' WHERE id=:id"), {"id": result["job_id"]})
    assert claim() is None
    with engine("admin").connect() as c:
        assert c.execute(text("SELECT state FROM jobs WHERE id=:id"), {"id": result["job_id"]}).scalar() == "EXPIRED"


def test_unknown_incident_is_reported_not_inserted():
    data = payload(95)
    data["logs"][0]["incident_id"] = str(uuid4())
    result = accept(data, str(uuid4()))
    assert publish(claim()) is True
    with engine("admin").connect() as c:
        row = c.execute(text("SELECT state,summary FROM jobs WHERE id=:id"), {"id": result["job_id"]}).mappings().one()
        assert row["state"] == "PARTIAL"
        assert row["summary"]["accepted"] == 59
        assert row["summary"]["rejections"][0]["code"] == "unknown_incident"


def test_cannot_insert_after_dataset_publication():
    result = accept(payload(96), str(uuid4()))
    assert publish(claim()) is True
    with engine("admin").connect() as c:
        dataset = c.execute(text("SELECT dataset_id FROM jobs WHERE id=:id"), {"id": result["job_id"]}).scalar()
    from sqlalchemy.exc import DBAPIError
    with pytest.raises(DBAPIError), engine("worker").begin() as c:
        c.execute(text("""INSERT INTO deployments(dataset_id,id,service,release,deployed_at,data)
            VALUES (:dataset,:id,'checkout','r1',now(),'{}')"""), {"dataset": dataset, "id": uuid4()})
