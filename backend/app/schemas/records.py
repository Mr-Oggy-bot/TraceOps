"""Version-one synthetic evidence contracts.

These domain records are deliberately independent of framework validation errors,
which can include raw sensitive inputs. HTTP adapters will wrap these contracts.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import re
from typing import Any, Mapping
from uuid import UUID
from app.security import protected

SCHEMA_VERSION = 1
IDENTIFIER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}\Z")
SEVERITIES = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class RecordError(ValueError):
    """Safe error code: never includes the rejected value."""


def identifier(value: Any) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise RecordError("invalid_identifier")
    if protected(value):
        raise RecordError("protected_identifier")
    return value


def uuid_text(value: Any) -> str:
    try:
        if not isinstance(value, str):
            raise ValueError
        return str(UUID(value))
    except ValueError:
        raise RecordError("invalid_uuid") from None


def trace_identifier(value: Any) -> str:
    # Canonical UUID traces are structured identities, not card-number text.
    # A broad digit/hyphen pattern can otherwise corrupt legitimate joins.
    if isinstance(value,str):
        try:
            canonical=str(UUID(value))
            if canonical==value.lower(): return canonical
        except ValueError:
            pass
    return identifier(value)


def utc_text(value: Any) -> str:
    if not isinstance(value, str) or "T" not in value:
        raise RecordError("invalid_timestamp")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise RecordError("invalid_timestamp") from None
    if stamp.tzinfo is None or stamp.utcoffset() != timezone.utc.utcoffset(stamp):
        raise RecordError("timestamp_must_be_utc")
    return stamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_keys(data: Mapping[str, Any], required: set[str]) -> None:
    if set(data) != required:
        raise RecordError("invalid_fields")
    if type(data.get("schema_version")) is not int or data["schema_version"] != SCHEMA_VERSION:
        raise RecordError("unsupported_schema_version")


@dataclass(frozen=True, slots=True)
class LogRecord:
    id: str
    incident_id: str
    service: str
    ts: str
    severity: str
    message: str
    trace_id: str
    release: str
    schema_version: int = SCHEMA_VERSION

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> LogRecord:
        validate_keys(data, set(cls.__dataclass_fields__))
        if not isinstance(data["severity"], str):
            raise RecordError("invalid_field_type")
        if data["severity"] not in SEVERITIES:
            raise RecordError("invalid_severity")
        message = data["message"]
        if not isinstance(message, str) or not message.strip() or "\x00" in message:
            raise RecordError("invalid_message")
        try:
            if len(message.encode("utf-8")) > 8192:
                raise RecordError("invalid_message")
        except UnicodeEncodeError:
            raise RecordError("invalid_message") from None
        return cls(uuid_text(data["id"]), uuid_text(data["incident_id"]),
                   identifier(data["service"]), utc_text(data["ts"]), data["severity"],
                   message, trace_identifier(data["trace_id"]), identifier(data["release"]))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class IncidentRecord:
    id: str
    scenario_id: str
    service: str
    impacted_services: tuple[str, ...]
    started_at: str
    ended_at: str
    status: str
    schema_version: int = SCHEMA_VERSION

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> IncidentRecord:
        validate_keys(data, set(cls.__dataclass_fields__))
        services = data["impacted_services"]
        if not isinstance(services, (list, tuple)) or not 1 <= len(services) <= 10:
            raise RecordError("invalid_impacted_services")
        services = tuple(identifier(item) for item in services)
        service = identifier(data["service"])
        if len(set(services)) != len(services) or service not in services:
            raise RecordError("invalid_impacted_services")
        start, end = utc_text(data["started_at"]), utc_text(data["ended_at"])
        if datetime.fromisoformat(end) <= datetime.fromisoformat(start):
            raise RecordError("invalid_time_window")
        if not isinstance(data["status"], str) or data["status"] not in {"open", "resolved"}:
            raise RecordError("invalid_status")
        return cls(uuid_text(data["id"]), uuid_text(data["scenario_id"]), service,
                   services, start, end, data["status"])


@dataclass(frozen=True, slots=True)
class DeploymentRecord:
    id: str
    service: str
    release: str
    deployed_at: str
    commit_sha: str
    schema_version: int = SCHEMA_VERSION

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeploymentRecord:
        validate_keys(data, set(cls.__dataclass_fields__))
        sha = data["commit_sha"]
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise RecordError("invalid_commit_sha")
        return cls(uuid_text(data["id"]), identifier(data["service"]),
                   identifier(data["release"]), utc_text(data["deployed_at"]), sha)
