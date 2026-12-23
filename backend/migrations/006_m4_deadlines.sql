-- First execution clock survives leases/restarts; queue waiting remains separate.
ALTER TABLE jobs ADD COLUMN execution_started_at timestamptz;
ALTER TABLE jobs ADD COLUMN execution_deadline_at timestamptz;
ALTER TABLE jobs ADD CONSTRAINT execution_clock_pair CHECK (
 (execution_started_at IS NULL AND execution_deadline_at IS NULL) OR
 (execution_started_at IS NOT NULL AND execution_deadline_at IS NOT NULL AND execution_deadline_at=execution_started_at+interval '120 seconds'));
CREATE FUNCTION guard_execution_clock() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF current_user=pg_get_userbyid((SELECT relowner FROM pg_class WHERE oid=TG_RELID)) THEN RETURN NEW; END IF;
 IF (NEW.execution_started_at,NEW.execution_deadline_at) IS DISTINCT FROM (OLD.execution_started_at,OLD.execution_deadline_at) THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='immutable_execution_clock'; END IF;
 IF NEW.kind='investigation' AND NEW.state='RUNNING' AND OLD.execution_started_at IS NULL THEN
  NEW.execution_started_at=clock_timestamp();
  NEW.execution_deadline_at=NEW.execution_started_at+interval '120 seconds';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER a_execution_clock BEFORE UPDATE ON jobs FOR EACH ROW EXECUTE FUNCTION guard_execution_clock();

-- Preserve historical guard semantics except for an expired investigation's
-- cumulative execution clock, which can fail without consuming three leases.
CREATE OR REPLACE FUNCTION guard_job_transition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF current_user = pg_get_userbyid((SELECT relowner FROM pg_class WHERE oid=TG_RELID)) THEN RETURN NEW; END IF;
 IF (NEW.id,NEW.dataset_id,NEW.idempotency_key,NEW.request_hash,NEW.payload,NEW.created_at,NEW.canonical_bytes)
    IS DISTINCT FROM (OLD.id,OLD.dataset_id,OLD.idempotency_key,OLD.request_hash,OLD.payload,OLD.created_at,OLD.canonical_bytes) THEN
   RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='immutable_job_input'; END IF;
 IF OLD.kind='investigation' AND OLD.state='RUNNING' AND NEW.state='FAILED'
    AND OLD.execution_deadline_at<=clock_timestamp() AND OLD.lease_until<clock_timestamp()
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='QUEUED' AND NEW.state='RUNNING' AND NEW.generation=OLD.generation+1
    AND NEW.lease_until>clock_timestamp() AND NEW.lease_until<=clock_timestamp()+interval '120 seconds'
    AND NEW.summary=OLD.summary AND NEW.completed_at IS NULL THEN RETURN NEW; END IF;
 IF OLD.state='RUNNING' AND NEW.state='RUNNING' AND OLD.lease_until<clock_timestamp()
    AND OLD.generation<3 AND NEW.generation=OLD.generation+1
    AND NEW.lease_until>clock_timestamp() AND NEW.lease_until<=clock_timestamp()+interval '120 seconds'
    AND (OLD.execution_deadline_at IS NULL OR OLD.execution_deadline_at>clock_timestamp())
    AND NEW.summary=OLD.summary AND NEW.completed_at IS NULL THEN RETURN NEW; END IF;
 IF OLD.state='RUNNING' AND NEW.state IN ('SUCCEEDED','PARTIAL') AND OLD.lease_until>clock_timestamp()
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.kind IN ('docs','retrieval','investigation') AND OLD.state='RUNNING' AND NEW.state='FAILED' AND OLD.lease_until>clock_timestamp()
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='RUNNING' AND NEW.state='FAILED' AND OLD.lease_until<clock_timestamp() AND OLD.generation>=3
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='QUEUED' AND NEW.state='EXPIRED' AND OLD.created_at<clock_timestamp()-interval '30 minutes'
    AND NEW.generation=OLD.generation AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='invalid_job_transition';
END $$;

CREATE FUNCTION require_reconciled_terminal_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.data=jsonb_build_object('type','terminal','state','FAILED') AND EXISTS(
  SELECT 1 FROM jobs j JOIN investigations i ON i.id=j.id WHERE j.id=NEW.investigation_id
  AND j.state IN ('FAILED','EXPIRED') AND i.state='FAILED' AND j.generation=NEW.attempt AND i.attempt=NEW.attempt)
 THEN RETURN NEW; END IF;
 IF NOT EXISTS(SELECT 1 FROM jobs WHERE id=NEW.investigation_id AND kind='investigation'
  AND state='RUNNING' AND generation=NEW.attempt AND lease_until>clock_timestamp()) THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='stale_investigation_artifact'; END IF;
 RETURN NEW;
END $$;
DROP TRIGGER fence_event ON investigation_events;
CREATE TRIGGER fence_event BEFORE INSERT ON investigation_events FOR EACH ROW EXECUTE FUNCTION require_reconciled_terminal_event();

ALTER TABLE provider_intents ADD COLUMN http_attempts integer NOT NULL DEFAULT 0 CHECK(http_attempts BETWEEN 0 AND 4);
GRANT UPDATE(http_attempts) ON provider_intents TO traceops_worker;
CREATE FUNCTION guard_http_attempts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.http_attempts<>OLD.http_attempts+1 OR OLD.status<>'DISPATCHED' THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='invalid_http_attempt'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER guard_intent_http_attempts BEFORE UPDATE OF http_attempts ON provider_intents FOR EACH ROW EXECUTE FUNCTION guard_http_attempts();

CREATE VIEW local_operations AS SELECT
 (SELECT count(*) FROM jobs WHERE state='QUEUED') AS queued,
 (SELECT count(*) FROM jobs WHERE state='RUNNING') AS running,
 (SELECT coalesce(max(extract(epoch FROM (clock_timestamp()-created_at))),0) FROM jobs WHERE state='QUEUED') AS oldest_queue_seconds,
 (SELECT coalesce(max(extract(epoch FROM (clock_timestamp()-(lease_until-interval '120 seconds')))),0) FROM jobs WHERE state='RUNNING') AS oldest_lease_seconds,
 (SELECT coalesce(sum(canonical_bytes),0) FROM jobs) AS canonical_bytes,
 pg_database_size(current_database()) AS database_bytes,
 (SELECT coalesce(pg_total_relation_size(to_regclass('checkpoints')),0)+coalesce(pg_total_relation_size(to_regclass('checkpoint_blobs')),0)+coalesce(pg_total_relation_size(to_regclass('checkpoint_writes')),0)) AS checkpoint_bytes,
 (SELECT coalesce(sum(reserved_usd),0) FROM provider_intents) AS reserved_usd,
 (SELECT count(*) FROM provider_intents WHERE status='UNKNOWN') AS unknown_provider_calls;
REVOKE ALL ON local_operations FROM PUBLIC;
GRANT SELECT ON local_operations TO traceops_api;
