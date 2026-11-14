"""Audit evidence only. Some tests assert a reproduced DEFECT, not acceptance.

Run against traceops-m1-audit-20261114 with background worker stopped.
No mocks, no production-source edits; all SQL writes target the audit volume.
"""
import concurrent.futures as futures
import copy
import hashlib
import json
import os
import subprocess
import sys
import time
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from app.db import engine
from app.ingestion.service import accept, prepare
from app.worker import claim, publish
from tests.integration.test_runtime import upload


def evidence(name, **values):
    print(json.dumps({"probe": name, **values}), flush=True)


def body(seed=112, count=1):
    value = upload(seed)
    value["incidents"] = value["incidents"][:1]
    value["deployments"] = value["deployments"][:1]
    row = json.loads(value["jsonl"].splitlines()[0])
    value["jsonl"] = "".join(json.dumps(row | {"id": str(uuid4())}) + "\n" for _ in range(count))
    return value


def payload(value):
    return prepare(value["jsonl"].encode(), value["incidents"], value["deployments"])


@pytest.fixture(scope="module")
def client():
    with engine("admin").begin() as c:
        c.execute(text("UPDATE rate_limits SET started_at=now()-interval '2 minutes'"))
    with httpx.Client(base_url=os.environ["API_URL"], timeout=20) as c:
        r = c.post("/api/v1/session", headers={"X-Bootstrap-Secret": os.environ["BOOTSTRAP_SECRET"]})
        assert r.status_code == 200
        c.headers["Authorization"] = "Bearer " + r.json()["access_token"]
        yield c


def submit(client, value, key=None):
    return client.post("/api/v1/ingest/logs", json=value, headers={"Idempotency-Key": key or str(uuid4())})


def drain():
    while (job := claim()) is not None:
        assert publish(job)


def test_concurrent_same_key_is_one_job(client):
    value, key = body(), str(uuid4())
    with futures.ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: submit(client, value, key), range(8)))
    assert [r.status_code for r in responses] == [202]*8
    assert len({r.json()["job_id"] for r in responses}) == 1
    with engine("admin").connect() as c:
        assert c.execute(text("SELECT count(*) FROM jobs WHERE idempotency_key=:k"), {"k": key}).scalar() == 1
    drain()
    evidence("concurrent_same_key", requests=8, jobs=1)


def test_concurrent_admission_capacity(client):
    value = body()
    with futures.ThreadPoolExecutor(max_workers=12) as pool:
        codes = list(pool.map(lambda _: submit(client, value).status_code, range(12)))
    assert codes.count(202) == 10 and codes.count(429) == 2
    drain()
    evidence("concurrent_capacity", accepted=codes.count(202), rejected=codes.count(429))


def test_two_publishers_do_not_double_commit():
    result = accept(payload(body()), str(uuid4()))
    job = claim()
    with futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: publish(job), range(2)))
    assert sorted(results) == [False, True]
    with engine("admin").connect() as c:
        assert c.execute(text("SELECT count(*) FROM log_events WHERE dataset_id=:id"), {"id": job["dataset_id"]}).scalar() == 1
    evidence("concurrent_publication", results=results, committed_logs=1)


