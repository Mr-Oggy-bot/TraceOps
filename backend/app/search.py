"""Fixed SELECT-only tools. This module never requests writer credentials."""
from __future__ import annotations
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from app.db import engine
from app.schemas.records import utc_text, identifier
from app.security import safe_output


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    incident_id: UUID | None = None
    start: str
    end: str
    service: str | None = None
    release: str | None = None
    severity: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None = None
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0, le=10000)

    @field_validator("start", "end")
    @classmethod
    def timestamp(cls, value: str) -> str:
        return utc_text(value)

    @field_validator("service", "release")
    @classmethod
    def safe_identifier(cls, value: str | None) -> str | None:
        return identifier(value) if value is not None else None

    @model_validator(mode="after")
    def window(self):
        duration = datetime.fromisoformat(self.end) - datetime.fromisoformat(self.start)
        if not timedelta(0) < duration <= timedelta(days=7):
            raise ValueError("window_must_be_positive_and_at_most_seven_days")
        return self


LOG_WHERE = """l.dataset_id=:dataset_id AND d.status='READY' AND l.ts>=:start AND l.ts<:end
 AND (CAST(:service AS text) IS NULL OR l.service=:service)
 AND (CAST(:release AS text) IS NULL OR l.release=:release)
 AND (CAST(:severity AS text) IS NULL OR l.severity=:severity)"""


def run_tool(name: str, filters: Filters) -> list[dict]:
    args = filters.model_dump() | {"dataset_id": str(filters.dataset_id)}
    where = LOG_WHERE
    if filters.incident_id is not None:
        args["incident_id"] = str(filters.incident_id)
        # Identity comes from the incident FK. A shared trace never grants ownership.
        where += """ AND l.incident_id=:incident_id
          AND l.data->>'incident_id'=CAST(:owner AS text)
          AND length(trim(l.data->>'trace_id'))>0"""
        args["owner"] = args["incident_id"]
    if name == "representatives" and filters.incident_id is not None:
        # At most two rows per severity, independent of the public search page.
        # Tie-break on content before opaque trace/record identifiers.
        order = "l.ts,l.release,l.service,l.data->>'message',l.data->>'trace_id',l.id"
        sql = f"""SELECT data FROM (
            SELECT l.data, row_number() OVER w AS position, count(*) OVER
                (PARTITION BY l.severity) AS population
            FROM log_events l JOIN datasets d ON d.id=l.dataset_id WHERE {where}
            WINDOW w AS (PARTITION BY l.severity ORDER BY {order})
        ) ranked WHERE position=1 OR position=population"""
    elif name == "incident_counts" and filters.incident_id is not None:
        # One partition of the population. At most 11 buckets x 5 levels,
        # including explicitly owned services absent from incident metadata.
        sql = f"""WITH grouped AS (
            SELECT l.service, l.severity, count(*) AS n,
                   dense_rank() OVER (ORDER BY l.service) AS rank
            FROM log_events l JOIN datasets d ON d.id=l.dataset_id WHERE {where}
            GROUP BY l.service, l.severity
        )
        SELECT CASE WHEN rank <= 10 THEN service ELSE 'Other services' END AS service,
               severity, sum(n)::bigint AS count
        FROM grouped GROUP BY 1,2 ORDER BY min(rank),severity"""
    elif name == "logs":
        sql = f"SELECT l.data FROM log_events l JOIN datasets d ON d.id=l.dataset_id WHERE {where} ORDER BY l.ts,l.id LIMIT :limit OFFSET :offset"
    elif name == "aggregate":
        sql = f"SELECT l.severity,count(*) AS count FROM log_events l JOIN datasets d ON d.id=l.dataset_id WHERE {where} GROUP BY l.severity ORDER BY l.severity"
    elif name == "deployments":
        sql = """SELECT l.data FROM deployments l JOIN datasets d ON d.id=l.dataset_id WHERE l.dataset_id=:dataset_id
        AND d.status='READY' AND l.deployed_at>=:start AND l.deployed_at<:end
        AND (CAST(:service AS text) IS NULL OR l.service=:service)
        AND (CAST(:release AS text) IS NULL OR l.release=:release) ORDER BY l.deployed_at,l.id LIMIT :limit OFFSET :offset"""
    else:
        raise ValueError("tool_not_allowlisted")
    with engine("reader").connect() as c:
        rows = c.execute(text(sql), args).mappings().all()
    if name in {"aggregate", "incident_counts"}:
        return [dict(row) for row in rows]
    return [safe_output({"evidence_id": f"{filters.dataset_id}:{row['data']['id']}", **row["data"]}) for row in rows]
