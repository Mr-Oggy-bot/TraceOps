"""Bounded immutable evaluator artifacts, independent of runtime services."""
import hashlib
import json
import os
from pathlib import Path
from uuid import UUID
from app.ingestion.jsonl import canonical_json

MAX_ARTIFACT_BYTES = 8 * 1024 * 1024


def immutable_json(path, value):
    path = Path(path)
    encoded = canonical_json(value)
    if len(encoded) > MAX_ARTIFACT_BYTES:
        raise ValueError('evaluation_artifact_limit')
    if path.exists():
        if path.read_bytes() != encoded:
            raise ValueError('immutable_rescore_artifact_conflict')
        return hashlib.sha256(encoded).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.next')
    with temporary.open('wb') as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    # Windows does not support opening a directory for fsync. Files are still
    # flushed before atomic replacement; the evaluator container uses Linux.
    if os.name != 'nt':
        descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    return hashlib.sha256(encoded).hexdigest()


def save_reconciliations(directory, reconciliations):
    """Shard by canonical run; retain the 8 MiB ceiling on every file.

    The index is written last. A failed/interrupted copy can be replayed without
    rewriting completed shards or mistaking a partial archive for a full one.
    Source identities and private assignments stay in an ignored private dir.
    """
    directory = Path(directory)
    if not 1 <= len(reconciliations) <= 360:
        raise ValueError('reconciliation_run_limit')
    rows = []
    seen = set()
    # Validate the complete partition before writing any shards.
    for reconciliation in reconciliations:
        units = reconciliation['source_units']
        identities = {unit['investigation_id'] for unit in units}
        if len(identities) != 1:
            raise ValueError('invalid_reconciliation_identity')
        identity = str(UUID(next(iter(identities))))
        if identity in seen:
            raise ValueError('duplicate_reconciliation_run')
        seen.add(identity)
        included = [unit for unit in units if unit['included']]
        excluded = [unit for unit in units if not unit['included']]
        if (included != reconciliation['included'] or excluded != reconciliation['excluded']
                or reconciliation['missing_claims']
                or len({unit['claim_id'] for unit in units}) != len(units)):
            raise ValueError('invalid_reconciliation_partition')
        rows.append((identity, reconciliation))
    entries = []
    for identity, reconciliation in sorted(rows):
        filename = identity + '.json'
        sha256 = immutable_json(directory / 'runs' / filename, reconciliation)
        entries.append({'investigation_id': identity, 'file': 'runs/' + filename,
                        'sha256': sha256, 'source_count': len(reconciliation['source_units']),
                        'included_count': len(reconciliation['included']),
                        'excluded_count': len(reconciliation['excluded'])})
    index = {'schema_version': 2, 'runs': entries, 'run_count': len(entries),
             **{key: sum(row[key] for row in entries)
                for key in ('source_count', 'included_count', 'excluded_count')}}
    immutable_json(directory / 'index.json', index)
    return index
