"""Run sequentially in the isolated community test project, worker stopped."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import random
from uuid import uuid4

import pytest

from app.ingestion.service import accept, prepare
from app.investigations import providers, tools, verify
from app.worker import claim, supervise
from tests.m3_checks import client, scope, reset_window, start, upload
from tests.m6_integrity_checks import pdf_groups


def generate(n, errors, reverse=False, tied=False):
    incident = upload(17)["incidents"][0] | {"id": str(uuid4())}
    base = datetime.fromisoformat(incident["started_at"])
    rows = []
    for i in range(n):
        failed = i < errors if reverse else i >= n-errors
        stamp = base + timedelta(milliseconds=0 if tied else i)
        rows.append(dict(incident_id=incident["id"], service="checkout", ts=stamp.isoformat(),
                         trace_id=str(uuid4()), release="r1", schema_version=1,
                         severity="ERROR" if failed else "INFO",
                         message="payment declined" if failed else "checkout completed",
                         id=str(uuid4())))
    random.Random(11).shuffle(rows)
    return incident, rows


def ingest(incidents, rows):
    lines = "".join(json.dumps(r)+"\n" for r in rows)
    ack = accept(prepare(lines.encode(), incidents, []), str(uuid4()))
    job = claim()
    assert job and str(job["id"]) == ack["job_id"] and supervise(job)
    return str(job["dataset_id"])


@pytest.mark.parametrize("n,errors,reverse,tied", [
    (520,400,False,False), (520,400,True,False), (6,4,False,True),
    (5000,1,False,True), (501,0,False,False), (2,2,True,False)])
def test_full_population(scope,n,errors,reverse,tied):
    inc, rows = generate(n, errors, reverse, tied)
    if n == 6:
        for r in rows:
            r["id"] = ("ffffff" if r["severity"] == "ERROR" else "000000") + r["id"][6:]
    pin = dict(scope, investigation_id=str(uuid4()), incident_id=inc["id"],
               dataset_id=ingest([inc],rows), start=inc["started_at"], end=inc["ended_at"],
               service="checkout", release=None, provider_config=providers.settings("offline"))
    def investigate():
        tr = [tools.execute(name,pin,"why") for name in ("search_logs","sql_incident_aggregation")]
        ev = [r for t in tr for r in t["evidence_items"]]
        assert len(ev) <= 5
        draft = providers.offline("synthesize", {"evidence":providers.projection(ev[::-1],pin)})
        return verify.report(pin["investigation_id"],pin,draft,ev,tr)
    result = investigate()
    assert investigate() == result
    assert result["status"] == "DONE" and len(result["observations"]) == 2
    assert bool(result["contradictions"]) == (0 < errors < n)
    for level,count in [("ERROR",errors),("INFO",n-errors)]:
        if count:
            assert f"{level} {count}" in result["summary"]
            assert level in {o["severity"] for o in result["observations"]}


def test_overlapping_incidents_concurrent_admission_and_exports(client,scope):
    first, rows = generate(6,3,tied=True)
    second = first | dict(id=str(uuid4()),scenario_id=str(uuid4()))
    empty = first | dict(id=str(uuid4()),scenario_id=str(uuid4()))
    owners = [first,second,empty]
    for r in rows[1::2]:
        r.update(incident_id=second["id"],message="other unrelated failure")
    rows[0].update(trace_id=rows[1]["trace_id"], message="x"*101+" rolled back")
    missing = rows[0] | dict(id=str(uuid4()))
    del missing["trace_id"]
    dataset = ingest(owners,rows+[missing])
    with ThreadPoolExecutor(3) as pool:
        requests = list(pool.map(lambda i:start(client, dict(scope, dataset_id=dataset,
                                                           incident_id=i["id"])), owners))
    assert all(r.status_code == 202 for r in requests)
    for _ in owners:
        assert supervise(claim())
    for incident, response in zip(owners, requests):
        path = response.json()["status_url"]
        run = client.get(path).json()
        assert run["state"] == "PARTIAL" and run["report"]["input_completeness"]["rejected"] == 1
        assert bool(run["report"]["observations"]) == (incident != empty)
        for t in run["traces"]:
            for e in t["evidence_items"]:
                if e["source_type"] == "log":
                    assert e["source"]["incident_id"] == incident["id"]
        foreign = next(r for r in rows if r["incident_id"] != incident["id"])
        assert client.get(path+"/evidence/"+dataset+":"+foreign["id"]).status_code == 404
        md = client.get(path+"/export?format=markdown")
        pdf = client.get(path+"/export?format=pdf")
        assert md.status_code == pdf.status_code == 200
        for body in (md.text, json.dumps(pdf_groups(pdf.content))):
            assert foreign["id"] not in body
            if incident != second:
                assert "other unrelated failure" not in body


def test_default_lease_takeover_mid_synthesis(client,scope):
    import time
    from unittest.mock import patch
    from sqlalchemy import text
    from app.db import engine
    from app.investigations import store, workflow

    response = start(client,scope)
    original = claim()
    assert 34 < (original["lease_until"]-original["execution_started_at"]).total_seconds() <= 35
    adapter = providers.offline
    def interrupt(stage,payload):
        if stage == "synthesize":
            raise SystemExit
        return adapter(stage,payload)
    with patch.object(providers,"offline",interrupt), pytest.raises(SystemExit):
        workflow.execute(original)
    assert claim() is None
    deadline = time.monotonic()+45
    while time.monotonic() < deadline:
        replacement = claim()
        if replacement:
            break
        time.sleep(.5)
    assert replacement["generation"] == 2
    with pytest.raises(RuntimeError,match="stale"):
        store.finalize(original,{"status":"FAILED"})
    assert supervise(replacement)
    result = client.get(response.json()["status_url"]).json()
    assert result["state"] == "DONE" and len(result["traces"]) == 4
    with engine("reader").connect() as c:
        assert c.execute(text("SELECT count(*) FROM investigation_events WHERE investigation_id=:id AND data->>'type'='terminal'"), {"id":original["id"]}).scalar()==1


def test_retry_exhaustion_is_explicit(client,scope):
    from tests.m5_remediation_checks import takeover
    from app.db import engine
    from sqlalchemy import text
    response = start(client,scope)
    third = takeover(takeover(claim()))
    with engine("admin").begin() as connection:
        connection.execute(text("UPDATE jobs SET lease_until=now()-interval '1 second' WHERE id=:id"),{"id":third["id"]})
    assert claim() is None
    result = client.get(response.json()["status_url"]).json()
    assert result["state"] == "FAILED" and result["report"]["error"] == "attempt_limit"
