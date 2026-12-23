"""Regressions for M6 export representation, shape rejection and telemetry."""
import hashlib
import io
import json
import re

import pytest
from pypdf import PdfReader

from app import telemetry
from app.investigations import exports
from tests.test_exports import fixture


def decode(value):
    return re.sub(r'\\\\|\\u\{([0-9A-F]{4,6})\}',
                  lambda m: chr(int(m[1], 16)) if m[1] else '\\', value)


@pytest.mark.parametrize('value', [
    '   alpha    beta  gamma   ', '\r\n\t\n  <img> \u202e', r'\u{202E}',
    '\\\u202e' + r'\\u{202E}', '\u200f\u2066\u2028\u2029', '\u4e2d' + r'\u{4E2D}',
])
def test_display_after_json_round_trip(value):
    doc = exports.project(*fixture(text=value))
    item = doc['evidence'][0]
    assert doc['display_encoding'] == 'traceops-literal-v2'
    assert item['sanitized_excerpt_sha256'] == hashlib.sha256(value.encode()).hexdigest()
    assert item['projected_excerpt_sha256'] == hashlib.sha256(item['excerpt'].encode()).hexdigest()
    assert decode(item['excerpt']) == value
    assert json.dumps(item['excerpt'], ensure_ascii=False) in exports.markdown(doc).decode()
    assert '\u202e' not in item['excerpt']


def test_painted_spaces_and_literal_control_are_distinct():
    text = '  alpha    beta  gamma   \t\n\u202e' + r'\u{202E}'
    doc = exports.project(*fixture(text=text))
    pdf = PdfReader(io.BytesIO(exports.pdf(doc)))
    expected = json.dumps(doc['evidence'][0]['excerpt'])
    assert expected in '\n'.join(page.extract_text() for page in pdf.pages)
    assert exports.display('\u202e') != exports.display(r'\u{202E}')


@pytest.mark.parametrize('section', ['timeline', 'usage', 'alternative_hypotheses',
                                     'observations', 'contradictions'])
@pytest.mark.parametrize('member', [None, False, [], 'invalid'])
def test_nested_record_required(section, member):
    run, evidence = fixture()
    run['report'][section] = [member]
    with pytest.raises(exports.ExportError, match='export_invalid_report') as error:
        exports.project(run, evidence)
    assert error.value.status == 409


def test_format_is_specific_to_exports_and_bounded():
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    capture = InMemorySpanExporter()
    telemetry.provider().add_span_processor(SimpleSpanProcessor(capture))
    for name, value, allowed in [('report.export', 'markdown', True), ('report.export', 'pdf', True),
                                 ('report.export', 'file:///private', False), ('sql', 'pdf', False)]:
        with telemetry.span(name, format=value, report='private'):
            pass
        attrs = capture.get_finished_spans()[-1].attributes
        assert attrs.get('format') == (value if allowed else None)
        assert 'report' not in attrs
