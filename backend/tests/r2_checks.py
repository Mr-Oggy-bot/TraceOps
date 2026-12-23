"""Incident attribution through real ingestion, worker, API and both exports."""
from collections import Counter
import json
import random
import re
from unittest.mock import patch
from uuid import uuid4

import pytest

from tests.m3_checks import client, scope, reset_window, start, finish
from tests.m6_integrity_checks import pdf_groups
from tests.r1_checks import generate, ingest


def investigate(client, scope, incidents, rows, **filters):
    dataset = ingest(incidents, rows)
    options = dict(dataset_id=dataset, corpus_id=scope["corpus_id"], **filters)
    target = dict(scope, incident_id=incidents[0]["id"])
    run = finish(client, start(client, target, options=options))
    samples = {}
    for trace in run["traces"]:
        for item in trace["evidence_items"]:
            if item["source_type"] == "log":
                assert item["source"]["incident_id"] == target["incident_id"]
                assert item["evidence_id"] == dataset + ":" + item["source"]["id"]
                samples[item["evidence_id"]] = item["source"]
            if item["source_type"] == "aggregate":
                assert item["source"]["filters"]["incident_id"] == target["incident_id"]
                assert item["source"]["filters"]["service"] is None
                assert json.loads(item["excerpt"]) == item["source"]["counts"]
    report = run["report"]
    assert len(samples) <= 10 and not report["quality_flags"]["causal_support_verified"]
    for obs in report["observations"]:
        source = samples[obs["evidence_id"]]
        assert obs["service"] == source["service"] and obs["severity"] == source["severity"]
        assert source["message"].startswith(obs["quote"]) and obs["quote"] == obs["text"]
    return run


def reconcile(report, expected):
    levels = Counter(r["severity"] for r in expected)
    services = sorted({r["service"] for r in expected})
    groups = {}
    for r in expected:
        name = r["service"] if r["service"] in services[:10] else "Other services"
        groups.setdefault(name, Counter())[r["severity"]] += 1
    rows = report["service_counts"]
    assert len(rows) == len(groups)
    assert sum(r["total"] for r in rows) == len(expected)
    assert rows == [dict(service=k, total=sum(v.values()), **v)
                    for k, v in sorted(groups.items(), key=lambda kv: (kv[0]=="Other services", kv[0]))]
    assert report["summary"].startswith(f"{len(expected)} incident logs (")
    for level, n in levels.items():
        assert f"{level} {n}" in report["summary"]
        assert f"{level} {min(2,n)}/{n}" in str(report["unknowns"])


def test_unavailable_aggregate_records_requested_incident_scope(client, scope):
    from app.investigations import tools, workflow
    from app.worker import claim

    original = tools.execute
    def unavailable(name, *args):
        if name == "sql_incident_aggregation":
            raise RuntimeError("synthetic failure")
        return original(name, *args)

    response = start(client, scope)
    job = claim()
    assert str(job["id"]) == response.json()["investigation_id"]
    with patch.object(tools, "execute", unavailable):
        assert workflow.execute(job)
    run = client.get(response.json()["status_url"]).json()
    assert run["state"] == "PARTIAL" and "service_counts" not in run["report"]
    assert "totals unavailable" in str(run["report"]["unknowns"])
    traces = {t["tool_name"]: t for t in run["traces"]}
    failed = traces["sql_incident_aggregation"]
    assert failed["status"] == "FAILED" and traces["search_logs"]["status"] == "SUCCEEDED"
    assert failed["arguments"]["incident_id"] == scope["incident_id"]
    assert failed["arguments"]["service"] is None
    assert failed["args_digest"] == traces["search_logs"]["args_digest"]


def test_demo_population(client, scope):
    run = finish(client, start(client, scope))
    assert run["state"] == "DONE"
    assert run["report"]["summary"] == "12 incident logs (ERROR 6, INFO 6). 2 quotations."
    assert run["report"]["service_counts"] == [
        dict(service=name, total=6, ERROR=3, INFO=3) for name in ("checkout", "payment")]


