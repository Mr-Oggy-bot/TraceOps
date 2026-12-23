"""Authenticated export integrity. Run in an isolated M6 project with worker stopped."""
from copy import deepcopy
from hashlib import sha256
import json
import re
from urllib.parse import quote
from uuid import uuid4

import fitz
import pytest
from sqlalchemy import text

from app.db import engine
from app.investigations import exports, store
from tests import m3_checks, m6_second_checks
from tests.test_exports import fixture

client = m3_checks.client
scope = m3_checks.scope
reset_window = m3_checks.reset_window


def fingerprint(identity):
    with engine('reader').connect() as connection:
        records = connection.execute(text('''
            SELECT i.snapshot::text, i.report::text, e.evidence_id, e.data::text
            FROM investigations i LEFT JOIN investigation_evidence e ON e.investigation_id=i.id
            WHERE i.id=:id ORDER BY e.evidence_id
        '''), {'id': identity})
        return sha256(json.dumps([list(row) for row in records]).encode()).hexdigest()


def pdf_groups(content):
    # Read painted data glyphs only. Extracted prose can infer or drop spaces.
    lines = []
    with fitz.open(stream=content, filetype='pdf') as pdf:
        for page in pdf:
            rows = {}
            for span in page.get_texttrace():
                if abs(span['size'] - 8) > 0.01:
                    continue
                for code, glyph, (x, y), _ in span['chars']:
                    if y < 800:
                        assert glyph > 0
                        rows.setdefault(round(y, 2), []).append((x, chr(code)))
            for _, chars in sorted(rows.items()):
                chars.sort()
                line = ''.join(c for _, c in chars)
                if chars[0][0] < 47:
                    assert line.startswith('+')
                    lines[-1] += line[1:]
                else:
                    lines.append(line)
    remaining = '\n'.join(lines).strip()
    groups = []
    while remaining:
        obj, end = json.JSONDecoder().raw_decode(remaining)
        groups.append(obj)
        remaining = remaining[end:].lstrip()
    return groups


def publish(client, job, report, rows, error=None):
    identity = job['id']
    url = f'/api/v1/investigations/{identity}'
    if rows:
        store.tool_result(job, dict(tool_name='search_logs', status='SUCCEEDED', elapsed_ms=1,
                                    evidence_items=rows, errors=[], args_digest='a' * 64))
    assert store.finalize(job, report)
    before = fingerprint(identity)
    responses = [client.get(url + '/export', params={'format': fmt}) for fmt in ('markdown', 'pdf')]
    assert fingerprint(identity) == before
    for response in responses:
        assert response.headers['cache-control'] == 'no-store'
        assert response.headers['x-content-type-options'] == 'nosniff'
        assert response.headers['x-correlation-id']
        if error:
            assert response.status_code == 409
            assert response.json() == {'error': error}
            assert len(response.content) < 100 and 'content-disposition' not in response.headers
        else:
            assert response.status_code == 200
    if error:
        return
    md, pdf = responses
    groups = [json.loads(data) for _, data in re.findall(r'(?ms)^(\x60{3,})json\n(.*?)^\1$', md.text)]
    assert groups == pdf_groups(pdf.content)
    assert groups[0]['terminal_status'] == report['status']
    sources = [g for g in groups if 'excerpt' in g]
    assert [g['evidence_id'] for g in sources] == report.get('evidence_ids', [])
    expected = {r['evidence_id']: r for r in rows}
    assert len(expected) == len(sources)
    for source in sources:
        ref = source['evidence_id']
        resolved = client.get(url + '/evidence/' + quote(ref, safe=''))
        assert resolved.status_code == 200
        for field in ('evidence_id', 'excerpt', 'excerpt_sha256', 'dataset_id', 'corpus_id'):
            assert resolved.json()[field] == source[field] == expected[ref][field]
        assert source['source'].get('evidence_id', ref) == ref
    for section in ('timeline', 'observations', 'primary_hypothesis', 'alternative_hypotheses', 'contradictions'):
        if section in report:
            assert next(g[section] for g in groups if section in g) == report[section]
    for obs in report.get('observations', []):
        assert obs['text'] == obs['quote'] and obs['quote'] in expected[obs['evidence_id']]['excerpt']
    assert fingerprint(identity) == before
    return groups


@pytest.mark.parametrize('mode', ['canonical', 'uppercase', 'collision', 'multiple', 'path',
                                  'unrecognized', 'foreign-dataset', 'foreign-aggregate'])
