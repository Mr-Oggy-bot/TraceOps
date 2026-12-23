"""Drive the same API used by the UI, with two synthetic incident windows."""
import hashlib
import json
from pathlib import Path
import sys
import time
from urllib.parse import quote
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.fixtures import generate


def key(name):
    return str(uuid5(NAMESPACE_URL, "traceops/community/v1/" + name))


def inputs():
    facts = generate(seed=17).runtime
    incidents = [json.loads(line) for line in facts["incidents.jsonl"].splitlines()[:2]]
    deployments = [json.loads(line) for line in facts["deployments.jsonl"].splitlines()[:2]]
    # Only the first incident has log coverage. Preserve both deployments.
    logs = [line for line in facts["logs.jsonl"].decode().splitlines()
            if json.loads(line)["incident_id"] == incidents[0]["id"]]
    runbook = {
        "id": key("runbook"), "service": "checkout", "version": "v1",
        "kind": "runbook", "title": "Checkout triage",
        "available_at": "2026-01-01T00:00:00Z",
        "text": "Compare checkout errors with successful requests and deployment times. "
                "Check log coverage before attributing a failure to a release.",
    }
    return {"incidents": incidents, "deployments": deployments,
            "jsonl": "\n".join(logs) + "\n"}, {"documents": [runbook]}


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise SystemExit("Unexpected API redirect")


def investigate(url, secret, output):
    http = build_opener(ProxyHandler({}), LocalOnly())
    headers = {"Content-Type": "application/json"}

    def request(path, body=None, name=None, method=None):
        extra = {"Idempotency-Key": key(name)} if name else {}
        data = json.dumps(body).encode() if body is not None else None
        req = Request(url + path, data=data, headers=headers | extra, method=method)
        with http.open(req, timeout=15) as response:
            return response.read()

    def poll(path, terminal):
        for _ in range(120):
            result = json.loads(request(path))
            if result["state"] in terminal:
                return result
            if result["state"] in {"FAILED", "EXPIRED", "PARTIAL", "INCONCLUSIVE", "DONE"}:
                raise SystemExit(f"{path} ended in {result['state']}. Inspect the job before retrying.")
            time.sleep(1)
        raise SystemExit(f"Timed out waiting for {path}. Check the worker.")

    def ingest(kind, body):
        job = json.loads(request("/ingest/" + kind, body, kind))
        return poll("/jobs/" + job["job_id"], {"SUCCEEDED"})

    headers["X-Bootstrap-Secret"] = secret
    token = json.loads(request("/session", method="POST"))["access_token"]
    del headers["X-Bootstrap-Secret"]
    headers["Authorization"] = "Bearer " + token
    try:
        logs, docs = inputs()
        dataset = ingest("logs", logs)["dataset_id"]
        corpus = ingest("docs", docs)["summary"]["corpus_id"]
        for incident, expected in zip(logs["incidents"], ("DONE", "INCONCLUSIVE"), strict=True):
            body = {
                "incident_id": incident["id"],
                "question": "What evidence explains the checkout incident, and what remains uncertain?",
                "options": {"dataset_id": dataset, "corpus_id": corpus, "provider": "offline"},
            }
            accepted = json.loads(request("/investigations", body, "r2/" + incident["id"]))
            path = "/investigations/" + accepted["investigation_id"]
            run = poll(path, {expected})
            report = run["report"]
            if (report["status"] != expected or report["mode"] != "offline_test_adapter"
                    or report["quality_flags"]["causal_support_verified"]
                    or bool(report["observations"]) != (expected == "DONE")):
                raise SystemExit("Unexpected support or provider state")
            expected_counts = ([{"service": name, "total": 6, "ERROR": 3, "INFO": 3}
                                for name in ("checkout", "payment")] if expected == "DONE" else [])
            if report.get("service_counts") != expected_counts:
                raise SystemExit("Incident population differs from the demo inputs")
            for claim in report["observations"]:
                ref = claim["evidence_id"]
                source = json.loads(request(path + "/evidence/" + quote(ref, safe="")))
                excerpt = source["excerpt"]
                if (source["evidence_id"] != ref or source["dataset_id"] != dataset
                        or source["corpus_id"] != corpus or claim["text"] != claim["quote"]
                        or not claim["quote"] or claim["quote"] not in excerpt
                        or hashlib.sha256(excerpt.encode()).hexdigest() != source["excerpt_sha256"]):
                    raise SystemExit("Citation verification failed")
            export = request(path + "/export?format=markdown")
            (output / f"{expected.lower()}.md").write_bytes(export)
            print(incident["started_at"], run["state"], report["summary"])
            print("Verified citations:", len(report["observations"]), "|", path)
    finally:
        request("/session", method="DELETE")
