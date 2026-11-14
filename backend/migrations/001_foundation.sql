CREATE TABLE datasets (
 id uuid PRIMARY KEY, status text NOT NULL CHECK(status IN ('PENDING','READY','FAILED')),
 created_at timestamptz NOT NULL DEFAULT now(), summary jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE incidents (
 dataset_id uuid NOT NULL REFERENCES datasets(id), id uuid NOT NULL,
 scenario_id uuid NOT NULL, service text NOT NULL, started_at timestamptz NOT NULL,
 ended_at timestamptz NOT NULL CHECK(ended_at>started_at), status text NOT NULL,
 data jsonb NOT NULL, PRIMARY KEY(dataset_id,id)
);
CREATE TABLE deployments (
 dataset_id uuid NOT NULL REFERENCES datasets(id), id uuid NOT NULL, service text NOT NULL,
 release text NOT NULL, deployed_at timestamptz NOT NULL, data jsonb NOT NULL,
 PRIMARY KEY(dataset_id,id)
);
CREATE TABLE log_events (
 dataset_id uuid NOT NULL, id uuid NOT NULL, incident_id uuid NOT NULL, service text NOT NULL,
 ts timestamptz NOT NULL, release text NOT NULL, severity text NOT NULL, data jsonb NOT NULL,
 PRIMARY KEY(dataset_id,id), FOREIGN KEY(dataset_id,incident_id) REFERENCES incidents(dataset_id,id)
);
CREATE INDEX log_filter ON log_events(dataset_id,service,ts,id);
CREATE TABLE sessions (
 digest text PRIMARY KEY, expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE rate_limits (bucket text PRIMARY KEY, started_at timestamptz NOT NULL, attempts int NOT NULL);
CREATE TABLE jobs (
 id uuid PRIMARY KEY, dataset_id uuid NOT NULL UNIQUE REFERENCES datasets(id),
 idempotency_key uuid NOT NULL UNIQUE, request_hash text NOT NULL,
 payload jsonb NOT NULL, state text NOT NULL DEFAULT 'QUEUED'
 CHECK(state IN ('QUEUED','RUNNING','SUCCEEDED','PARTIAL','FAILED','EXPIRED')),
 generation int NOT NULL DEFAULT 0, lease_until timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz,
 summary jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX job_queue ON jobs(state,created_at);
CREATE FUNCTION reject_source_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'immutable_source'; END $$;
CREATE TRIGGER immutable_logs BEFORE UPDATE OR DELETE ON log_events FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_incidents BEFORE UPDATE OR DELETE ON incidents FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
CREATE TRIGGER immutable_deployments BEFORE UPDATE OR DELETE ON deployments FOR EACH ROW EXECUTE FUNCTION reject_source_mutation();
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT SELECT,INSERT,UPDATE ON datasets,jobs TO traceops_api;
GRANT SELECT,INSERT,UPDATE,DELETE ON sessions,rate_limits TO traceops_api;
GRANT SELECT,INSERT,UPDATE ON datasets,jobs TO traceops_worker;
GRANT SELECT,INSERT ON incidents,deployments,log_events TO traceops_worker;
GRANT SELECT ON datasets,incidents,deployments,log_events TO traceops_reader;
