"""Deterministic synthetic fixtures; evaluator labels are returned separately."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.ingestion.jsonl import canonical_json, parse_logs
from app.schemas.records import DeploymentRecord, IncidentRecord

GENERATOR_VERSION = "foundation-v1"
FAMILIES = (
    "deployment_regression", "db_connection_exhaustion", "timeout_cascade",
    "malformed_configuration", "third_party_api_failure",
)
MESSAGES = {
    "deployment_regression": ("handler failure in new checkout path", "unexpected checkout handler exception"),
    "db_connection_exhaustion": ("connection pool exhausted; waiters=24", "database acquisition deadline exceeded"),
    "timeout_cascade": ("checkout deadline exceeded waiting for payment", "payment upstream timeout propagated to checkout"),
    "malformed_configuration": ("payment endpoint configuration rejected", "configuration validation failed for endpoint"),
    "third_party_api_failure": ("payment provider returned HTTP 503", "external payment gateway unavailable"),
}


def stable_id(seed: int, split: str, position: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"traceops/{GENERATOR_VERSION}/{seed}/{split}/{position}"))


@dataclass(frozen=True)
class FixtureBundle:
    runtime: dict[str, bytes]
    evaluator: bytes


def generate(seed: int = 17, split: str = "tuning", cases_per_family: int = 1) -> FixtureBundle:
    if split not in {"tuning", "heldout"}:
        raise ValueError("split must be tuning or heldout")
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError("seed must be an integer in [0, 2**31)")
    if type(cases_per_family) is not int or not 1 <= cases_per_family <= 10:
        raise ValueError("cases_per_family must be an integer in [1, 10]")
    incidents: list[dict[str, Any]] = []
    deployments: list[dict[str, Any]] = []
    logs: list[dict[str, Any]] = []
    labels: list[dict[str, Any]] = []
    origin = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=seed % 180)
    stamp = lambda value: value.isoformat().replace("+00:00", "Z")
    for case in range(cases_per_family * len(FAMILIES)):
        family = FAMILIES[case % len(FAMILIES)]
        identity = lambda name: stable_id(seed, split, f"{case}/{name}")
        start = origin + timedelta(hours=case)
        release = "r17" if case == 0 and split == "tuning" else f"r{10 + (case + seed) % 30}"
        incident = {
            "id": identity("incident"), "scenario_id": identity("scenario"),
            "service": "checkout", "impacted_services": ["checkout", "payment"],
            "started_at": stamp(start), "ended_at": stamp(start + timedelta(minutes=20)),
            "status": "resolved", "schema_version": 1,
        }
        IncidentRecord.from_dict(incident)
        incidents.append(incident)
        deployment = {
            "id": identity("deployment"), "service": "checkout", "release": release,
            "deployed_at": stamp(start - timedelta(minutes=2)),
            "commit_sha": hashlib.sha1(identity("commit").encode()).hexdigest(), "schema_version": 1,
        }
        DeploymentRecord.from_dict(deployment)
        deployments.append(deployment)
        supporting_ids = []
        for event in range(12):
            failure = 3 <= event < 9
            service = "payment" if event % 2 else "checkout"
            message = MESSAGES[family][split == "heldout"] if failure else "checkout request completed successfully"
            record = {
                "id": identity(f"log/{event}"), "incident_id": incident["id"],
                "service": service, "ts": stamp(start + timedelta(seconds=event * 30)),
                "severity": "ERROR" if failure else "INFO", "message": message,
                "trace_id": identity(f"trace/{event // 2}"), "release": release,
                "schema_version": 1,
            }
            logs.append(record)
            if failure:
                supporting_ids.append(record["id"])
        labels.append({"incident_id": incident["id"], "cause": family,
                       "supporting_log_ids": supporting_ids, "split": split})
    encode_lines = lambda rows: b"".join(canonical_json(row) + b"\n" for row in rows)
    runtime = {"incidents.jsonl": encode_lines(incidents),
               "deployments.jsonl": encode_lines(deployments), "logs.jsonl": encode_lines(logs)}
    parsed = parse_logs(runtime["logs.jsonl"])
    if parsed.rejections or len(parsed.records) != len(logs):
        raise ValueError("generator produced invalid records")
    manifest = {
        "schema_version": 1, "generator_version": GENERATOR_VERSION,
        "seed": seed, "split": split, "synthetic_only": True,
        "counts": {"incidents": len(incidents), "deployments": len(deployments), "logs": len(logs)},
        "sha256": {name: hashlib.sha256(body).hexdigest() for name, body in runtime.items()},
    }
    manifest["dataset_version"] = hashlib.sha256(canonical_json(manifest)).hexdigest()
    runtime["manifest.json"] = canonical_json(manifest) + b"\n"
    evaluator = canonical_json({"dataset_version": manifest["dataset_version"], "labels": labels}) + b"\n"
    return FixtureBundle(runtime, evaluator)


def write_bundle(bundle: FixtureBundle, runtime_dir: Path, labels_dir: Path) -> None:
    runtime_dir, labels_dir = runtime_dir.resolve(), labels_dir.resolve()
    if runtime_dir == labels_dir or runtime_dir in labels_dir.parents or labels_dir in runtime_dir.parents:
        raise ValueError("runtime and evaluator directories must be disjoint")
    # Exclusive directory creation prevents silently replacing a published fixture.
    # The manifest is written last; interrupted output without it is unpublished.
    if runtime_dir.exists() or labels_dir.exists():
        raise FileExistsError("output directories must not already exist")
    runtime_dir.mkdir(parents=True)
    labels_dir.mkdir(parents=True)
    for name, body in bundle.runtime.items():
        if name != "manifest.json":
            (runtime_dir / name).write_bytes(body)
    (labels_dir / "ground_truth.json").write_bytes(bundle.evaluator)
    (runtime_dir / "manifest.json").write_bytes(bundle.runtime["manifest.json"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--split", choices=("tuning", "heldout"), default="tuning")
    parser.add_argument("--cases-per-family", type=int, default=1)
    parser.add_argument("--runtime-dir", type=Path, required=True)
    parser.add_argument("--labels-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        bundle = generate(args.seed, args.split, args.cases_per_family)
        write_bundle(bundle, args.runtime_dir, args.labels_dir)
    except (ValueError, OSError) as error:
        parser.exit(1, f"fixture generation failed ({type(error).__name__}); check arguments and output paths\n")
    print(json.dumps({"event": "fixture_generated", "seed": args.seed, "split": args.split,
                      "counts": json.loads(bundle.runtime["manifest.json"])["counts"]}))


if __name__ == "__main__":
    main()
