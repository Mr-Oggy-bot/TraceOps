-- Additive upgrade; historical payloads/facts are preserved, never rewritten.
ALTER TABLE jobs ADD COLUMN canonical_bytes bigint NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD CONSTRAINT positive_canonical_bytes CHECK (canonical_bytes>0) NOT VALID;
REVOKE UPDATE ON jobs,datasets FROM traceops_api;
REVOKE INSERT,UPDATE ON jobs,datasets FROM traceops_worker;
GRANT UPDATE (state,generation,lease_until,completed_at,summary) ON jobs TO traceops_worker;
GRANT UPDATE (status,summary) ON datasets TO traceops_worker;
REVOKE UPDATE ON sessions FROM traceops_api;
DO $$ BEGIN EXECUTE 'REVOKE TEMPORARY ON DATABASE ' || quote_ident(current_database()) || ' FROM PUBLIC, traceops_reader, traceops_api, traceops_worker'; END $$;

CREATE FUNCTION guard_job_transition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF current_user = pg_get_userbyid((SELECT relowner FROM pg_class WHERE oid=TG_RELID)) THEN RETURN NEW; END IF;
 IF (NEW.id,NEW.dataset_id,NEW.idempotency_key,NEW.request_hash,NEW.payload,NEW.created_at,NEW.canonical_bytes)
    IS DISTINCT FROM (OLD.id,OLD.dataset_id,OLD.idempotency_key,OLD.request_hash,OLD.payload,OLD.created_at,OLD.canonical_bytes) THEN
   RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='immutable_job_input';
 END IF;
 IF OLD.state='QUEUED' AND NEW.state='RUNNING' AND NEW.generation=OLD.generation+1
    AND NEW.lease_until>clock_timestamp() AND NEW.lease_until<=clock_timestamp()+interval '120 seconds'
    AND NEW.summary=OLD.summary AND NEW.completed_at IS NULL THEN RETURN NEW; END IF;
 IF OLD.state='RUNNING' AND NEW.state='RUNNING' AND OLD.lease_until<clock_timestamp()
    AND OLD.generation<3 AND NEW.generation=OLD.generation+1
    AND NEW.lease_until>clock_timestamp() AND NEW.lease_until<=clock_timestamp()+interval '120 seconds'
    AND NEW.summary=OLD.summary AND NEW.completed_at IS NULL THEN RETURN NEW; END IF;
 IF OLD.state='RUNNING' AND NEW.state IN ('SUCCEEDED','PARTIAL') AND OLD.lease_until>clock_timestamp()
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='RUNNING' AND NEW.state='FAILED' AND OLD.lease_until<clock_timestamp() AND OLD.generation>=3
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='QUEUED' AND NEW.state='EXPIRED' AND OLD.created_at<clock_timestamp()-interval '30 minutes'
    AND NEW.generation=OLD.generation AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='invalid_job_transition';
END $$;
CREATE TRIGGER guarded_job_update BEFORE UPDATE ON jobs FOR EACH ROW EXECUTE FUNCTION guard_job_transition();

CREATE FUNCTION guard_dataset_transition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF current_user = pg_get_userbyid((SELECT relowner FROM pg_class WHERE oid=TG_RELID)) THEN RETURN NEW; END IF;
 IF NEW.id<>OLD.id OR NEW.created_at<>OLD.created_at OR OLD.status<>'PENDING' THEN
   RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='immutable_dataset';
 END IF;
 IF NEW.status='READY' AND EXISTS(SELECT 1 FROM jobs WHERE dataset_id=OLD.id
    AND state IN ('SUCCEEDED','PARTIAL') AND summary=NEW.summary) THEN RETURN NEW; END IF;
 IF NEW.status='FAILED' AND EXISTS(SELECT 1 FROM jobs WHERE dataset_id=OLD.id AND state IN ('FAILED','EXPIRED')) THEN RETURN NEW; END IF;
 RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='invalid_dataset_transition';
END $$;
CREATE TRIGGER guarded_dataset_update BEFORE UPDATE ON datasets FOR EACH ROW EXECUTE FUNCTION guard_dataset_transition();

CREATE OR REPLACE FUNCTION require_pending_dataset() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM datasets WHERE id=NEW.dataset_id AND status='PENDING')
    OR NOT EXISTS (SELECT 1 FROM jobs WHERE dataset_id=NEW.dataset_id AND state='RUNNING' AND lease_until>clock_timestamp()) THEN
   RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='dataset_not_owned_for_publication';
 END IF;
 RETURN NEW;
END $$;