def test_job_insert_failure_rolls_back_dataset():
    key = str(uuid4())
    with engine("admin").connect() as c:
        before = c.execute(text("SELECT count(*) FROM datasets")).scalar()
    def fail(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO jobs"):
            raise RuntimeError("audit_injected_failure")
    event.listen(engine("api"), "before_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError):
            accept(payload(body()), key)
    finally:
        event.remove(engine("api"), "before_cursor_execute", fail)
    with engine("admin").connect() as c:
        assert c.execute(text("SELECT count(*) FROM datasets")).scalar() == before
        assert c.execute(text("SELECT count(*) FROM jobs WHERE idempotency_key=:k"), {"k": key}).scalar() == 0
    evidence("admission_rollback", orphan_datasets=0, jobs=0)


def test_database_interruption_mid_admission(client):
    key = str(uuid4())
    with engine("admin").connect() as lock:
        lock.execute(text("SELECT pg_advisory_lock(7002)"))
        with futures.ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(submit, client, body(), key)
            pid = None
            for _ in range(40):
                with engine("admin").connect() as c:
                    pid = c.execute(text("""SELECT pid FROM pg_stat_activity WHERE usename='traceops_api'
                      AND wait_event='advisory' AND query LIKE '%7002%' LIMIT 1""")).scalar()
                    if pid:
                        c.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
                        break
                time.sleep(0.02)
            assert pid, "did not observe actual admission lock wait"
            lock.execute(text("SELECT pg_advisory_unlock(7002)"))
            response = pending.result()
    assert response.status_code == 503
    with engine("admin").connect() as c:
        assert not c.execute(text("SELECT 1 FROM jobs WHERE idempotency_key=:k"), {"k": key}).first()
    evidence("backend_termination", http=response.status_code, persisted_jobs=0)


def test_defect_null_character_is_misclassified_as_database_outage(client):
    value = body()
    row = json.loads(value["jsonl"])
    row["message"] = "valid-prefix\u0000invalid-postgres-character"
    value["jsonl"] = json.dumps(row) + "\n"
    response = submit(client, value)
    assert response.status_code == 503
    assert client.get("/api/v1/ready").status_code == 200
    evidence("DEFECT_nul", http=response.status_code, readiness=200, error=response.json()["error"])


def test_defect_documented_card_pattern_leaks_in_nonmessage_fields(client):
    value = body()
    row = json.loads(value["jsonl"])
    row["trace_id"] = "4111111111111111"  # synthetic card-pattern sentinel
    value["incidents"][0]["impacted_services"].append("4111111111111111")
    value["jsonl"] = json.dumps(row) + "\n"
    response = submit(client, value)
    assert response.status_code == 202
    drain()
    with engine("admin").connect() as c:
        stored = c.execute(text("SELECT payload::text FROM jobs WHERE id=:id"), {"id": response.json()["job_id"]}).scalar()
    result = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    found = client.get(f"/api/v1/evidence/{result['dataset_id']}:{row['id']}")
    assert "4111111111111111" in stored
    assert found.json()["source"]["trace_id"] == "4111111111111111"
    evidence("DEFECT_metadata_redaction", persisted_sentinel=True, evidence_returns_sentinel=True)


def test_defect_worker_can_reopen_ready_and_append():
    result = accept(payload(body()), str(uuid4())); job = claim(); assert publish(job)
    with engine("worker").begin() as c:
        c.execute(text("UPDATE datasets SET status='PENDING' WHERE id=:id"), {"id": job["dataset_id"]})
        c.execute(text("INSERT INTO deployments VALUES (:dataset,:id,'checkout','r999',now(),CAST(:body AS jsonb))"),
                  {"dataset": job["dataset_id"], "id": uuid4(), "body": json.dumps({"id": str(uuid4()), "release": "injected"})})
        c.execute(text("UPDATE datasets SET status='READY' WHERE id=:id"), {"id": job["dataset_id"]})
    with engine("reader").connect() as c:
        assert c.execute(text("SELECT count(*) FROM deployments WHERE dataset_id=:id"), {"id": job["dataset_id"]}).scalar() == 2
    evidence("DEFECT_publication_guard", worker_reopened_ready=True, deployments_before=1, deployments_after=2)


def test_defect_api_can_rewrite_acknowledged_payload():
    result = accept(payload(body()), str(uuid4()))
    with engine("api").begin() as c:
        changed = c.execute(text("UPDATE jobs SET payload='{}',request_hash='rewritten',generation=99 WHERE id=:id"), {"id": result["job_id"]})
        assert changed.rowcount == 1
        # Put the audit job in a terminal state so no real worker consumes it.
        c.execute(text("UPDATE jobs SET state='FAILED',completed_at=now() WHERE id=:id"), {"id": result["job_id"]})
    evidence("DEFECT_job_privileges", api_can_rewrite_payload=True, api_can_rewrite_generation=True)


def test_reader_write_denials_have_permission_sqlstate():
    states = []
    for statement in ("DELETE FROM log_events", "UPDATE log_events SET service='x'", "SELECT * FROM sessions", "CREATE TABLE denied(id int)"):
        with pytest.raises(DBAPIError) as caught, engine("reader").begin() as c:
            c.execute(text(statement))
        states.append(caught.value.orig.sqlstate)
    assert states == ["42501"]*4
    evidence("reader_denials", sqlstates=states)


def test_defect_reader_has_unneeded_temporary_write_privilege():
    with engine("reader").begin() as c:
        c.execute(text("CREATE TEMP TABLE audit_temp_write(value int) ON COMMIT DROP"))
        c.execute(text("INSERT INTO audit_temp_write VALUES (1)"))
        assert c.execute(text("SELECT count(*) FROM audit_temp_write")).scalar() == 1
    evidence("DEFECT_reader_temp", temp_create_and_insert=True)


def test_immediate_process_exit_after_commit_does_not_republish():
    result = accept(payload(body()), str(uuid4()))
    code = "from app.worker import claim,publish; import os; assert publish(claim()); os._exit(9)"
    exited = subprocess.run([sys.executable, "-c", code], capture_output=True)
    assert exited.returncode == 9
    with engine("admin").connect() as c:
        state = c.execute(text("SELECT state FROM jobs WHERE id=:id"), {"id": result["job_id"]}).scalar()
    assert state == "SUCCEEDED" and claim() is None
    evidence("death_after_commit", state=state, reclaimable=False)


def test_defect_storage_cap_counts_compressed_values():
    # 18 * ~4 MiB < 5 MiB per HTTP JSONL limit, but >64 MiB retained canonical text.
    value = body(count=500)
    rows = [json.loads(line) for line in value["jsonl"].splitlines()]
    for row in rows:
        row["message"] = "x"*8000
    value["jsonl"] = "".join(json.dumps(row)+"\n" for row in rows)
    data = payload(value)
    for _ in range(18):
        accept(data, str(uuid4()))
        assert publish(claim())
    with engine("admin").connect() as c:
        row = c.execute(text("SELECT sum(octet_length(payload::text)) AS logical,sum(pg_column_size(payload)) AS charged FROM jobs")).mappings().one()
    assert row["logical"] > 64*1024*1024
    assert row["charged"] < 64*1024*1024
    evidence("DEFECT_storage_cap", logical_bytes=row["logical"], charged_bytes=row["charged"], limit_bytes=64*1024*1024)
