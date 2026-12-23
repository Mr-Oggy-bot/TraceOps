"""Single-user opaque bearer sessions; only digests persist in PostgreSQL."""
import hashlib
import hmac
import os
import secrets
from contextlib import contextmanager
from fastapi import HTTPException, Request
from sqlalchemy import text
from app.db import engine


def limited(bucket: str, maximum: int) -> None:
    with engine("api").begin() as c:
        count = c.execute(text("""INSERT INTO rate_limits VALUES (:bucket,now(),1)
            ON CONFLICT(bucket) DO UPDATE SET
            attempts=CASE WHEN rate_limits.started_at<now()-interval '1 minute' THEN 1 ELSE rate_limits.attempts+1 END,
            started_at=CASE WHEN rate_limits.started_at<now()-interval '1 minute' THEN now() ELSE rate_limits.started_at END
            RETURNING attempts"""), {"bucket": bucket}).scalar()
    if count > maximum:
        raise HTTPException(429, "rate_limit")


RESOURCE_SCOPE='local-user-v1'

def active_investigation(connection):
    return bool(connection.execute(text("SELECT EXISTS(SELECT 1 FROM investigations WHERE state NOT IN ('DONE','INCONCLUSIVE','PARTIAL','FAILED'))")).scalar())


def bootstrap(secret: str,purpose: str='investigation') -> str:
    if purpose not in {'investigation','evaluation'}:raise HTTPException(422,'invalid_session_purpose')
    limited("bootstrap", 30)
    expected = os.environ["BOOTSTRAP_SECRET"]
    if len(expected) < 32 or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise HTTPException(401, "invalid_credentials")
    token = secrets.token_urlsafe(32)
    with engine("api").begin() as c:
        c.execute(text('SELECT pg_advisory_xact_lock(7021)'))
        if purpose=='evaluation' and active_investigation(c):raise HTTPException(409,'evaluation_unavailable_during_investigation')
        c.execute(text("SELECT pg_advisory_xact_lock(7004)"))
        c.execute(text("DELETE FROM sessions WHERE expires_at<now()"))
        if c.execute(text("SELECT count(*) FROM sessions")).scalar() >= 100:
            raise HTTPException(429, "session_limit")
        c.execute(text("INSERT INTO sessions(digest,expires_at,purpose,resource_scope) VALUES (:digest,now()+interval '1 hour',:purpose,:scope)"),
                  {"digest": hashlib.sha256(token.encode()).hexdigest(),'purpose':purpose,'scope':RESOURCE_SCOPE})
    return token


def authenticate(request: Request) -> str:
    if request.headers.get('x-resource-scope',RESOURCE_SCOPE)!=RESOURCE_SCOPE:raise HTTPException(403,'resource_scope_denied')
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer ") or len(header) > 200:
        raise HTTPException(401, "authentication_required")
    digest = hashlib.sha256(header[7:].encode()).hexdigest()
    with engine("api").connect() as c:
        found = c.execute(text("SELECT 1 FROM sessions WHERE digest=:digest AND expires_at>now() AND resource_scope=:scope"), {"digest": digest,'scope':RESOURCE_SCOPE}).first()
    if not found:
        raise HTTPException(401, "session_expired_or_invalid")
    limited("authenticated", 120)
    return digest


def investigator(request: Request) -> str:
    digest=authenticate(request)
    with engine('api').connect() as connection:
        purpose=connection.execute(text('SELECT purpose FROM sessions WHERE digest=:digest'),{'digest':digest}).scalar()
    if purpose!='investigation':raise HTTPException(403,'investigation_capability_required')
    return digest


@contextmanager
def evaluation_read(digest):
    # Same lock as session issue and durable investigation admission. Recheck
    # revocation/purpose inside the read transaction; a stale token never reads.
    with engine('api').begin() as connection:
        connection.execute(text('SELECT pg_advisory_xact_lock(7021)'))
        row=connection.execute(text('SELECT purpose,resource_scope,expires_at>now() AS live FROM sessions WHERE digest=:digest'),{'digest':digest}).mappings().first()
        if not row or not row['live']:raise HTTPException(401,'session_expired_or_invalid')
        if row['resource_scope']!=RESOURCE_SCOPE or row['purpose']!='evaluation':raise HTTPException(403,'evaluation_capability_required')
        if active_investigation(connection):raise HTTPException(409,'evaluation_unavailable_during_investigation')
        yield connection


def investigation_admission(connection):
    connection.execute(text('SELECT pg_advisory_xact_lock(7021)'))
    connection.execute(text("DELETE FROM sessions WHERE purpose='evaluation' AND resource_scope=:scope"),{'scope':RESOURCE_SCOPE})
