"""Deterministic safety contracts. Real dependencies are in m4_checks.py."""
import asyncio
import json
import os
import time
from unittest.mock import patch
import httpx
import pytest
from app import cache
from app.investigations import providers
from app.telemetry import JSONExporter,span,provider
from app.boundary import SecurityBoundary

ENV={'TRACEOPS_HOSTED_ENABLED':'1','TRACEOPS_HOSTED_ENDPOINT':'https://provider.invalid/structured',
     'TRACEOPS_HOSTED_API_KEY':'synthetic-unit-key','TRACEOPS_HOSTED_MODEL':'contract-test',
     'TRACEOPS_INPUT_USD_PER_MILLION':'1','TRACEOPS_OUTPUT_USD_PER_MILLION':'1',
     'TRACEOPS_RUN_BUDGET_USD':'.1','TRACEOPS_TOTAL_BUDGET_USD':'1'}


@pytest.mark.parametrize('dimension',['dataset','corpus','model','scope','query','filters'])
def test_cache_context_dimensions_are_not_aliased(dimension):
    with patch.dict(os.environ,{'DB_WORKER_PASSWORD':'synthetic-test-secret'}):
        base={dimension:'one'}
        assert cache.key('retrieval',base)!=cache.key('retrieval',{dimension:'two'})
        assert cache.key('embedding',base)!=cache.key('retrieval',base)
        assert 'one' not in cache.key('retrieval',base)


def test_cache_exact_text_and_disabled_fallback():
    with patch.dict(os.environ,{'TRACEOPS_CACHE_ENABLED':'0','DB_WORKER_PASSWORD':'synthetic'}):
        cache.client.cache_clear()
        assert cache.key('retrieval',{'query':'A B'})!=cache.key('retrieval',{'query':'a  b'})
        assert cache.remember('retrieval',{},lambda:{'real':True},lambda x:x)=={'real':True}
    cache.client.cache_clear()


def test_nested_retrieval_embedding_misses_do_not_share_locks():
    class Miss:
        def getrange(self,*args):return b''
        def set(self,*args,**kwargs):return True
    with patch.object(cache,'client',lambda:Miss()),patch.object(cache,'key',lambda kind,context:'traceops:'+kind+':00000001'),patch.dict(os.environ,{'DB_WORKER_PASSWORD':'synthetic'}):
        assert cache.remember('retrieval',{},lambda:cache.remember('embedding',{},lambda:[1],lambda x:x),lambda x:x)==[1]


def test_cache_dns_outage_has_a_short_wait_and_no_repeat_resolution():
    import redis  # exclude cold package import from the DNS wait measurement
    import threading
    release=threading.Event();calls=[]
    def stalled(*args):calls.append(1);release.wait(2);raise OSError
    cache.client.cache_clear()
    try:
        with patch.dict(os.environ,{'TRACEOPS_CACHE_ENABLED':'1'}),patch.object(cache.socket,'getaddrinfo',stalled):
            begun=time.monotonic()
            assert cache.client() is None and cache.client() is None
            assert time.monotonic()-begun<.5 and len(calls)==1
    finally:
        release.set();cache.client.cache_clear()


def test_cache_io_outage_circuits_after_one_failure():
    calls=[]
    class Down:
        def getrange(self,*args):calls.append(1);raise ConnectionError
    cache._io_failed.clear()
    try:
        with patch.object(cache,'client',lambda:Down()),patch.dict(os.environ,{'DB_WORKER_PASSWORD':'synthetic'}):
            for _ in range(100):assert cache.remember('embedding',{},lambda:[1],lambda x:x)==[1]
        assert len(calls)==1
    finally:cache._io_failed.clear()


def test_worker_checkpoint_driver_errors_emit_only_safe_code(capsys):
    import psycopg
    import sys
    from app import worker
    def failed(*args):raise psycopg.errors.InsufficientPrivilege('token=private-checkpoint-sentinel')
    with patch.object(worker,'execute_attempt',failed),patch.object(sys,'argv',['worker','--execute','00000000-0000-0000-0000-000000000001','--generation','1']):
        with pytest.raises(SystemExit) as outcome:worker.main()
    assert outcome.value.code==1
    captured=capsys.readouterr()
    assert json.loads(captured.out)=={'event':'worker_dependency_or_lease_error'}
    assert not captured.err and 'private-checkpoint-sentinel' not in captured.out


@pytest.mark.parametrize('failure',[httpx.ReadTimeout,httpx.WriteTimeout])
def test_ambiguous_transport_errors_are_not_retried(failure):
    calls=[]
    def handler(request): calls.append(1); raise failure('secret exception text')
    with patch.dict(os.environ,ENV):
        with pytest.raises(failure): providers.hosted('plan',{},providers.settings('hosted'),httpx.MockTransport(handler))
    assert len(calls)==1


def test_connect_failures_retry_with_finite_jitter_budget():
    calls=[]; sleeps=[]
    def handler(request): calls.append(1); raise httpx.ConnectTimeout('synthetic')
    with patch.dict(os.environ,ENV),patch.object(providers.time,'sleep',sleeps.append):
        with pytest.raises(providers.ProviderError,match='connect_retries_exhausted'):
            providers.hosted('plan',{},providers.settings('hosted'),httpx.MockTransport(handler))
    assert len(calls)==3 and len(sleeps)==2 and sum(sleeps)<=.45


@pytest.mark.parametrize('status',[429,503,302])
def test_status_errors_do_not_redirect_or_redispatch(status):
    calls=[]
    def handler(request): calls.append(1); return httpx.Response(status,headers={'Location':'https://exfil.invalid'})
    with patch.dict(os.environ,ENV),pytest.raises(providers.ProviderError):
        providers.hosted('plan',{},providers.settings('hosted'),httpx.MockTransport(handler))
    assert len(calls)==1


def test_failed_export_is_expendable_and_attributes_are_allowlisted():
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    class Capture(JSONExporter):
        def export(self,spans):
            for current in spans:
                assert 'secret' not in str(dict(current.attributes))
                assert not current.events
            return super().export(spans)
    processor=SimpleSpanProcessor(Capture())
    provider().add_span_processor(processor)
    with patch.dict(os.environ,{'TRACEOPS_TELEMETRY_FILE':'/missing/telemetry/destination'}):
        with pytest.raises(RuntimeError),span('test',operation='read',payload='secret'):
            raise RuntimeError('secret')


def test_slow_sse_send_has_a_bounded_timeout():
    async def exercise():
        async def app(scope,receive,send):
            await send({'type':'http.response.start','status':200,'headers':[]})
            await send({'type':'http.response.body','body':b'event: test\n\n','more_body':True})
        async def send(message):
            if message['type']=='http.response.body': await asyncio.sleep(3)
        async def receive(): return {'type':'http.disconnect'}
        boundary=SecurityBoundary(app)
        with pytest.raises(TimeoutError):
            await boundary({'type':'http','path':'/api/v1/investigations/id/events','method':'GET',
                            'headers':[(b'host',b'testserver')]},receive,send)
        assert boundary.active==0
    asyncio.run(exercise())
