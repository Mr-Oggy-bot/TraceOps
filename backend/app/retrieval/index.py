"""Immutable, hash-validated FAISS and lexical generations. Worker use only."""
from __future__ import annotations
from collections import Counter
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
from app.ingestion.jsonl import canonical_json
from app.retrieval.model import MODEL, Embedder


def index_root() -> Path:
    return Path(os.getenv('INDEX_ROOT', '/var/lib/traceops/indexes'))


def tokens(value: str) -> list[str]:
    return re.findall(r'\w+', value.lower())


def durable(path: Path, data: bytes) -> None:
    with path.open('xb') as stream:
        stream.write(data); stream.flush(); os.fsync(stream.fileno())


def build(relative: str, chunks: list[dict], embedder: Embedder) -> dict:
    import faiss
    faiss.omp_set_num_threads(2)
    directory = index_root()/relative
    directory.mkdir(parents=True, exist_ok=False)
    matrix = embedder.encode([row['excerpt'] for row in chunks],context={
        'dataset':relative.split('/')[0],'index_generation':relative,'model':MODEL,
        'chunk_hashes_sha256':hashlib.sha256(canonical_json([row['sha256'] for row in chunks])).hexdigest()})
    vector = faiss.IndexFlatIP(384); vector.add(matrix)
    durable(directory/'vectors.faiss', faiss.serialize_index(vector).tobytes())
    durable(directory/'lexical.json', canonical_json(chunks))
    files = {name: hashlib.sha256((directory/name).read_bytes()).hexdigest()
             for name in ('vectors.faiss', 'lexical.json')}
    manifest = {'version': 1, 'model': MODEL, 'count': len(chunks), 'path': relative, 'files': files}
    durable(directory/'manifest.json', canonical_json(manifest))
    for path in (directory, directory.parent, index_root()):
        descriptor = os.open(path, os.O_RDONLY)
        try: os.fsync(descriptor)
        finally: os.close(descriptor)
    return manifest


def load(manifest: dict):
    import faiss
    import numpy as np
    try:
        if manifest['version'] != 1 or manifest['model'] != MODEL or set(manifest['files']) != {'vectors.faiss','lexical.json'}:
            raise ValueError
        # Paths originate in trusted publication, nevertheless reject traversal.
        directory = index_root()/manifest['path']
        if directory.resolve().parent.parent != index_root().resolve():
            raise ValueError
        if json.loads((directory/'manifest.json').read_text()) != manifest:
            raise ValueError
        for name, digest in manifest['files'].items():
            if hashlib.sha256((directory/name).read_bytes()).hexdigest() != digest:
                raise ValueError
        vector = faiss.deserialize_index(np.frombuffer((directory/'vectors.faiss').read_bytes(), dtype='uint8'))
        chunks = json.loads((directory/'lexical.json').read_text())
        if vector.d != 384 or vector.ntotal != len(chunks) or len(chunks) != manifest['count']:
            raise ValueError
        return vector, chunks
    except (OSError, ValueError, KeyError, RuntimeError, TypeError):
        raise RuntimeError('retrieval_index_missing_or_invalid') from None


def hybrid(manifest: dict, request: dict, embedder: Embedder) -> dict:
    from app.cache import remember
    from app.telemetry import span
    # Validate files even on a hit: a cache must never mask missing/corrupt indexes.
    with span('retrieval'):
        vector, chunks = load(manifest)
        context = {'manifest_sha256':hashlib.sha256(canonical_json(manifest)).hexdigest(),
                   'model':MODEL, 'request':request, 'query_version':'hybrid-rrf60-v1'}
        def validate(value):
            if not isinstance(value,dict) or not isinstance(value.get('items'),list) or len(value['items'])>request['top_k']:
                raise ValueError('invalid_cached_retrieval')
            members={row['id']:row for row in chunks}
            for row in value['items']:
                if row['id'] not in members or any(row[k]!=v for k,v in members[row['id']].items()):
                    raise ValueError('invalid_cached_membership')
            return value
        return remember('retrieval',context,lambda:_hybrid(manifest,request,embedder,vector,chunks),validate)


def _hybrid(manifest: dict, request: dict, embedder: Embedder, vector, chunks) -> dict:
    candidates = min(request['candidates'], len(chunks))
    _, positions = vector.search(embedder.encode([request['query']],context={
        'dataset':request.get('dataset_id','documents'), 'corpus':request.get('corpus_id',manifest['path']),
        'manifest_sha256':hashlib.sha256(canonical_json(manifest)).hexdigest()}), candidates)
    dense = [int(index) for index in positions[0] if index >= 0]
    terms = tokens(request['query'])
    counts = [Counter(tokens(row['heading']+' '+row['excerpt'])) for row in chunks]
    lengths = [sum(row.values()) for row in counts]
    average = sum(lengths)/max(1,len(lengths))
    lexical = []
    for index, row in enumerate(counts):
        score = 0.0
        for term in set(terms):
            frequency = row[term]
            documents = sum(term in item for item in counts)
            idf = math.log(1+(len(chunks)-documents+0.5)/(documents+0.5))
            score += idf*frequency*2.2/(frequency+1.2*(0.25+0.75*lengths[index]/max(1,average)))
        if score > 0: lexical.append((score,index))
    sparse = [index for _,index in sorted(lexical,key=lambda item:(-item[0],chunks[item[1]]['id']))[:candidates]]
    scores: dict[int,float] = {}
    for ordering in (dense,sparse):
        for rank,index in enumerate(ordering,1): scores[index] = scores.get(index,0)+1/(60+rank)
    selected = []
    for index in sorted(scores,key=lambda i:(-scores[i],chunks[i]['id'])):
        row = chunks[index]
        if datetime.fromisoformat(row['available_at']) > datetime.fromisoformat(request['as_of']): continue
        if any(request.get(key) is not None and request[key] != row[key] for key in ('service','release','kind')): continue
        selected.append(row | {'evidence_id': 'doc:'+row['id'], 'rrf_score': scores[index]})
        if len(selected) == request['top_k']: break
    return {'items': selected, 'vector_candidates': len(dense), 'lexical_candidates': len(sparse),
            'filters_after_fusion': True, 'query_version':'hybrid-rrf60-v1', 'model':MODEL}
