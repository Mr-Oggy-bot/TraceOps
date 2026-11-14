"""Additional real-DB boundary, upgrade, session and lease evidence."""
import concurrent.futures as futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import event, text
from app.db import engine
from app.ingestion.jsonl import canonical_json
from app.ingestion.service import accept, prepare
from app.worker import claim, publish
from tests.integration.test_runtime import upload


def output(name, **values):
    print(json.dumps({"probe": name, **values}), flush=True)


def data():
    value = upload(120)
    return prepare(value["jsonl"].encode(), value["incidents"], value["deployments"])


def test_worker_death_between_terminal_update_and_dataset_publication():
    result = accept(data(), str(uuid4()))
    program = '''
from app.worker import claim,publish
from app.db import engine
from sqlalchemy import event
import os
@event.listens_for(engine("worker"),"before_cursor_execute")
def die(conn,cursor,statement,parameters,context,executemany):
    if statement.startswith("UPDATE datasets SET status='READY'"):
        os._exit(23)
publish(claim())
'''
    child = subprocess.run([sys.executable, "-c", program], capture_output=True, env=os.environ | {"LEASE_SECONDS": "2"})
    assert child.returncode == 23
    with engine("admin").connect() as c:
        row = c.execute(text("SELECT j.state,d.status,j.dataset_id FROM jobs j JOIN datasets d ON d.id=j.dataset_id WHERE j.id=:id"), {"id": result["job_id"]}).one()
        assert row[0:2] == ("RUNNING", "PENDING")
        assert c.execute(text("SELECT count(*) FROM log_events WHERE dataset_id=:id"), {"id": row[2]}).scalar() == 0
    time.sleep(2.2)
    assert publish(claim())
    output("death_during_terminal_publication", visible_job="RUNNING", visible_dataset="PENDING", partial_facts=0, recovered=True)


def test_expiry_during_processing_rolls_back_then_two_claimers_are_serialized():
    result = accept(data(), str(uuid4()))
    previous = os.environ.get("LEASE_SECONDS")
    os.environ["LEASE_SECONDS"] = "2"
    try:
        job = claim()
    finally:
        if previous is None:
            del os.environ["LEASE_SECONDS"]
        else:
            os.environ["LEASE_SECONDS"] = previous
    delayed = False
    def delay(conn, cursor, statement, parameters, context, executemany):
        nonlocal delayed
        if statement.startswith("INSERT INTO log_events") and not delayed:
            delayed = True
            time.sleep(2.3)
    event.listen(engine("worker"), "before_cursor_execute", delay)
    try:
        with pytest.raises(RuntimeError, match="lease_expired_during_publication"):
            publish(job)
    finally:
        event.remove(engine("worker"), "before_cursor_execute", delay)
    with engine("admin").connect() as c:
        assert c.execute(text("SELECT count(*) FROM log_events WHERE dataset_id=:id"), {"id": job["dataset_id"]}).scalar() == 0
    with futures.ThreadPoolExecutor(max_workers=2) as pool:
        claimed = list(pool.map(lambda _: claim(), range(2)))
    live = [item for item in claimed if item]
    assert len(live) == 1 and live[0]["generation"] == 2
    assert not publish(job) and publish(live[0])
    output("expiry_mid_transaction", rolled_back=True, concurrent_claimers=2, owners=1, old_publisher_rejected=True)


def test_upgrade_from_001_preserves_data_and_rejects_modified_history():
    # CREATE a new database inside the audit-only cluster; never drop any DB.
    name = "audit_upgrade_" + uuid4().hex
    with engine("admin").connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.exec_driver_sql(f'CREATE DATABASE "{name}"')
    env = os.environ | {"DB_NAME": name, "PYTHONPATH": "/srv"}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory); (root / "migrations").mkdir()
        shutil.copy("/srv/migrations/001_foundation.sql", root / "migrations")
        def run(module):
            return subprocess.run([sys.executable, "-m", module], cwd=root, env=env, capture_output=True)
        assert run("app.migrate").returncode == 0
        assert run("app.seed").returncode == 0
        child = subprocess.run([sys.executable, "-m", "app.worker", "--once"], cwd=root, env=env, capture_output=True)
        assert child.returncode == 0
        shutil.copy("/srv/migrations/002_publication_guard.sql", root / "migrations")
        assert run("app.migrate").returncode == 0
        check = subprocess.run([sys.executable, "-c", "from app.db import engine; from sqlalchemy import text; c=engine('admin').connect(); print(c.execute(text('SELECT count(*) FROM log_events')).scalar()); print(c.execute(text('SELECT count(*) FROM schema_migrations')).scalar())"], env=env, capture_output=True, text=True)
        assert check.stdout.split() == ["60", "2"]
        with (root / "migrations/001_foundation.sql").open("a") as stream:
            stream.write("\n-- audit modified applied migration\n")
        tamper = run("app.migrate")
        assert tamper.returncode != 0
        assert b"migration_failed" in tamper.stderr
    output("forward_upgrade", preserved_logs=60, migrations=2, modified_history_rejected=True, database=name)


def test_canonical_input_budget_readonly_measurement():
    total = 0
    with engine("admin").connect() as c:
        for row in c.execute(text("SELECT payload FROM jobs")):
            total += len(canonical_json(row[0]))
        charged = c.execute(text("SELECT sum(pg_column_size(payload)) FROM jobs")).scalar()
    assert total > 64*1024*1024 and charged < 64*1024*1024
    output("DEFECT_canonical_storage_measurement", canonical_bytes=total, charged_bytes=charged, limit_bytes=67108864)


def test_defect_session_cap_is_not_atomic_under_concurrent_inserts():
    # Last test: affects only audit sessions, not production or verify sessions.
    with engine("admin").begin() as c:
        c.execute(text("UPDATE sessions SET expires_at=now()-interval '1 second'"))
        c.execute(text("UPDATE rate_limits SET started_at=now()-interval '2 minutes'"))
    # Let the application clean expired AUDIT sessions first. Otherwise its DELETE
    # locks expired rows and accidentally serializes the two competing bootstraps.
    with httpx.Client(base_url=os.environ["API_URL"], timeout=15) as initial:
        assert initial.post("/api/v1/session", headers={"X-Bootstrap-Secret": os.environ["BOOTSTRAP_SECRET"]}).status_code == 200
    with engine("admin").begin() as c:
        for _ in range(98):
            c.execute(text("INSERT INTO sessions(digest,expires_at) VALUES (:digest,now()+interval '1 hour')"), {"digest": hashlib.sha256(uuid4().bytes).hexdigest()})
        c.exec_driver_sql("""CREATE OR REPLACE FUNCTION audit_session_delay() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN PERFORM pg_sleep(0.5); RETURN NEW; END $$""")
        if not c.execute(text("SELECT 1 FROM pg_trigger WHERE tgname='audit_session_delay'")).first():
            c.exec_driver_sql("CREATE TRIGGER audit_session_delay BEFORE INSERT ON sessions FOR EACH ROW EXECUTE FUNCTION audit_session_delay()")
    with httpx.Client(base_url=os.environ["API_URL"], timeout=15) as client:
        with futures.ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(lambda _: client.post("/api/v1/session", headers={"X-Bootstrap-Secret": os.environ["BOOTSTRAP_SECRET"]}).status_code, range(2)))
    with engine("admin").connect() as c:
        count = c.execute(text("SELECT count(*) FROM sessions WHERE expires_at>now()")).scalar()
    assert codes == [200, 200] and count == 101
    output("DEFECT_session_cap", initial_sessions=99, concurrent_successes=2, active_sessions=count, configured_limit=100, injected_insert_delay_seconds=0.5)
