"""Selection uses only immutable incident records and their scoped aggregate."""
from datetime import datetime

from app.ingestion.jsonl import canonical_json

LEVELS = ('CRITICAL', 'ERROR', 'WARNING', 'INFO', 'DEBUG')


def attributable(row, scope):
    if 'incident_id' not in scope:  # Unscoped legacy verification fixtures.
        return True
    source = row['source']
    if not scope['incident_id']:
        return False
    if row['source_type'] == 'aggregate':
        filters = source.get('filters', {})
        return (filters.get('incident_id') == scope['incident_id']
                and filters.get('service') is None and filters.get('severity') is None
                and all(filters.get(k) == scope[k] for k in ('dataset_id','start','end','release'))
                and source.get('query_version') == 'aggregate-v3'
                and canonical_json(source.get('counts')).decode() == row['excerpt'])
    if row['source_type'] != 'log':
        return True  # Shared deployment and document context.
    return (bool(scope['incident_id']) and source.get('incident_id') == scope['incident_id']
            and isinstance(source.get('trace_id'), str) and bool(source['trace_id'].strip())
            and bool(source.get('service'))
            and (scope['release'] is None or source.get('release') == scope['release'])
            and source.get('message') == row['excerpt']
            and row['evidence_id'] == scope['dataset_id'] + ':' + source.get('id', '')
            and datetime.fromisoformat(scope['start']) <= datetime.fromisoformat(source['ts'])
            < datetime.fromisoformat(scope['end']))


def chronological(row):
    src = row['source']
    return (datetime.fromisoformat(src['ts']), src['release'], src.get('service', ''), src['message'],
            src['trace_id'], row['evidence_id'])


def excerpt(message):
    # Each observation carries two identical strings. Reserve the remaining
    # bytes for IDs and hypotheses inside the 1000-byte offline response.
    result = ''
    for char in message[:100]:
        if len(canonical_json(result + char)) > 102:
            break
        result += char
    return result


def projection(evidence, scope):
    logs = [row for row in evidence if row['source_type'] == 'log' and attributable(row, scope)]
    if not logs:
        return []
    by_level = {level: sorted((r for r in logs if r['source']['severity'] == level),
                              key=chronological) for level in LEVELS}
    first = next(rows[0] for rows in by_level.values() if rows)
    # Contrast with informational records when possible. Severity is not outcome.
    second = next((by_level[k][-1] for k in ('INFO', 'DEBUG', 'WARNING', 'ERROR', 'CRITICAL')
                   if by_level[k] and k != first['source']['severity']), None)
    chosen = [first]
    if len(logs) > 1:
        chosen.append(second or max(logs, key=chronological))
    return [dict(evidence_id=row['evidence_id'], source_type='log', excerpt=excerpt(row['excerpt']))
            for row in sorted(chosen, key=chronological)]
