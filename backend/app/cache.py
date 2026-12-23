"""Disposable worker-only cache. PostgreSQL owns all authority and provenance.

HMAC authenticates values as well as hiding content/scope digests from Redis.
Exact canonical inputs are used: no whitespace/case/Unicode equivalence is assumed.
"""
from __future__ import annotations
from collections import Counter
import hashlib
import hmac
import json
import os
import threading
import socket
from functools import lru_cache
from app.ingestion.jsonl import canonical_json

VERSION = 'cache-v1-patterns-v2'
TTL = {'embedding': 86400, 'retrieval': 300}
MAX_VALUE = 128 * 1024
_locks = {kind:[threading.RLock() for _ in range(32)] for kind in TTL}
_counts = Counter()
_io_failed = threading.Event()


@lru_cache
def client():
    if os.getenv('TRACEOPS_CACHE_ENABLED') != '1':
        return None
    import redis
    # Destination is operator-controlled, never a URL or model argument.
    # Socket timeouts do not bound DNS. Resolve once in one daemon thread with
    # a finite wait; an unavailable name disables cache for this child process.
    resolved=[];ready=threading.Event()
    def resolve():
        try: resolved.append(socket.getaddrinfo(os.getenv('TRACEOPS_REDIS_HOST','redis'),6379,socket.AF_INET,socket.SOCK_STREAM)[0][4][0])
        except OSError: pass
        finally: ready.set()
    threading.Thread(target=resolve,name='cache-dns',daemon=True).start()
    if not ready.wait(.15) or not resolved: return None
    return redis.Redis(host=resolved[0], port=6379,
                       socket_connect_timeout=0.15, socket_timeout=0.15,
                       retry_on_timeout=False, max_connections=2)


def signature(data: bytes) -> str:
    secret = os.environ['DB_WORKER_PASSWORD'].encode()
    return hmac.new(secret, b'traceops-disposable-cache-v1\0'+data, hashlib.sha256).hexdigest()


def key(kind: str, context: dict) -> str:
    if kind not in TTL:
        raise ValueError('unknown_cache_class')
    return 'traceops:'+kind+':'+signature(canonical_json({'version': VERSION, 'scope': 'local-user-v1', **context}))


def snapshot() -> dict:
    return dict(_counts)


def remember(kind: str, context: dict, compute, validate):
    """Return typed data or a bounded miss. Cache faults never fail durable work."""
    connection = None if _io_failed.is_set() else client()
    if connection is None:
        _counts[kind+('_unavailable' if os.getenv('TRACEOPS_CACHE_ENABLED')=='1' else '_disabled')] += 1
        return compute()
    identity = key(kind, context)
    # Fixed stripes rather than an unbounded map of attacker-selected locks.
    with _locks[kind][int(identity[-8:], 16) % 32]:
        try:
            raw = connection.getrange(identity, 0, MAX_VALUE)
            if raw and len(raw) <= MAX_VALUE:
                envelope = json.loads(raw)
                encoded = canonical_json(envelope['value'])
                if hmac.compare_digest(envelope['mac'], signature(identity.encode()+encoded)):
                    result = validate(envelope['value'])
                    _counts[kind+'_hit'] += 1
                    return result
            if raw:
                _counts[kind+'_corrupt'] += 1
        except Exception:
            # Includes Redis errors and malformed/corrupt typed entries; do not
            # log their values, authentication material or exception strings.
            _counts[kind+'_unavailable'] += 1
            _io_failed.set()  # one failed cache I/O per child, no outage amplification
        _counts[kind+'_miss'] += 1
        value = compute()  # production computation exceptions must propagate
        if _io_failed.is_set(): return value
        try:
            encoded = canonical_json(value)
            raw = canonical_json({'value': value, 'mac': signature(identity.encode()+encoded)})
            if len(raw) <= MAX_VALUE:
                connection.set(identity, raw, ex=TTL[kind])
        except Exception:
            _counts[kind+'_write_unavailable'] += 1
            _io_failed.set()
        return value