def test_public_references(client, scope, mode):
    job, report, rows = m6_second_checks.sample(client, scope)
    dataset = scope['dataset_id']
    key = dataset + ':abcdefab-1111-4111-8111-110011001100'
    ref = {'uppercase': key.upper(), 'collision': key.upper(), 'path': 'doc:invalid/segment',
           'unrecognized': 'arbitrary', 'foreign-dataset': str(uuid4()) + ':' + str(uuid4()),
           'foreign-aggregate': f'agg:{uuid4()}:0123456789abcdef'}.get(mode, key)
    rows[0]['evidence_id'] = ref
    rows[0]['source'].update(evidence_id=ref, id=key.split(':')[1])
    report['observations'][0]['evidence_id'] = report['timeline'][0]['evidence_id'] = ref
    for item in (report, report['primary_hypothesis'], *report['alternative_hypotheses'], *report['contradictions']):
        item['evidence_ids'] = [ref]
    if mode in ('collision', 'multiple'):
        others = [('log', key, 'Checkout failed.')] if mode == 'collision' else [
            ('document', 'doc:' + str(uuid4()), 'Runbook  reference.'),
            ('aggregate', f"agg:{job['id']}:0123456789abcdef", 'Two  failures.')]
        for kind, link, excerpt in others:
            row = deepcopy(rows[0])
            row.update(evidence_id=link, source_type=kind, excerpt=excerpt,
                       excerpt_sha256=sha256(excerpt.encode()).hexdigest(), source={'evidence_id': link})
            rows.append(row)
            report['evidence_ids'].append(link)
            report['observations'].append(dict(evidence_id=link, text=excerpt, quote=excerpt))
            report['alternative_hypotheses'][0]['evidence_ids'].append(link)
    error = None if mode in ('canonical', 'multiple') else 'export_invalid_evidence'
    publish(client, job, report, rows, error)


@pytest.mark.parametrize('state', sorted(exports.TERMINAL))
@pytest.mark.parametrize('aliases', ['match', 'absent', 'pins-only'])
def test_optional_scope(client, scope, state, aliases):
    job, report, rows = m6_second_checks.sample(client, scope)
    report.update(status=state, model_version='historical-model', tool_version='historical-tool')
    for name in ('dataset', 'corpus'):
        if aliases == 'match':
            report[name + '_id'] = scope[name + '_id']
        if aliases == 'pins-only':
            del report[name + '_version']
    groups = publish(client, job, report, rows)
    versions = next(g for g in groups if g.get('model_version') == 'historical-model')
    assert versions['tool_version'] == 'historical-tool'
    for field in ('dataset_id', 'dataset_version', 'corpus_id', 'corpus_version'):
        assert versions.get(field) == report.get(field)


@pytest.mark.parametrize('field', ['dataset_id', 'dataset_version', 'corpus_id', 'corpus_version'])
@pytest.mark.parametrize('with_peer', [False, True])
def test_contradictory_scope(client, scope, field, with_peer):
    job, report, rows = m6_second_checks.sample(client, scope)
    name = field.split('_')[0]
    peer = name + ('_version' if field.endswith('_id') else '_id')
    if with_peer:
        report[peer] = scope[name + '_id']
    else:
        report.pop(peer, None)
    report[field] = str(uuid4())
    publish(client, job, report, rows, 'export_evidence_scope_mismatch')


def test_minimal_failed(client, scope):
    job, _, _ = m6_second_checks.sample(client, scope)
    groups = publish(client, job, {'status': 'FAILED', 'error': 'execution_deadline_exhausted'}, [])
    assert groups[1] == {'error': 'execution_deadline_exhausted'}


@pytest.mark.parametrize('section', ['observations', 'timeline', 'primary_hypothesis', 'alternative_hypotheses',
                                     'contradictions', 'evidence', 'source', 'versions'])
def test_final_projection_rejects_changed_identity(monkeypatch, section):
    run, rows = fixture()
    rows[0]['source']['evidence_id'] = rows[0]['evidence_id']
    run['report']['alternative_hypotheses'] = [deepcopy(run['report']['primary_hypothesis'])]
    original = exports.safe_output

    def changed(raw):
        clean = original(raw)
        if section == 'versions':
            clean['versions']['corpus_id'] = str(uuid4())
        else:
            row = clean['evidence'][0]
            target = {'evidence': row, 'source': row['source']}.get(section, clean['report'].get(section))
            if isinstance(target, list):
                target = target[0]
            if 'evidence_ids' in target:
                target['evidence_ids'] = ['doc:' + str(uuid4())]
            else:
                target['evidence_id'] = 'doc:' + str(uuid4())
        return clean

    monkeypatch.setattr(exports, 'safe_output', changed)
    code = 'export_evidence_scope_mismatch' if section == 'versions' else 'export_invalid_evidence'
    with pytest.raises(exports.ExportError, match=code):
        exports.project(run, rows)
