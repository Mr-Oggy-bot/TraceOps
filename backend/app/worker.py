"""One bounded ingestion worker with leased attempts and fenced publication."""
from __future__ import annotations
import argparse
import json
import os
import time
import subprocess
import sys
import signal
import psycopg
from dataclasses import asdict,replace
from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.db import engine, query_one
from app.schemas.records import IncidentRecord,DeploymentRecord,LogRecord,RecordError
from app.security import redact


def claim() -> dict | None:
    lease = int(os.getenv("LEASE_SECONDS", "120"))
    if not 2 <= lease <= 120:
        raise ValueError("invalid_lease_seconds")
    with engine("worker").begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(7003)"))
        c.execute(text("UPDATE jobs SET state='EXPIRED',completed_at=now() WHERE state='QUEUED' AND created_at<now()-interval '30 minutes'"))
        c.execute(text("UPDATE jobs SET state='FAILED',completed_at=now(),summary='{\"error\":\"attempt_limit\"}' WHERE state='RUNNING' AND lease_until<now() AND generation>=3"))
        c.execute(text("UPDATE jobs SET state='FAILED',completed_at=now(),summary='{\"error\":\"execution_deadline_exhausted\"}' WHERE kind='investigation' AND state='RUNNING' AND lease_until<clock_timestamp() AND execution_deadline_at<=clock_timestamp()"))
        c.execute(text("UPDATE datasets SET status='FAILED' WHERE id IN (SELECT dataset_id FROM jobs WHERE state IN ('FAILED','EXPIRED')) AND status='PENDING'"))
        reconciled=c.execute(text("""UPDATE investigations i SET state='FAILED',attempt=j.generation,completed_at=now(),report=jsonb_build_object('status','FAILED','error',coalesce(j.summary->>'error','job_expired_or_exhausted'))
            FROM jobs j WHERE i.id=j.id AND j.state IN ('FAILED','EXPIRED') AND i.state NOT IN ('DONE','INCONCLUSIVE','PARTIAL','FAILED')"""))
        # Terminal state and final event commit with failed job reconciliation.
        c.execute(text("""INSERT INTO investigation_events(investigation_id,seq,attempt,data)
            SELECT i.id,coalesce((SELECT max(e.seq) FROM investigation_events e WHERE e.investigation_id=i.id),0)+1,
                   i.attempt,'{"type":"terminal","state":"FAILED"}'::jsonb
            FROM investigations i JOIN jobs j ON j.id=i.id WHERE i.state='FAILED' AND j.state IN ('FAILED','EXPIRED')
            AND NOT EXISTS(SELECT 1 FROM investigation_events e WHERE e.investigation_id=i.id AND e.data->>'type'='terminal')"""))
        if c.execute(text("SELECT 1 FROM jobs WHERE state='RUNNING' AND lease_until>now() LIMIT 1")).first():
            return None
        row = query_one(c, """SELECT * FROM jobs WHERE state='QUEUED' OR
            (state='RUNNING' AND lease_until<now() AND generation<3)
            ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED""")
        if not row:
            return None
        # Leave room for two takeovers inside the immutable 120-second
        # investigation clock. Other jobs retain their original lease.
        if row["kind"] == "investigation":
            lease = min(lease, 35)
        generation = row["generation"] + 1
        updated = query_one(c, """UPDATE jobs SET state='RUNNING',generation=:g,
            lease_until=least(clock_timestamp()+make_interval(secs=>:lease),coalesce(execution_deadline_at,'infinity'::timestamptz)) WHERE id=:id RETURNING *""",
            g=generation, lease=lease, id=row["id"])
        return dict(updated)


