"""Versioned, field-aware policy for supported synthetic sensitive patterns."""
from __future__ import annotations
import re
from uuid import UUID

REDACTION_VERSION = "patterns-v2"
PATTERNS = (
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
    re.compile(r"\b\d(?:[ -]?\d){12,18}\b"),
    re.compile(r"(?i)\b(?:bearer\s+)[a-z0-9._~+/=-]+"),
    re.compile(r"(?i)\b(?:api[_-]?key|token|password|user[_-]?id)\s*[:=]\s*[^\s,;]+"),
)


def redact(value: str) -> str:
    for pattern in PATTERNS:
        value = pattern.sub("[REDACTED]", value)
    return value.replace("\x00", "[INVALID]")


def protected(value: str) -> bool:
    return redact(value) != value


def safe_output(value, key: str = ""):
    """Defense for legacy rows without modifying immutable historical evidence.

    Identity UUIDs remain stable. Arbitrary identifier/text fields are scrubbed;
    legacy structured sensitive keys are masked even without a pattern match.
    Never apply this function to authentication/session responses.
    """
    if key.lower() in {"password", "token", "api_key", "user_id", "email", "card_number"}:
        return "[REDACTED]"
    if isinstance(value, dict):
        return {name: safe_output(item, name) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe_output(item, key) for item in value]
    if isinstance(value, str):
        if key in {"id", "incident_id", "scenario_id", "dataset_id", "job_id", "trace_id", "document_id", "corpus_id", "chunk_id", "investigation_id", "dataset_version", "corpus_version"}:
            try:
                return str(UUID(value))
            except ValueError:
                pass
        if key in {"evidence_id","evidence_ids"}:
            try:
                if value.startswith('doc:'):
                    return 'doc:'+str(UUID(value[4:]))
                if value.startswith('agg:'):
                    _,identity,digest=value.split(':')
                    if not re.fullmatch('[0-9a-f]{16}',digest): raise ValueError
                    return f'agg:{UUID(identity)}:{digest}'
                left, right = value.split(":")
                return f"{UUID(left)}:{UUID(right)}"
            except ValueError:
                pass
        return redact(value)
    return value
