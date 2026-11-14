"""Import deterministic runtime facts only; evaluator ground truth is never read."""
import argparse
import json
import hashlib
from uuid import NAMESPACE_URL, uuid5
from app.fixtures import generate
from app.ingestion.service import accept, prepare
from app.ingestion.jsonl import canonical_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=17)
    args = parser.parse_args()
    runtime = generate(seed=args.seed).runtime
    rows = lambda name: [json.loads(line) for line in runtime[name].splitlines()]
    payload = prepare(runtime["logs.jsonl"], rows("incidents.jsonl"), rows("deployments.jsonl"))
    key = str(uuid5(NAMESPACE_URL, f"traceops/seed/{args.seed}/v1"))
    legacy = hashlib.sha256(canonical_json({k:v for k,v in payload.items() if k!='redaction_version'})).hexdigest()
    print(json.dumps(accept(payload, key, legacy_hash=legacy)))


if __name__ == "__main__":
    main()