def test_secondary_only_errors_and_exports(client, scope):
    inc, rows = generate(406, 400)
    inc["impacted_services"] = ["checkout", "payments"]
    for row in rows:
        if row["severity"] == "ERROR":
            row["service"] = "payments"
    outside = [dict(rows[0], id=str(uuid4()), service="payments", severity="CRITICAL",
                    ts="2026-01-18T01:00:00Z") for _ in range(50)]
    run = investigate(client, scope, [inc], rows + outside)
    report = run["report"]
    assert run["state"] == "DONE" and report["contradictions"]
    assert report["summary"] == "406 incident logs (ERROR 400, INFO 6). 2 quotations."
    reconcile(report, rows)
    assert {(r["service"], r["severity"]) for r in report["observations"]} == {
        ("checkout", "INFO"), ("payments", "ERROR")}
    assert "selective" in str(report["unknowns"])
    path = "/api/v1/investigations/" + run["id"] + "/export?format="
    md, pdf = (client.get(path + fmt) for fmt in ("markdown", "pdf"))
    assert md.status_code == pdf.status_code == 200
    groups = [json.loads(data) for _, data in re.findall(r"(?ms)^(\x60{3,})json\n(.*?)^\1$", md.text)]
    assert groups == pdf_groups(pdf.content)
    for field in ("summary", "service_counts", "observations"):
        assert next(g[field] for g in groups if field in g) == report[field]


@pytest.mark.parametrize("n", [99, 100, 101, 499, 500, 501, 2501])
def test_secondary_only_rare_critical_across_pages(client, scope, n):
    inc, rows = generate(n, 0)
    for i, row in enumerate(rows):
        row["service"] = f"svc{i % 13:02d}"
    # Last by event time, in a service beyond the ten named buckets.
    max(rows, key=lambda r: r["ts"]).update(service="z", severity="CRITICAL", message="failure")
    run = investigate(client, scope, [inc], rows)
    assert run["state"] == "DONE"
    reconcile(run["report"], rows)
    assert ("z", "CRITICAL") in {(o["service"], o["severity"]) for o in run["report"]["observations"]}


def test_interleaving_permutation_and_growth(client, scope):
    inc, rows = generate(101, 5, tied=True)
    other = dict(inc, id=str(uuid4()), scenario_id=str(uuid4()))
    for i, row in enumerate(rows):
        row["service"] = ("checkout", "payments", "gateway")[i % 3]
    foreign = [dict(row, id=str(uuid4()), incident_id=other["id"],
                    severity="CRITICAL", message="unrelated") for row in rows]
    def view(batch):
        run = investigate(client, scope, [inc, other], batch, release="r1")
        assert run["state"] == "DONE"
        report = run["report"]
        assert "unrelated" not in json.dumps(run["traces"])
        return (report["summary"], report["service_counts"],
                [(o["service"], o["text"], o["evidence_id"].split(":")[1])
                 for o in report["observations"]])
    first = view(rows)
    mixed = [r for pair in zip(rows, foreign) for r in pair]
    mixed.append(dict(rows[0], id=str(uuid4()), release="r2", severity="CRITICAL"))
    assert view(mixed) == first
    random.Random(123).shuffle(mixed)
    assert view(mixed) == first
    added = dict(rows[0], id=str(uuid4()), severity="WARNING", service="ledger")
    grown = view(mixed + [added])
    assert sum(r["total"] for r in first[1]) == 101
    assert sum(r["total"] for r in grown[1]) == 102


def test_ambiguous_missing_and_duplicate(client, scope):
    inc, rows = generate(2, 1)
    rows[0]["service"] = "payments"
    missing = dict(rows[0], id=str(uuid4()))
    del missing["incident_id"]
    invalid = dict(rows[0], id=str(uuid4()), trace_id="")
    conflict = dict(rows[0], service="other", message="conflicting duplicate")
    unknown = dict(rows[0], id=str(uuid4()), incident_id=str(uuid4()))
    run = investigate(client, scope, [inc], rows + [rows[0], missing, invalid, conflict, unknown])
    report = run["report"]
    assert run["state"] == "PARTIAL"
    assert report["input_completeness"] == {"accepted": 2, "duplicates": 1, "rejected": 4}
    reconcile(report, rows)
    assert "conflicting duplicate" not in json.dumps(run["traces"])
