"""Heading-aware whitespace-token chunks; offsets index canonical Unicode text."""
from __future__ import annotations
import hashlib
import re
from uuid import UUID, uuid5

CHUNK_VERSION = 'heading-whitespace-v1'


def chunk_document(document: dict, size: int = 600, overlap: int = 80) -> list[dict]:
    if not 400 <= size <= 800 or not 60 <= overlap <= 100:
        raise ValueError('invalid_chunk_configuration')
    text = document['text']
    headings = list(re.finditer(r'^#{1,6}[ \t]+[^\n]+', text, flags=re.M))
    boundaries = sorted({0, len(text), *(m.start() for m in headings)})
    result = []
    for begin, end in zip(boundaries, boundaries[1:]):
        tokens = list(re.finditer(r'\S+', text[begin:end]))
        if not tokens:
            continue
        heading = next((m.group().lstrip('#').strip() for m in reversed(headings) if m.start() <= begin), '')
        first = 0
        while first < len(tokens):
            last = min(first + size, len(tokens))
            start, finish = begin + tokens[first].start(), begin + tokens[last-1].end()
            excerpt = text[start:finish]
            identity = str(uuid5(UUID(document['id']), f"{document['version']}:{document['canonical_sha256']}:{start}:{finish}:{CHUNK_VERSION}:{size}:{overlap}"))
            result.append({'id': identity, 'document_id': document['id'], 'document_version': document['version'],
                           'start': start, 'end': finish, 'excerpt': excerpt, 'heading': heading,
                           'sha256': hashlib.sha256(excerpt.encode('utf-8')).hexdigest(), 'token_count': last-first,
                           'chunk_version': CHUNK_VERSION, 'chunk_tokens': size, 'overlap_tokens': overlap,
                           'service': document['service'], 'release': document['release'], 'kind': document['kind'],
                           'available_at': document['available_at'], 'title': document['title']})
            if last == len(tokens):
                break
            first = last-overlap
    return result
