"""Bounded OpenTelemetry with an allowlisted local JSON export projection.

No payloads, SQL, headers, exception strings or external telemetry destinations.
Exporter failure drops diagnostics; canonical events/traces remain in Postgres.
"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import json
import os
import time
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider, SpanLimits
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Status, StatusCode

run_id = ContextVar('traceops_run_id', default='')
correlation_id = ContextVar('traceops_correlation_id', default='')
ALLOWED = {'role','operation','status','elapsed_ms','run_id','correlation_id','attempt',
           'queue_age_ms','lease_remaining_ms','pool_wait_ms','cache_hit','external_calls',
           'input_tokens_upper_bound','output_tokens_upper_bound','reserved_usd'}


class JSONExporter(SpanExporter):
    def export(self, spans):
        try:
            # Optional operator-local sink; default stdout. No URL/file path can
            # arrive via an API/model request. Failure is deliberately expendable.
            rows = [json.dumps({'event':'otel_span','name':s.name,
                    'trace_id':format(s.context.trace_id,'032x'),
                    'span_id':format(s.context.span_id,'016x'),
                    'parent_span_id':format(s.parent.span_id,'016x') if s.parent else None,
                    'duration_ms':round((s.end_time-s.start_time)/1e6,3),
                    'attributes':dict(s.attributes)}, separators=(',',':')) for s in spans]
            destination = os.getenv('TRACEOPS_TELEMETRY_FILE')
            if destination:
                if os.path.exists(destination) and os.path.getsize(destination)>8*1024*1024:
                    return SpanExportResult.FAILURE
                with open(destination, 'a', encoding='utf-8') as stream:
                    stream.write('\n'.join(rows)+'\n')
            else:
                print('\n'.join(rows), flush=True)
            return SpanExportResult.SUCCESS
        except Exception:
            return SpanExportResult.FAILURE


@lru_cache
def provider():
    value = TracerProvider(resource=Resource.create({'service.name':'traceops'}),
                           span_limits=SpanLimits(max_attributes=16, max_events=0,
                                                 max_attribute_length=100), shutdown_on_exit=False)
    value.add_span_processor(BatchSpanProcessor(JSONExporter(), max_queue_size=128,
                             max_export_batch_size=16, schedule_delay_millis=200,
                             export_timeout_millis=200))
    return value


@contextmanager
def span(name: str, **attributes):
    tracer = provider().get_tracer('traceops', 'm4-v1')
    export_format = attributes.get('format')
    attributes = {k:v for k,v in attributes.items() if k in ALLOWED}
    if name == 'report.export' and type(export_format) is str and export_format in ('markdown', 'pdf'):
        attributes['format'] = export_format
    if run_id.get(): attributes['run_id'] = run_id.get()
    if correlation_id.get(): attributes['correlation_id'] = correlation_id.get()
    with tracer.start_as_current_span(name, attributes=attributes, record_exception=False,
                                      set_status_on_exception=False) as current:
        try:
            yield current
        except BaseException:
            current.set_status(Status(StatusCode.ERROR))
            current.set_attribute('status', 'failed')
            raise


def observed(name):
    def decorate(function):
        from functools import wraps
        @wraps(function)
        def invoke(*args, **kwargs):
            with span(name):
                return function(*args, **kwargs)
        return invoke
    return decorate


def flush():
    provider().force_flush(timeout_millis=500)
