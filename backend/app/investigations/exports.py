"""Bounded canonical report projection. No inference, templates or private state."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import unicodedata
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import text

from app import auth
from app.db import engine
from app.ingestion.jsonl import canonical_json
from app.investigations.selection import LEVELS
from app.investigations.schemas import Hypothesis, TERMINAL, OWNED_VERSIONS
from app.investigations.verify import breakdown, exact_quotation
from app.schemas.records import utc_text
from app.security import REDACTION_VERSION, safe_output

EXPORT_VERSION = 'investigation-export-v2'
DISPLAY_ENCODING = 'traceops-literal-v2'
MAX_INPUT = 1024 * 1024
MAX_OUTPUT = 4 * 1024 * 1024
MAX_EVIDENCE = 64
MAX_TEXT = 65536
RENDER_SECONDS = 10
slots = threading.BoundedSemaphore(2)


class ExportError(Exception):
    def __init__(self, code: str, status: int = 409):
        self.code, self.status = code, status
        super().__init__(code)


@contextmanager
def admitted():
    if not slots.acquire(blocking=False):
        raise ExportError('export_capacity_exhausted', 503)
    try:
        yield
    finally:
        slots.release()


def authorize(digest: str) -> None:
    """Recheck expiry/revocation/capability at delivery, without another rate charge."""
    with engine('api').connect() as connection:
        row = connection.execute(text('''SELECT purpose,resource_scope,expires_at>clock_timestamp() AS live
            FROM sessions WHERE digest=:digest'''), {'digest': digest}).mappings().first()
    if not row or not row['live']:
        raise HTTPException(401, 'session_expired_or_invalid')
    if row['resource_scope'] != auth.RESOURCE_SCOPE or row['purpose'] != 'investigation':
        raise HTTPException(403, 'investigation_capability_required')


def load(identity: UUID) -> tuple[dict, list[dict]]:
    """Check byte/count ceilings before fetching JSONB; never fetch checkpoints."""
    with engine('reader').connect() as connection:
        meta = connection.execute(text('''SELECT state,octet_length(report::text) AS size
            FROM investigations WHERE id=:id'''), {'id': identity}).mappings().first()
        if not meta:
            raise HTTPException(404, 'investigation_not_found')
        if meta['state'] not in TERMINAL:
            raise ExportError('investigation_not_complete')
        if meta['size'] is None:
            raise ExportError('investigation_report_unavailable')
        counts = connection.execute(text('''SELECT count(*) AS count,coalesce(sum(octet_length(data::text)),0) AS size
            FROM investigation_evidence WHERE investigation_id=:id'''), {'id': identity}).mappings().one()
        if meta['size'] + counts['size'] > MAX_INPUT or counts['count'] > MAX_EVIDENCE:
            raise ExportError('export_input_too_large', 413)
        # Select only safe snapshot metadata, never provider configuration/keys.
        run = dict(connection.execute(text('''SELECT id,state,report,created_at,completed_at,
            jsonb_build_object('incident_id',snapshot->'incident_id','dataset_id',snapshot->'dataset_id','corpus_id',snapshot->'corpus_id',
            'schema_version',snapshot->'schema_version','redaction_version',snapshot->'redaction_version',
            'graph_version',snapshot->'graph_version','prompt_version',snapshot->'prompt_version',
            'tool_version',snapshot->'tool_version','model_version',snapshot->'provider_config'->'model') AS versions
            FROM investigations WHERE id=:id'''), {'id': identity}).mappings().one())
        rows = connection.execute(text('''SELECT evidence_id, data FROM investigation_evidence
            WHERE investigation_id=:id ORDER BY evidence_id LIMIT 65'''), {'id': identity})
        evidence = []
        for ref, data in rows:
            if not isinstance(data, dict) or data.get('evidence_id') != ref:
                raise ExportError('export_invalid_evidence')
            evidence.append(data)
    return run, evidence


def encoded(value) -> bytes:
    try:
        result = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, UnicodeError):
        raise ExportError('export_invalid_report') from None
    if len(result) > MAX_INPUT:
        raise ExportError('export_input_too_large', 413)
    return result


def string(value) -> str:
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise ExportError('export_invalid_report')
    return value


def display(value):
    # Encode once, after redaction. JSON escaping is a separate outer layer.
    if isinstance(value, dict):
        return {key: display(item) for key, item in value.items()}
    if isinstance(value, list):
        return [display(item) for item in value]
    if not isinstance(value, str):
        return value
    return ''.join('\\\\' if c == '\\' else
                   f'\\u{{{ord(c):04X}}}' if c not in '\n\t' and
                   unicodedata.category(c) in {'Cc', 'Cf', 'Zl', 'Zp'} else c
                   for c in value)


def records(value, maximum=256):
    for item in array(value, maximum):
        if not isinstance(item, dict):
            raise ExportError('export_invalid_report')
        yield item


def array(value, maximum=256):
    if not isinstance(value, list) or len(value) > maximum:
        raise ExportError('export_invalid_report')
    return value


def count(value):
    return type(value) is int and value >= 0


def measurement(value):
    return type(value) in (int, float) and value >= 0


def amount(value):
    # Offline usage and SQL reservations store decimal strings. Preserve scale.
    return measurement(value) or (isinstance(value, str) and len(value) <= MAX_TEXT
                                  and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value))


def timestamp(value):
    try:
        utc_text(string(value))
        return True
    except ValueError:
        return False


def fields(value: dict, strings=(), *, required=(), nullable=(), **checks) -> dict:
    """Project known keys only, preserving absent fields and original scalar types."""
    if not isinstance(value, dict) or any(key not in value for key in required):
        raise ExportError('export_invalid_report')
    out = {}
    for key in (*strings, *checks):
        if key not in value:
            continue
        item = value[key]
        if item is None and key in nullable:
            out[key] = None
        elif key in checks:
            if not checks[key](item):
                raise ExportError('export_invalid_report')
            out[key] = item
        else:
            out[key] = string(item)
    return out


CACHE_COUNTS = {f'{kind}_{event}': count for kind in ('embedding','retrieval')
                for event in ('hit','miss','unavailable','disabled','corrupt','write_unavailable')}
SOURCE_FIELDS = ('id','evidence_id','dataset_id','scenario_id','incident_id','trace_id','service','release',
                 'severity','message','status','version',
                 'document_id','document_version','heading','title','sha256','canonical_sha256',
                 'chunk_version','kind','query_version')
SCOPE_FIELDS = ('dataset_version','corpus_version','dataset_id','corpus_id')
VERSION_FIELDS = ('schema_version','redaction_version','graph_version','prompt_version','tool_version','model_version',
                  *SCOPE_FIELDS)


def scope_identity(snapshot: dict, report: dict, name: str) -> str | None:
    # verify.report records these two pins under *_version. Other version
    # fields describe independent components and are not scope aliases.
    key, version = name + '_id', name + '_version'
    pin = snapshot.get(key, report.get(version))
    if any(record[field] != pin for record in (snapshot, report)
           for field in (key, version) if field in record):
        raise ExportError('export_evidence_scope_mismatch')
    return pin


def check_reference(ref: str, dataset: str, investigation: str) -> None:
    # Only publish route-safe keys emitted by the investigation tools.
    parts = ref.split(':')
    if len(parts) == 2 and parts[0] in ('doc', dataset):
        try:
            if str(UUID(parts[1])) == parts[1]:
                return
        except ValueError:
            pass
    if (len(parts) == 3 and parts[:2] == ['agg', investigation]
            and re.fullmatch('[0-9a-f]{16}', parts[2])):
        return
    raise ExportError('export_invalid_evidence')


def check_public_identities(raw, projected) -> None:
    """Require exact correspondence at each position, including nested links.

    The resolver compares text, so UUID equivalence or set equality alone
    cannot prove that a particular observation still points to its own row.
    """
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in ('evidence_id', 'evidence_ids') and projected.get(key) != value:
                raise ExportError('export_invalid_evidence')
            if key in SCOPE_FIELDS and projected.get(key) != value:
                raise ExportError('export_evidence_scope_mismatch')
            check_public_identities(value, projected[key])
    elif isinstance(raw, list):
        if len(raw) != len(projected):
            raise ExportError('export_invalid_report')
        for original, published in zip(raw, projected):
            check_public_identities(original, published)


def project(run: dict, evidence: list[dict]) -> dict:
    """Public allowlist plus canonical membership/hash checks; fail, never truncate."""
    report = run.get('report')
    if run.get('state') not in TERMINAL:
        raise ExportError('investigation_not_complete')
    if not isinstance(report, dict) or not report:
        raise ExportError('investigation_report_unavailable')
    identity = str(UUID(str(run['id'])))
    if report.get('status') != run['state'] or report.get('investigation_id', identity) != identity:
        raise ExportError('export_report_identity_mismatch')
    encoded(report)
    versions = fields(run.get('versions', {}), VERSION_FIELDS[1:], schema_version=count)
    dataset = scope_identity(versions, report, 'dataset')
    corpus = scope_identity(versions, report, 'corpus')
    public = fields(report, ('status','summary','error','confidence_level','mode') + VERSION_FIELDS[1:],
                    timing_ms=measurement, attempt_timing_ms=measurement, peak_rss_mib=measurement,
                    schema_version=count)
    references = array(report.get('evidence_ids', []), MAX_EVIDENCE)
    if any(not isinstance(ref, str) or not ref or len(ref) > 120 for ref in references) or len(set(references)) != len(references):
        raise ExportError('export_invalid_report')
    sources = {}
    for row in array(evidence, MAX_EVIDENCE):
        if not isinstance(row, dict) or not isinstance(row.get('evidence_id'), str):
            raise ExportError('export_invalid_evidence')
        ref = row['evidence_id']
        if not ref or len(ref) > 120 or ref in sources:
            raise ExportError('export_invalid_evidence')
        excerpt = row.get('excerpt')
        if not isinstance(excerpt, str) or hashlib.sha256(excerpt.encode()).hexdigest() != row.get('excerpt_sha256'):
            raise ExportError('export_evidence_integrity_failed')
        if not dataset or not corpus or row.get('dataset_id') != dataset or row.get('corpus_id') != corpus:
            raise ExportError('export_evidence_scope_mismatch')
        source = fields(row.get('source', {}), SOURCE_FIELDS, nullable=('release',),
                        ts=timestamp, deployed_at=timestamp, started_at=timestamp, ended_at=timestamp,
                        available_at=timestamp, start=count, end=count, chunk_tokens=count,
                        overlap_tokens=count, token_count=count)
        if source.get('evidence_id', ref) != ref or source.get('dataset_id', dataset) != dataset:
            raise ExportError('export_invalid_evidence')
        # Aggregates have one fixed schema; exclude arbitrary nested metadata.
        raw_source = row.get('source', {})
        if 'filters' in raw_source:
            source['filters'] = fields(raw_source['filters'], ('dataset_id','incident_id','service','release','severity'),
                                       nullable=('service','release','severity'), start=timestamp, end=timestamp,
                                       limit=lambda n: count(n) and 1 <= n <= 500)
            if source['filters'].get('dataset_id', dataset) != dataset:
                raise ExportError('export_evidence_scope_mismatch')
        owner = run.get('versions', {}).get('incident_id')
        if owner and row.get('source_type') in ('log','aggregate'):
            actual = source.get('filters',source).get('incident_id')
            if (actual is not None or row.get('tool_version') in OWNED_VERSIONS) and actual != owner:
                raise ExportError('export_evidence_scope_mismatch')
        if 'counts' in raw_source:
            source['counts'] = [fields(item, ('service','severity','release'), required=('count',),
                                       count=count, first_at=timestamp, last_at=timestamp)
                                for item in records(raw_source['counts'])]
        sources[ref] = fields(row, ('evidence_id','source_type','excerpt_sha256','dataset_id','corpus_id','tool_version')) | {
            'excerpt': string(excerpt), 'source': source}
    if any(ref not in sources for ref in references):
        raise ExportError('export_evidence_not_in_investigation')
    for ref in references:
        check_reference(ref, dataset, identity)
    def refs(value):
        value = array(value, MAX_EVIDENCE)
        if not value:
            raise ExportError('export_invalid_report')
        if any(not isinstance(ref, str) or ref not in references for ref in value):
            raise ExportError('export_evidence_not_in_report')
        return value
    def hypothesis(value):
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ExportError('export_invalid_report')
        item = fields(value, ('statement','causal_support'), required=('statement','evidence_ids'))
        if item.get('causal_support', 'unverified_hypothesis') != 'unverified_hypothesis':
            raise ExportError('export_invalid_report')
        item['evidence_ids'] = refs(value['evidence_ids'])
        try:
            Hypothesis.model_validate({key: item[key] for key in Hypothesis.model_fields}, strict=True)
        except ValidationError:
            raise ExportError('export_invalid_report') from None
        return item
    if 'primary_hypothesis' in report:
        public['primary_hypothesis'] = hypothesis(report['primary_hypothesis'])
    if 'alternative_hypotheses' in report:
        public['alternative_hypotheses'] = [hypothesis(item) for item in records(report['alternative_hypotheses'], 16)]
    if 'service_counts' in report:
        aggregates = [sources[key] for key in references
                      if sources[key]['source_type'] == 'aggregate']
        if len(aggregates) != 1:
            raise ExportError('export_invalid_report')
        rows = aggregates[0]['source'].get('counts', [])
        if (len(rows) > 55 or any(not row.get('service') or row.get('severity') not in LEVELS for row in rows)
                or canonical_json(rows).decode() != aggregates[0]['excerpt']
                or breakdown(rows) != report['service_counts']):
            raise ExportError('export_invalid_report')
        public['service_counts'] = breakdown(rows)
    if 'observations' in report:
        observations = []
        for row in records(report['observations'], 64):
            item = fields(row, ('text','quote','evidence_id','support'))
            ref = item.get('evidence_id')
            refs([ref])
            # Compare the unaltered stored quote before rendering/redaction.
            if (item.get('support', 'exact_quotation') != 'exact_quotation'
                    or not exact_quotation(item.get('text'), item.get('quote'), sources[ref]['excerpt'])):
                raise ExportError('export_quote_integrity_failed')
            src = sources[ref]
            if src['source_type']=='log':
                truncated = item['quote'] != src['source'].get('message',src['excerpt'])
                if 'truncated' in row:
                    item['truncated'] = truncated
                if 'service' in row:
                    item['service'] = string(src['source'].get('service'))
                if 'severity' in row:
                    item['severity'] = string(src['source'].get('severity'))
            observations.append(item)
        public['observations'] = observations
    for key in ('unknowns','verification_steps'):
        if key in report:
            public[key] = [string(item) for item in array(report[key])]
    if 'contradictions' in report:
        public['contradictions'] = [fields(item, ('note',), required=('note','evidence_ids'))
                                    | {'evidence_ids': refs(item['evidence_ids'])}
                                    for item in records(report['contradictions'], 64)]
    if 'timeline' in report:
        public['timeline'] = []
        for item in records(report['timeline']):
            ref = item.get('evidence_id'); refs([ref])
            public['timeline'].append(fields(item, ('evidence_id',), required=('timestamp',), timestamp=timestamp))
    if 'input_completeness' in report:
        public['input_completeness'] = fields(report['input_completeness'], accepted=count, rejected=count, duplicates=count)
    if 'quality_flags' in report:
        public['quality_flags'] = fields(report['quality_flags'], unsupported_observations_removed=count,
                                         causal_support_verified=lambda flag: flag is False)
    if 'cache' in report:
        public['cache'] = fields(report['cache'], **CACHE_COUNTS)
    if 'usage' in report:
        public['usage'] = []
        for item in records(report['usage'], 8):
            usage = fields(item, ('phase','status'), required=('phase','status'), reserved_usd=amount)
            if item.get('usage') is not None:
                usage['usage'] = fields(item['usage'], ('mode',), input_tokens=count, output_tokens=count,
                                        estimated_usd=amount, http_attempts=count, input_tokens_upper_bound=count,
                                        output_tokens_upper_bound=count, external_calls=count, cost_usd=amount)
            public['usage'].append(usage)
    def stamp(value):
        if value is None: return None
        if not isinstance(value, datetime) or value.tzinfo is None:
            raise ExportError('export_invalid_timestamp')
        return value.astimezone(timezone.utc).isoformat()
    out = {'export_version': EXPORT_VERSION, 'display_encoding': DISPLAY_ENCODING, 'response_redaction_version': REDACTION_VERSION,
           'investigation_id': identity, 'terminal_status': run['state'],
           'created_at': stamp(run.get('created_at')), 'completed_at': stamp(run.get('completed_at')),
           'versions': versions, 'report': public, 'evidence': [sources[ref] for ref in references]}
    encoded(out)
    sanitized = safe_output(out)
    projected = display(sanitized)
    check_public_identities(out, projected)
    # Legacy sanitation may change excerpts; preserve historical digest as a
    # historical identifier and provide a separate hash of the delivered text.
    for raw, clean, item in zip(out['evidence'], sanitized['evidence'], projected['evidence']):
        item['sanitized_excerpt_sha256'] = hashlib.sha256(clean['excerpt'].encode()).hexdigest()
        item['projected_excerpt_sha256'] = hashlib.sha256(item['excerpt'].encode()).hexdigest()
        item['read_projection_changed'] = item['projected_excerpt_sha256'] != raw['excerpt_sha256']
    encoded(projected)
    return projected


def blocks(document: dict) -> list[tuple[str, str]]:
    report = document['report']
    notice = ('Recorded FAILED investigation. Only recorded failure/partial content follows; this is not a completed diagnosis.'
              if document['terminal_status'] == 'FAILED' else
              'Recorded terminal report. Quotations, hypotheses and causal support retain their stored distinctions; references do not prove causation.')
    out = [('title', 'TraceOps investigation report'), ('text', notice),
           ('heading', 'Identity and recorded timestamps'), ('data', json.dumps({key: document[key] for key in
            ('investigation_id','terminal_status','created_at','completed_at','export_version','display_encoding','response_redaction_version')}, ensure_ascii=False, indent=2)),
           ('text', 'Unrecorded fields are absent. Read projections apply the named redaction policy; canonical stored evidence is unchanged. Parse JSON first. Then decode doubled backslashes as one literal backslash and single \\u{HEX} escapes as Unicode, once. Hashes identify historical, sanitized and projected excerpts separately.')]
    excerpts = {item['evidence_id']: item for item in document['evidence']}
    for index, observation in enumerate(report.get('observations', []), 1):
        item = excerpts[observation['evidence_id']]
        if item['source_type']=='log' and observation['quote'] != item['source'].get('message',item['excerpt']):
            out.append(('text', f'Quotation {index} is truncated. Inspect the complete message in evidence references.'))
    sections = (
        ('Summary, failure details and confidence', ('summary','service_counts','error','confidence_level','mode')),
        ('Observed quotations and recorded support', ('observations',)),
        ('Primary hypothesis and recorded causal support', ('primary_hypothesis',)),
        ('Alternative hypotheses', ('alternative_hypotheses',)),
        ('Contradictions and unknowns', ('contradictions','unknowns')),
        ('Recorded timeline', ('timeline',)), ('Verification steps', ('verification_steps',)),
        ('Versions and completeness', VERSION_FIELDS + ('input_completeness','quality_flags')),
        ('Recorded timing and usage', ('timing_ms','attempt_timing_ms','peak_rss_mib','usage','cache')))
    for title, keys in sections:
        out.append(('heading', title))
        found = {key: report[key] for key in keys if key in report}
        out.append(('data', json.dumps(found, ensure_ascii=False, indent=2)) if found else ('text', 'Not recorded.'))
    out.extend([('heading','Pinned snapshot versions'), ('data',json.dumps(document['versions'],ensure_ascii=False,indent=2)),
                ('heading','Evidence references and provenance'),
                ('text','Evidence IDs resolve through the authenticated investigation evidence route. Exported excerpts are included below; no remote assets are embedded.')])
    for item in document['evidence']:
        out.append(('data', json.dumps(item, ensure_ascii=False, indent=2)))
    if not document['evidence']:
        out.append(('text','No evidence references recorded in this report.'))
    return out


def markdown(document: dict) -> bytes:
    result = []
    for kind, value in blocks(document):
        if kind in {'title','heading'}:
            result.append(('# ' if kind == 'title' else '## ') + value)
        elif kind == 'data':
            # Dynamic fence length prevents content breaking out of literal data.
            import re
            length = max([2] + [len(m.group()) for m in re.finditer(r'`+', value)]) + 1
            fence = '`' * length
            result.append(f'{fence}json\n{value}\n{fence}')
        else:
            result.append(value)
    data = ('\n\n'.join(result) + '\n').encode('utf-8')
    if len(data) > MAX_OUTPUT:
        raise ExportError('export_output_too_large', 413)
    return data


def pdf(document: dict) -> bytes:
    # The subprocess receives only the public projection, no DB/provider env.
    # It cannot choose a path, URL, command, template or font from content.
    environment = {key: os.environ[key] for key in ('PATH','SYSTEMROOT','WINDIR') if key in os.environ}
    environment.update({'PYTHONDONTWRITEBYTECODE':'1','PYTHONUNBUFFERED':'1'})
    try:
        process = subprocess.run([sys.executable, '-m', 'app.investigations.pdf_renderer'],
                                 input=encoded(document), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=RENDER_SECONDS, env=environment, close_fds=True, check=False)
    except subprocess.TimeoutExpired:
        raise ExportError('export_render_timeout', 504) from None
    except OSError:
        raise ExportError('export_renderer_unavailable', 503) from None
    if process.returncode == 3:
        raise ExportError('export_output_too_large', 413)
    if process.returncode or not process.stdout.startswith(b'%PDF-'):
        raise ExportError('export_render_failed', 503)
    if len(process.stdout) > MAX_OUTPUT:
        raise ExportError('export_output_too_large', 413)
    return process.stdout
