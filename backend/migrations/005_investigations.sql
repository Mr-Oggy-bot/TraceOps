ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check CHECK(kind IN ('logs','docs','retrieval','investigation'));
CREATE TABLE investigations (
 id uuid PRIMARY KEY REFERENCES jobs(id), snapshot jsonb NOT NULL,
 state text NOT NULL DEFAULT 'NEW' CHECK(state IN ('NEW','PLANNING','GATHERING','SYNTHESIS','VERIFY','DONE','INCONCLUSIVE','PARTIAL','FAILED')),
 attempt integer NOT NULL DEFAULT 0, report jsonb, created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz
);
CREATE TABLE investigation_evidence (
 investigation_id uuid NOT NULL REFERENCES investigations(id), evidence_id text NOT NULL,
 attempt integer NOT NULL, data jsonb NOT NULL, PRIMARY KEY(investigation_id,evidence_id)
);
CREATE TABLE investigation_tools (
 investigation_id uuid NOT NULL REFERENCES investigations(id), tool text NOT NULL,
 attempt integer NOT NULL, data jsonb NOT NULL, PRIMARY KEY(investigation_id,tool)
);
CREATE TABLE investigation_events (
 investigation_id uuid NOT NULL REFERENCES investigations(id), seq integer NOT NULL CHECK(seq BETWEEN 1 AND 64),
 attempt integer NOT NULL, data jsonb NOT NULL, PRIMARY KEY(investigation_id,seq)
);
CREATE TABLE provider_intents (
 investigation_id uuid NOT NULL REFERENCES investigations(id), phase text NOT NULL CHECK(phase IN ('plan','synthesize')),
 attempt integer NOT NULL, input_hash text NOT NULL, reserved_usd numeric(14,6) NOT NULL CHECK(reserved_usd>=0),
 status text NOT NULL CHECK(status IN ('DISPATCHED','COMPLETE','UNKNOWN')),
 response jsonb, usage jsonb, request_id text, PRIMARY KEY(investigation_id,phase)
);
CREATE TABLE feedback (
 id uuid PRIMARY KEY, investigation_id uuid NOT NULL REFERENCES investigations(id),
 rating text NOT NULL CHECK(rating IN ('correct','partially_correct','unsupported','incorrect')),
 comment text NOT NULL CHECK(length(comment)<=2000), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION guard_investigation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.snapshot IS DISTINCT FROM OLD.snapshot OR NEW.id<>OLD.id OR NEW.created_at<>OLD.created_at
    OR OLD.state IN ('DONE','INCONCLUSIVE','PARTIAL','FAILED') THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='immutable_investigation';
 END IF;
 IF NEW.state='FAILED' AND EXISTS(SELECT 1 FROM jobs WHERE id=NEW.id AND state IN ('FAILED','EXPIRED') AND generation=NEW.attempt) THEN RETURN NEW; END IF;
 IF NOT EXISTS(SELECT 1 FROM jobs WHERE id=NEW.id AND state='RUNNING' AND generation=NEW.attempt AND lease_until>clock_timestamp()) THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='stale_investigation';
 END IF; RETURN NEW;
END $$;
CREATE TRIGGER guarded_investigation BEFORE UPDATE ON investigations FOR EACH ROW EXECUTE FUNCTION guard_investigation();
CREATE FUNCTION require_investigation_attempt() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM jobs WHERE id=NEW.investigation_id AND kind='investigation'
               AND state='RUNNING' AND generation=NEW.attempt AND lease_until>clock_timestamp()) THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='stale_investigation_artifact';
 END IF; RETURN NEW;
END $$;
CREATE TRIGGER fence_evidence BEFORE INSERT ON investigation_evidence FOR EACH ROW EXECUTE FUNCTION require_investigation_attempt();
CREATE TRIGGER fence_tool BEFORE INSERT ON investigation_tools FOR EACH ROW EXECUTE FUNCTION require_investigation_attempt();
CREATE TRIGGER fence_event BEFORE INSERT ON investigation_events FOR EACH ROW EXECUTE FUNCTION require_investigation_attempt();
CREATE TRIGGER fence_intent BEFORE INSERT OR UPDATE ON provider_intents FOR EACH ROW EXECUTE FUNCTION require_investigation_attempt();
CREATE TRIGGER immutable_run_evidence BEFORE UPDATE OR DELETE ON investigation_evidence FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_run_tools BEFORE UPDATE OR DELETE ON investigation_tools FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_run_events BEFORE UPDATE OR DELETE ON investigation_events FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_feedback BEFORE UPDATE OR DELETE ON feedback FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
REVOKE ALL ON investigations,investigation_evidence,investigation_tools,investigation_events,provider_intents,feedback FROM PUBLIC;
GRANT SELECT,INSERT ON investigations,feedback TO traceops_api;
GRANT SELECT ON investigations,investigation_evidence,investigation_tools,investigation_events TO traceops_reader;
GRANT SELECT,INSERT ON investigation_evidence,investigation_tools,investigation_events,provider_intents TO traceops_worker;
GRANT SELECT ON investigations TO traceops_worker;
GRANT UPDATE(state,attempt,report,completed_at) ON investigations TO traceops_worker;
GRANT UPDATE(status,response,usage,request_id,attempt) ON provider_intents TO traceops_worker;
CREATE FUNCTION immutable_provider_reservation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (NEW.input_hash,NEW.reserved_usd,NEW.investigation_id,NEW.phase) IS DISTINCT FROM (OLD.input_hash,OLD.reserved_usd,OLD.investigation_id,OLD.phase)
    OR OLD.status='COMPLETE' THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='immutable_provider_intent'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER guard_provider_reservation BEFORE UPDATE ON provider_intents FOR EACH ROW EXECUTE FUNCTION immutable_provider_reservation();

CREATE OR REPLACE FUNCTION guard_job_transition() RETURNS trigger LANGUAGE plpgsql AS $$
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
 IF OLD.kind IN ('docs','retrieval','investigation') AND OLD.state='RUNNING' AND NEW.state='FAILED' AND OLD.lease_until>clock_timestamp()
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='RUNNING' AND NEW.state='FAILED' AND OLD.lease_until<clock_timestamp() AND OLD.generation>=3
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='QUEUED' AND NEW.state='EXPIRED' AND OLD.created_at<clock_timestamp()-interval '30 minutes'
    AND NEW.generation=OLD.generation AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='invalid_job_transition';
END $$;
