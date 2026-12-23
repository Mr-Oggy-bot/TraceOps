"""Build from immutable public artifacts. Pin changes require explicit fixture review."""
import hashlib
import json
import re
import sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'scripts'))
from scenario import inputs

PINS = {
    'done': '9cd51bdb3194da152a5eb68fe641ab3df400ddd050a2fb67f82fe2c1cdce5c1c',
    'inconclusive': '29e75ba083332db41eb0e4b17a915a5aebc515e37526f79bae45f9ba6c0a3819'
}


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def decode(value):
    if isinstance(value, list):
        return [decode(v) for v in value]
    if isinstance(value, dict):
        return {k: decode(v) for k, v in value.items()}
    if isinstance(value, str):
        return re.sub(r'\\\\|\\u\{([0-9a-fA-F]+)\}',
                      lambda m: chr(int(m[1], 16)) if m[1] else '\\', value)
    return value


def read(name):
    raw = (ROOT.parent / 'docs/examples' / (name + '.md')).read_bytes()
    check(hashlib.sha256(raw).hexdigest() == PINS[name], 'Unreviewed export ' + name)
    blocks = [decode(json.loads(b)) for b in re.findall(
        r'```json\n(.*?)\n```', raw.decode(), re.S)]
    return raw, {k: v for b in blocks[:11] for k, v in b.items()}, blocks[11:]


def validate(index, report, evidence, batch):
    incident = batch['incidents'][index]
    dep = batch['deployments'][index]
    check(report['display_encoding'] == 'traceops-literal-v2' and
          report['terminal_status'] == list(PINS)[index].upper(), 'Wrong report')
    refs = {e['evidence_id']: e for e in evidence}
    check(len(refs) == len(evidence), 'Duplicate evidence')
    for e in evidence:
        check(e['dataset_id'] == report['dataset_id'] and e['corpus_id'] == report['corpus_id']
              and not e['read_projection_changed'], 'Projection or dataset mismatch')
        digest = hashlib.sha256(e['excerpt'].encode()).hexdigest()
        check(digest == e['projected_excerpt_sha256'] == e['excerpt_sha256']
              == e['sanitized_excerpt_sha256'], 'Digest mismatch')
    agg, = [e for e in evidence if e['source_type'] == 'aggregate']
    filters = agg['source']['filters']
    check(filters['incident_id'] == incident['id'], 'Mixed incidents')
    logs = [log for log in map(json.loads, batch['jsonl'].splitlines())
            if log['incident_id'] == incident['id'] and filters['start'] <= log['ts'] < filters['end']]
    check(len({l['id'] for l in logs}) == len(logs), 'Duplicate log')
    counts = Counter((l['service'], l['severity']) for l in logs)
    groups = report['service_counts']
    check(sum(g['total'] for g in groups) == len(logs) == (12, 0)[index], 'Service totals')
    check({(g['service'], s): g[s] for g in groups for s in ('ERROR', 'INFO')} == counts
          and all(g['ERROR'] + g['INFO'] == g['total'] for g in groups), 'Severity totals')
    check(agg['source']['counts'] == json.loads(agg['excerpt']) ==
          [dict(service=k[0], severity=k[1], count=v) for k, v in sorted(counts.items())],
          'Aggregate disagreement')
    check(report['summary'] == ('12 incident logs (ERROR 6, INFO 6). 2 quotations.',
                                '0 incident logs (none). 0 quotations.')[index], 'Summary')
    for e in evidence:
        source = e['source']
        if e['source_type'] == 'log':
            log, = [l for l in logs if l['id'] == source['id']]
            check(all(log[k] == v for k, v in source.items() if k != 'evidence_id')
                  and log['message'] == e['excerpt'] and
                  e['evidence_id'] == report['dataset_id'] + ':' + log['id'], 'Log mismatch')
        elif e['source_type'] == 'deployment':
            check(all(json.loads(e["excerpt"])[k] == v for k, v in dep.items()), 'Deployment mismatch')
    obs = report['observations']
    check(len(obs) == (2, 0)[index], 'Quotation count')
    for o in obs:
        rec = refs.get(o['evidence_id'])
        check(rec and rec['source_type'] == 'log' and o['quote'] == o['text'] == rec['excerpt']
              and all(o[k] == rec['source'][k] for k in ('service', 'severity')), 'Quotation mismatch')
    for event in report['timeline']:
        check(event['evidence_id'] in refs, 'Timeline reference')
    for item in [report['primary_hypothesis'], *report['alternative_hypotheses'], *report['contradictions']]:
        if item:
            check(all(k in refs for k in item['evidence_ids']), 'Missing reference')
    return dict(incident=incident, deployment=dep, logs=logs, report=report, evidence=evidence, window=filters)


if __name__ == '__main__':
    batch, _ = inputs()
    results = []
    (ROOT / 'public').mkdir(exist_ok=True)
    for i, name in enumerate(PINS):
        raw, report, evidence = read(name)
        results.append(validate(i, report, evidence, batch))
        (ROOT / 'public' / (name + '.md')).write_bytes(raw)
    (ROOT / 'data.json').write_text(json.dumps(results), encoding='utf8')

    (ROOT / "public/preview.png").write_bytes((ROOT / "preview.png").read_bytes())
    notices = []
    for package in ("react", "react-dom", "scheduler", "lucide-react"):
        notices.append(package + "\n" + (ROOT / "node_modules" / package / "LICENSE").read_text(encoding="utf8"))
    (ROOT / "public/licenses.txt").write_text("\n".join(notices), encoding="utf8")
