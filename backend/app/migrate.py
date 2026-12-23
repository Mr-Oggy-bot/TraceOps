"""Serialized, checksummed forward migrations. Never drop or reset user data."""
import hashlib
import os
from pathlib import Path
from psycopg import sql
from sqlalchemy import text
from app.db import engine
from app.ingestion.jsonl import canonical_json


def main() -> None:
    with engine("admin").begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(7001)"))
        connection.exec_driver_sql("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        for role in ("api", "worker", "reader"):
            name = f"traceops_{role}"
            if not connection.execute(text("SELECT 1 FROM pg_roles WHERE rolname=:name"), {"name": name}).first():
                # Driver composition handles identifiers/literals; no secrets printed.
                command = sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(name), sql.Literal(os.environ[f"DB_{role.upper()}_PASSWORD"]))
                connection.exec_driver_sql(command.as_string())
            connection.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {name}")
        connection.exec_driver_sql("CREATE TABLE IF NOT EXISTS schema_migrations(version text PRIMARY KEY, checksum text NOT NULL)")
        paths=sorted(Path("migrations").glob("*.sql"))
        available={path.name for path in paths}
        applied=set(connection.execute(text('SELECT version FROM schema_migrations')).scalars())
        if not paths or applied-available:
            raise RuntimeError('unsupported_database_schema')
        for path in paths:
            body = path.read_text()
            checksum = hashlib.sha256(body.encode()).hexdigest()
            previous = connection.execute(text("SELECT checksum FROM schema_migrations WHERE version=:version"), {"version": path.name}).scalar()
            if previous and previous != checksum:
                raise RuntimeError("migration_checksum_mismatch")
            if not previous:
                connection.exec_driver_sql(body)
                if path.name == "003_m1_security.sql":
                    # Exact original accounting unit: compact sorted UTF-8 JSON,
                    # not compressed storage or PostgreSQL's spaced JSON text.
                    for row in connection.execute(text("SELECT id,payload FROM jobs")).mappings():
                        connection.execute(text("UPDATE jobs SET canonical_bytes=:size WHERE id=:id"),
                                           {"id": row["id"], "size": len(canonical_json(row["payload"]))})
                    connection.exec_driver_sql("ALTER TABLE jobs VALIDATE CONSTRAINT positive_canonical_bytes")
                connection.execute(text("INSERT INTO schema_migrations VALUES (:version,:checksum)"), {"version": path.name, "checksum": checksum})
        # Suppress bind values / raw SQL in future server ERROR logs. Applies to
        # new role connections; migration failures themselves are already sanitized.
        for role in ("traceops_api", "traceops_worker", "traceops_reader"):
            connection.exec_driver_sql(f"ALTER ROLE {role} SET log_parameter_max_length_on_error=0")
            connection.exec_driver_sql(f"ALTER ROLE {role} SET log_min_error_statement='panic'")
            connection.exec_driver_sql(f"ALTER ROLE {role} SET log_error_verbosity='terse'")
    from app.investigations.checkpoints import setup
    setup()
    print('{"event":"migrations_verified"}')


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        if str(error) in {'unsupported_database_schema','migration_checksum_mismatch'}:
            raise SystemExit(str(error)) from None
        raise SystemExit("migration_failed; check database connectivity, credentials and migration checksums") from None
    except Exception:
        # Role DDL contains literal passwords; never emit exception SQL/tracebacks.
        raise SystemExit("migration_failed; check database connectivity, credentials and migration checksums") from None
