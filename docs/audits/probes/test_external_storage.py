"""Verify that the already-demonstrated size bypass is reachable over HTTP."""
import os
import json
import httpx
from uuid import uuid4
from sqlalchemy import text
from app.db import engine
from app.worker import claim, publish
from tests.integration.test_runtime import upload


def test_api_accepts_another_input_after_logical_budget_exceeded():
    with engine("admin").begin() as c:
        c.execute(text("UPDATE sessions SET expires_at=now()-interval '1 second'"))
        c.execute(text("UPDATE rate_limits SET started_at=now()-interval '2 minutes'"))
    value = upload(121)
    with httpx.Client(base_url=os.environ["API_URL"], timeout=15) as c:
        response = c.post("/api/v1/session", headers={"X-Bootstrap-Secret":os.environ["BOOTSTRAP_SECRET"]})
        assert response.status_code == 200
        c.headers["Authorization"] = "Bearer " + response.json()["access_token"]
        with engine("admin").connect() as db:
            logical = db.execute(text("SELECT sum(octet_length(payload::text)) FROM jobs")).scalar()
        assert logical > 67108864
        response = c.post("/api/v1/ingest/logs",json=value,headers={"Idempotency-Key":str(uuid4())})
        assert response.status_code == 202
        assert publish(claim())
        print(json.dumps({"probe":"DEFECT_external_storage", "already_retained_json_bytes":logical,"http":202,"publication":True}))
