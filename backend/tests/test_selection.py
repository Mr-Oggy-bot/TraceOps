"""Domain and rendering regressions. PostgreSQL cases live in r1_checks."""
from copy import deepcopy
from uuid import uuid4

import pytest

from app.ingestion.jsonl import canonical_json
from app.investigations import exports, providers, selection, verify
from tests.test_exports import fixture


@pytest.mark.parametrize("message", [
    "a"*59, "a"*60, "a"*61, "a"*99, "a"*100, "a"*101,
    "payment captured and confirmed for the customer " + "."*20 + " then rolled back: FAILED",
    "café\n後で取消\n" + "😃"*500, "x"*8192, "\t"*90 + "end",
])
def test_full_source_and_explicit_shortening(message):
    run, rows = fixture(text=message)
    scope = run["versions"] | {"provider_config": providers.settings("offline")}
    src = rows[0]
    src["source"].update(release="r1", trace_id="t")
    second = deepcopy(src)
    second["evidence_id"] = scope["dataset_id"] + ":" + str(uuid4())
    second["source"]["severity"] = "INFO"
    proj = selection.projection([second, src], scope)
    draft = providers.offline("synthesize", {"evidence": proj})
    assert len(canonical_json(draft)) <= 1000
    report = verify.report(run["id"], scope, draft, [src, second], [])
    run["report"] = report
    doc = exports.project(run, [src, second])
    for obs in doc["report"]["observations"]:
        assert obs["quote"] == obs["text"] == selection.excerpt(message)
        assert message.startswith(obs["quote"])
        assert obs["truncated"] == (obs["quote"] != message)
    assert doc["evidence"][0]["source"]["message"] == message
    assert b'"truncated"' in exports.markdown(doc)
    assert exports.pdf(doc).startswith(b"%PDF-")


def test_missing_and_conflicting_attribution_is_not_verified():
    run, rows = fixture()
    row = rows[0]
    snapshot = run["versions"] | dict(incident_id=str(uuid4()), service="checkout",
        start="2026-11-01T00:00:00Z", end="2026-11-01T01:00:00Z", release=None,
        provider_config=providers.settings("offline"))
    row["source"]["id"] = row["evidence_id"].split(":")[1]
    for owner, trace in [(None,"trace"), (str(uuid4()),"shared"), (snapshot["incident_id"],"")]:
        row["source"].update(incident_id=owner, trace_id=trace)
        assert not selection.projection(rows,snapshot)
        report = verify.report(run["id"], snapshot, {}, rows, [])
        assert not report["evidence_ids"] and report["status"] == "PARTIAL"
        assert "Incomplete log coverage" in str(report["unknowns"])
