"""Single-user opaque bearer sessions; only digests persist in PostgreSQL."""
import hashlib
import hmac
import os
import secrets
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


def bootstrap(secret: str) -> str:
    limited("bootstrap", 30)
    expected = os.environ["BOOTSTRAP_SECRET"]
    if len(expected) < 32 or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise HTTPException(401, "invalid_credentials")
    token = secrets.token_urlsafe(32)
    with engine("api").begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(7004)"))
        c.execute(text("DELETE FROM sessions WHERE expires_at<now()"))
        if c.execute(text("SELECT count(*) FROM sessions")).scalar() >= 100:
            raise HTTPException(429, "session_limit")
        c.execute(text("INSERT INTO sessions(digest,expires_at) VALUES (:digest,now()+interval '1 hour')"),
                  {"digest": hashlib.sha256(token.encode()).hexdigest()})
    return token


def authenticate(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer ") or len(header) > 200:
        raise HTTPException(401, "authentication_required")
    digest = hashlib.sha256(header[7:].encode()).hexdigest()
    with engine("api").connect() as c:
        found = c.execute(text("SELECT 1 FROM sessions WHERE digest=:digest AND expires_at>now()"), {"digest": digest}).first()
    if not found:
        raise HTTPException(401, "session_expired_or_invalid")
    limited("authenticated", 120)
    return digest
