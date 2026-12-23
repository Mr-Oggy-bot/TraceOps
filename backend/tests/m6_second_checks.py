"""Isolated HTTP contract tests. The background worker must be stopped."""
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from app.investigations import store, verify
from app.worker import claim
from tests import m3_checks as m3
from tests.test_exports import fixture

client = m3.client
scope = m3.scope
reset_window = m3.reset_window


def sample(client, scope):
    accepted = m3.start(client, scope)
    assert accepted.status_code == 202
    job = claim()
    assert str(job['id']) == accepted.json()['investigation_id']
    run, rows = fixture(text='before  checkout  succeeded  after')
    report = run['report']
    report.update(investigation_id=str(job['id']), dataset_version=scope['dataset_id'],
                  corpus_version=scope['corpus_id'], model_version=job['payload']['provider_config']['model'])
    source = rows[0]
    source.update(dataset_id=scope['dataset_id'], corpus_id=scope['corpus_id'])
    old = source['evidence_id']
    ref = scope['dataset_id'] + ':' + source['source']['id']
    source['evidence_id'] = ref
    for member in [report['observations'][0], report['timeline'][0]]:
        assert member['evidence_id'] == old
        member['evidence_id'] = ref
    for member in [report, report['primary_hypothesis'], report['contradictions'][0]]:
        member['evidence_ids'] = [ref]
    report['alternative_hypotheses'] = [deepcopy(report['primary_hypothesis'])]
    quote = '  checkout  succeeded  '
    report['observations'][0].update(text=quote, quote=quote)
    return job, report, rows


def check(client, job, report, rows, expected):
    store.tool_result(job, dict(tool_name='search_logs', status='SUCCEEDED', elapsed_ms=1,
                                evidence_items=rows, errors=[], args_digest='a'*64))
    assert store.finalize(job, report)
    before = store.evidence(job['id'])
    responses = [client.get(f"/api/v1/investigations/{job['id']}/export", params={'format': fmt})
                 for fmt in ('markdown', 'pdf')]
    assert store.evidence(job['id']) == before
    for response in responses:
        assert response.status_code == expected
        assert response.headers['cache-control'] == 'no-store'
        assert response.headers['x-content-type-options'] == 'nosniff'
        assert response.headers['x-correlation-id']
        if expected == 409:
            assert len(response.content) < 100
            assert response.json() in [{'error': code} for code in (
                'export_invalid_report', 'export_quote_integrity_failed',
                'export_invalid_evidence', 'export_evidence_not_in_report')]
    return responses


@pytest.mark.parametrize('section,key,value', [
    ('observations', 'support', 'verified'),
    ('observations', 'text', 'checkout  succeeded'),
    ('observations', 'quote', 'checkout  succeeded'),
    ('alternative_hypotheses', 'statement', ''),
    ('alternative_hypotheses', 'evidence_ids', []),
    ('primary_hypothesis', 'evidence_ids', []),
    ('primary_hypothesis', 'causal_support', 'exact_quotation'),
    ('contradictions', 'evidence_ids', []),
    ('timeline', 'timestamp', '2026-01-01T00:00:00'),
    ('usage', 'reserved_usd', 'private-value'),
    ('usage', 'usage', {'input_tokens': False}),
    ('usage', 'usage', {'http_attempts': -1}),
    ('usage', 'usage', {'external_calls': 1.0}),
    ('report', 'peak_rss_mib', True),
    ('report', 'timing_ms', '0'),
    ('report', 'cache', {'embedding_hit': True}),
    ('report', 'input_completeness', {'accepted': -1}),
    ('report', 'quality_flags', {'causal_support_verified': 0}),
    ('source', 'evidence_id', 'another-reference'),
    ('source', 'filters', {'limit': False}),
    ('source', 'counts', [{'count': '2'}]),
    ('source', 'ts', False),
    ('source', 'token_count', 0.5),
])
def test_strict_persisted_fields(client, scope, section, key, value):
    job, report, rows = sample(client, scope)
    target = {'report': report, 'source': rows[0]['source']}.get(section, report.get(section))
    if isinstance(target, list):
        target = target[0]
    target[key] = value
    report['summary'] = 'never-return-this-private-value'
    check(client, job, report, rows, 409)


def test_exact_quote_is_bound_to_one_excerpt(client, scope):
    job, report, rows = sample(client, scope)
    other = deepcopy(rows[0])
    other['source'].update(id=str(uuid4()), message='different evidence')
    other.update(evidence_id=scope['dataset_id'] + ':' + other['source']['id'],
                 excerpt='different evidence', excerpt_sha256=sha256(b'different evidence').hexdigest())
    rows.append(other)
    report['evidence_ids'].append(other['evidence_id'])
    observation = report['observations'][0]
    observation['evidence_id'] = other['evidence_id']
    draft = {k: v for k, v in observation.items() if k != 'support'}
    canonical = verify.report(str(job['id']), job['payload'], {'observations': [draft]}, rows, [])
    assert canonical['observations'] == []
    check(client, job, report, rows, 409)


def test_empty_literal_cannot_match_itself(client, scope):
    job, report, rows = sample(client, scope)
    report['observations'][0].update(text='', quote='')
    check(client, job, report, rows, 409)


def test_exact_substring_and_optional_legacy_fields(client, scope):
    job, report, rows = sample(client, scope)
    report.update(primary_hypothesis=None, summary='', cache={'embedding_hit': 0},
                  usage=[{'phase': 'plan', 'status': 'UNKNOWN', 'usage': None, 'reserved_usd': '0.000000'}])
    report['observations'][0].pop('support')
    rows[0]['source']['release'] = None
    md, pdf = check(client, job, report, rows, 200)
    assert '"quote": "  checkout  succeeded  "' in md.text
    assert '"support":' not in md.text and '"primary_hypothesis": null' in md.text
    assert pdf.content.startswith(b'%PDF-')
