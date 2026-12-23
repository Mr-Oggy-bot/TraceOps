-- Completed evaluator publications are separate from model-facing evidence.
DO $$ BEGIN IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='traceops_evaluator') THEN
 CREATE ROLE traceops_evaluator NOLOGIN; END IF; END $$;
GRANT USAGE ON SCHEMA public TO traceops_evaluator;
CREATE TABLE evaluation_runs (
 id uuid PRIMARY KEY, publication_key uuid NOT NULL UNIQUE,
 content_hash text NOT NULL CHECK(content_hash~'^[0-9a-f]{64}$'),
 canonical_bytes bigint NOT NULL CHECK(canonical_bytes BETWEEN 1 AND 2097152),
 payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE evaluation_links (
 evaluation_id uuid NOT NULL REFERENCES evaluation_runs(id), case_id uuid NOT NULL,
 strategy text NOT NULL CHECK(strategy IN ('agent','retrieval_only')),
 repetition integer NOT NULL CHECK(repetition BETWEEN 1 AND 3),
 investigation_id uuid NOT NULL REFERENCES investigations(id),
 PRIMARY KEY(evaluation_id,case_id,strategy,repetition),
 UNIQUE(evaluation_id,investigation_id)
);
CREATE TRIGGER immutable_evaluations BEFORE UPDATE OR DELETE ON evaluation_runs FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_evaluation_links BEFORE UPDATE OR DELETE ON evaluation_links FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
REVOKE ALL ON evaluation_runs,evaluation_links FROM PUBLIC,traceops_api,traceops_reader,traceops_worker;
GRANT SELECT ON evaluation_runs TO traceops_api;
GRANT SELECT,INSERT ON evaluation_runs,evaluation_links TO traceops_evaluator;
GRANT SELECT ON investigations TO traceops_evaluator;
