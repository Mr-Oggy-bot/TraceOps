"""Bounded JSONL parsing only: this module does not persist or accept jobs."""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json

from app.schemas.records import LogRecord, RecordError
from app.security import REDACTION_VERSION, redact

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_LINE_BYTES = 64 * 1024
MAX_ROWS = 10_000


def canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


@dataclass(frozen=True, slots=True)
class Rejection:
    line: int
    code: str


@dataclass(frozen=True, slots=True)
class ParsedLogs:
    records: tuple[LogRecord, ...]
    rejections: tuple[Rejection, ...]
    duplicate_lines: tuple[int, ...]
    canonical_hash: str


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise RecordError("duplicate_json_key")
        result[key] = value
    return result


def parse_logs(payload: bytes) -> ParsedLogs:
    if len(payload) > MAX_UPLOAD_BYTES:
        raise RecordError("upload_too_large")
    lines = payload.splitlines()
    if not lines:
        raise RecordError("empty_upload")
    if len(lines) > MAX_ROWS:
        raise RecordError("too_many_rows")
    accepted: dict[str, LogRecord] = {}
    rejections: list[Rejection] = []
    duplicates: list[int] = []
    for number, line in enumerate(lines, 1):
        try:
            if len(line) > MAX_LINE_BYTES:
                raise RecordError("line_too_large")
            data = json.loads(line.decode("utf-8"), object_pairs_hook=_object,
                              parse_constant=lambda _: (_ for _ in ()).throw(RecordError("invalid_json")))
            if not isinstance(data, dict):
                raise RecordError("record_must_be_object")
            record = LogRecord.from_dict(data)
            record = replace(record, message=redact(record.message))
            previous = accepted.get(record.id)
            if previous is not None:
                if previous != record:
                    raise RecordError("source_id_conflict")
                duplicates.append(number)
                continue
            accepted[record.id] = record
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            rejections.append(Rejection(number, "invalid_json"))
        except (TypeError, RecordError) as error:
            code = str(error) if isinstance(error, RecordError) else "invalid_field_type"
            rejections.append(Rejection(number, code))
        except ValueError:
            # Includes Python's integer conversion digit limit; never echo input.
            rejections.append(Rejection(number, "invalid_json"))
    records = tuple(accepted.values())
    digest = hashlib.sha256(canonical_json({
        "redaction_version": REDACTION_VERSION,
        "records": [record.to_dict() for record in records],
        "rejections": [(item.line, item.code) for item in rejections],
        "duplicates": duplicates,
    })).hexdigest()
    return ParsedLogs(records, tuple(rejections), tuple(duplicates), digest)
