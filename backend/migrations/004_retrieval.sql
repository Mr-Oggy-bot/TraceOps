ALTER TABLE jobs ADD COLUMN kind text NOT NULL DEFAULT 'logs' CHECK(kind IN ('logs','docs','retrieval'));
CREATE FUNCTION immutable_job_kind() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN IF NEW.kind<>OLD.kind THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='immutable_job_kind'; END IF; RETURN NEW; END $$;
CREATE TRIGGER guard_job_kind BEFORE UPDATE ON jobs FOR EACH ROW EXECUTE FUNCTION immutable_job_kind();

CREATE TABLE document_versions (
 id uuid NOT NULL, version text NOT NULL, content_hash text NOT NULL,
 data jsonb NOT NULL, ingested_at timestamptz NOT NULL DEFAULT now(),
 created_job uuid NOT NULL REFERENCES jobs(id), PRIMARY KEY(id,version)
);
CREATE TABLE document_chunks (
 id uuid PRIMARY KEY, document_id uuid NOT NULL, document_version text NOT NULL,
 data jsonb NOT NULL, created_job uuid NOT NULL REFERENCES jobs(id),
 FOREIGN KEY(document_id,document_version) REFERENCES document_versions(id,version)
);
CREATE TABLE corpora (
 id uuid PRIMARY KEY, created_job uuid NOT NULL UNIQUE REFERENCES jobs(id),
 manifest jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE corpus_chunks (
 corpus_id uuid NOT NULL REFERENCES corpora(id), chunk_id uuid NOT NULL REFERENCES document_chunks(id),
 PRIMARY KEY(corpus_id,chunk_id)
);
CREATE TABLE corpus_head (singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), corpus_id uuid NOT NULL REFERENCES corpora(id));
CREATE FUNCTION require_live_document_job() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM jobs WHERE id=NEW.created_job AND kind='docs' AND state='RUNNING' AND lease_until>clock_timestamp()) THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='document_job_not_owned';
 END IF; RETURN NEW;
END $$;
CREATE TRIGGER guard_document_insert BEFORE INSERT ON document_versions FOR EACH ROW EXECUTE FUNCTION require_live_document_job();
CREATE TRIGGER guard_chunk_insert BEFORE INSERT ON document_chunks FOR EACH ROW EXECUTE FUNCTION require_live_document_job();
CREATE TRIGGER guard_corpus_insert BEFORE INSERT ON corpora FOR EACH ROW EXECUTE FUNCTION require_live_document_job();
CREATE TRIGGER immutable_documents BEFORE UPDATE OR DELETE ON document_versions FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_document_chunks BEFORE UPDATE OR DELETE ON document_chunks FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_corpora BEFORE UPDATE OR DELETE ON corpora FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_corpus_chunks BEFORE UPDATE OR DELETE ON corpus_chunks FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE FUNCTION require_live_corpus() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM corpora c JOIN jobs j ON j.id=c.created_job WHERE c.id=NEW.corpus_id AND j.kind='docs' AND j.state='RUNNING' AND j.lease_until>clock_timestamp()) THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='corpus_not_owned';
 END IF; RETURN NEW;
END $$;
CREATE TRIGGER guard_membership BEFORE INSERT ON corpus_chunks FOR EACH ROW EXECUTE FUNCTION require_live_corpus();
CREATE TRIGGER guard_corpus_head BEFORE INSERT OR UPDATE ON corpus_head FOR EACH ROW EXECUTE FUNCTION require_live_corpus();
REVOKE ALL ON document_versions,document_chunks,corpora,corpus_chunks,corpus_head FROM PUBLIC;
GRANT SELECT ON document_versions,document_chunks,corpora,corpus_chunks,corpus_head TO traceops_reader;
GRANT SELECT,INSERT ON document_versions,document_chunks,corpora,corpus_chunks,corpus_head TO traceops_worker;
GRANT UPDATE(corpus_id) ON corpus_head TO traceops_worker;

-- Preserve M1 transitions; additionally allow live M2 attempts to report a
-- permanent validation/index failure rather than falsely succeeding or retrying.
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
 IF OLD.kind IN ('docs','retrieval') AND OLD.state='RUNNING' AND NEW.state='FAILED' AND OLD.lease_until>clock_timestamp()
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='RUNNING' AND NEW.state='FAILED' AND OLD.lease_until<clock_timestamp() AND OLD.generation>=3
    AND NEW.generation=OLD.generation AND NEW.lease_until=OLD.lease_until AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 IF OLD.state='QUEUED' AND NEW.state='EXPIRED' AND OLD.created_at<clock_timestamp()-interval '30 minutes'
    AND NEW.generation=OLD.generation AND NEW.completed_at IS NOT NULL THEN RETURN NEW; END IF;
 RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='invalid_job_transition';
END $$;
