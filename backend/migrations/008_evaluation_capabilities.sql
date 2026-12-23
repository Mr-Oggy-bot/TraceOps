-- Legacy tokens retain investigator-only access; no historical facts change.
ALTER TABLE sessions ADD COLUMN purpose text NOT NULL DEFAULT 'investigation'
 CHECK(purpose IN ('investigation','evaluation'));
ALTER TABLE sessions ADD COLUMN resource_scope text NOT NULL DEFAULT 'local-user-v1';
CREATE INDEX sessions_purpose_scope ON sessions(resource_scope,purpose);