def publish(job: dict) -> bool:
    with engine("worker").begin() as c:
        current = query_one(c, "SELECT generation,state,lease_until>clock_timestamp() AS live FROM jobs WHERE id=:id FOR UPDATE", id=job["id"])
        if not current or current["generation"] != job["generation"] or current["state"] != "RUNNING" or not current["live"]:
            return False
        lease_end = c.execute(text("SELECT lease_until FROM jobs WHERE id=:id"), {"id": job["id"]}).scalar()
        remaining = max(0, (lease_end-datetime.now(timezone.utc)).total_seconds())
        deadline = time.monotonic() + min(remaining, 120)
        def check_deadline():
            left = deadline-time.monotonic()
            if left <= 0:
                raise RuntimeError("lease_expired_during_publication")
            # Bound each SQL statement by the remaining overall budget as well.
            c.execute(text("SELECT set_config('statement_timeout',:timeout,true)"),
                      {"timeout": str(max(1, min(5000, int(left*1000))))})
        payload, dataset = job["payload"], job["dataset_id"]
        rejected = list(payload["rejections"])
        # Re-validate the projection of pre-upgrade jobs. Preserve their accepted
        # payload bytes; never copy legacy protected values into new fact rows.
        def validated(rows, model, kind):
            valid=[]
            for original in rows:
                check_deadline()
                try:
                    record=model.from_dict(original)
                    if kind=='log': record=replace(record,message=redact(record.message))
                    valid.append(asdict(record))
                except (RecordError,TypeError,KeyError):
                    rejected.append({'source_type':kind,'code':'legacy_record_rejected_by_current_policy'})
            return valid
        incidents=validated(payload['incidents'],IncidentRecord,'incident')
        deployments=validated(payload['deployments'],DeploymentRecord,'deployment')
        logs=validated(payload['logs'],LogRecord,'log')
        for row in incidents:
            check_deadline()
            c.execute(text("""INSERT INTO incidents(dataset_id,id,scenario_id,service,started_at,ended_at,status,data)
                VALUES (:dataset,:id,:scenario,:service,:start,:end,:status,CAST(:body AS jsonb))"""),
                {"dataset": dataset, "id": row["id"], "scenario": row["scenario_id"], "service": row["service"],
                 "start": row["started_at"], "end": row["ended_at"], "status": row["status"], "body": json.dumps(row)})
        for row in deployments:
            check_deadline()
            c.execute(text("""INSERT INTO deployments(dataset_id,id,service,release,deployed_at,data)
                VALUES (:dataset,:id,:service,:release,:ts,CAST(:body AS jsonb))"""),
                {"dataset": dataset, "id": row["id"], "service": row["service"], "release": row["release"],
                 "ts": row["deployed_at"], "body": json.dumps(row)})
        incident_ids = {row["id"] for row in incidents}
        accepted = 0
        for index, row in enumerate(logs):
            check_deadline()
            if row["incident_id"] not in incident_ids:
                rejected.append({"record_id": row["id"], "code": "unknown_incident"})
                continue
            c.execute(text("""INSERT INTO log_events(dataset_id,id,incident_id,service,ts,release,severity,data)
                VALUES (:dataset,:id,:incident,:service,:ts,:release,:severity,CAST(:body AS jsonb))"""),
                {"dataset": dataset, "id": row["id"], "incident": row["incident_id"], "service": row["service"],
                 "ts": row["ts"], "release": row["release"], "severity": row["severity"], "body": json.dumps(row)})
            accepted += 1
        summary = {"accepted": accepted, "rejected": len(rejected), "rejections": rejected,
                   "duplicates": payload["duplicates"], "schema_version": 1}
        check_deadline()
        changed = c.execute(text("""UPDATE jobs SET state=:state,summary=CAST(:summary AS jsonb),
            completed_at=now() WHERE id=:id AND generation=:g AND lease_until>clock_timestamp()"""),
            {"state": "PARTIAL" if rejected else "SUCCEEDED", "summary": json.dumps(summary), "id": job["id"], "g": job["generation"]})
        if changed.rowcount != 1:
            raise RuntimeError("lease_expired_during_publication")  # roll back every source insert
        c.execute(text("UPDATE datasets SET status='READY',summary=CAST(:summary AS jsonb) WHERE id=:id AND status='PENDING'"),
                  {"id": dataset, "summary": json.dumps(summary)})
    return True


def execute_attempt(identity: str, generation: int) -> bool:
    with engine("worker").connect() as c:
        row = query_one(c, "SELECT * FROM jobs WHERE id=:id AND generation=:g", id=identity, g=generation)
    if row:
        from app.telemetry import run_id,correlation_id,span,flush
        run_id.set(str(row['id']))
        correlation_id.set(row['payload'].get('request_correlation_id',''))
        try:
            with span('worker.attempt',attempt=generation,
                      queue_age_ms=round(((row.get('execution_started_at') or datetime.now(timezone.utc))-row['created_at']).total_seconds()*1000),
                      lease_remaining_ms=max(0,round((row['lease_until']-datetime.now(timezone.utc)).total_seconds()*1000))):
                return dispatch(dict(row))
        finally:
            flush()
    return False


def dispatch(row: dict) -> bool:
    if row:
        if row['kind']=='investigation':
            from app.investigations.workflow import execute
            return execute(dict(row))
        if row['kind'] != 'logs':
            from app.retrieval.worker import execute
            return execute(dict(row))
        return publish(dict(row))
    return False


def supervise(job: dict) -> bool:
    """Kill an over-budget attempt, including Python stalls, not just DB waits.

    The child is part of the existing worker service, not a new service or queue.
    Closing its connections rolls back in-flight work; lease/fencing still decides
    recovery. No payload or secrets are passed on a process command line.
    """
    remaining = max(0.001, min(120, (job["lease_until"]-datetime.now(timezone.utc)).total_seconds()))
    with subprocess.Popen([sys.executable, "-m", "app.worker", "--execute", str(job["id"]),
                           "--generation", str(job["generation"])]) as child:
        try:
            return child.wait(timeout=remaining) == 0
        except subprocess.TimeoutExpired:
            child.kill(); child.wait()
            print('{"event":"worker_attempt_timeout"}', flush=True)
            return False
        except BaseException:
            child.kill(); child.wait()
            raise


def main() -> None:
    from app.config import validate_runtime
    validate_runtime('worker')
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--execute")
    parser.add_argument("--generation", type=int)
    args = parser.parse_args()
    if args.execute:
        try:
            if not execute_attempt(args.execute, args.generation):
                raise SystemExit(2)
        except (SQLAlchemyError, RuntimeError, psycopg.Error):
            print('{"event":"worker_dependency_or_lease_error"}', flush=True)
            raise SystemExit(1) from None
        return
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        from app.retrieval.worker import verify_active
        verify_active()
    except (SQLAlchemyError,RuntimeError):
        # Log a safe setup failure, but keep ingestion available to rebuild a
        # missing derived generation. Each retrieval also validates its manifest.
        print('{"event":"retrieval_index_unavailable"}',flush=True)
    while True:
        try:
            job = claim()
            if job:
                success = supervise(job)
                print(json.dumps({"event": "ingestion_attempt", "job_id": str(job["id"]), "kind":job['kind'], "attempt_completed": success}), flush=True)
        except (SQLAlchemyError, RuntimeError):
            # Never echo DB parameters, payloads, credentials or exception text.
            print('{"event":"worker_dependency_or_lease_error"}', flush=True)
        if args.once:
            return
        time.sleep(0.5)


if __name__ == "__main__":
    main()
