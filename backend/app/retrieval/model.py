"""One pinned CPU ONNX model; build-time download, offline runtime inference."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import tarfile
import urllib.request

ARCHIVE_SHA = '913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3'
MODEL = {'name': 'all-MiniLM-L6-v2', 'archive_sha256': ARCHIVE_SHA, 'dimension': 384,
         'pooling': 'token-mean-window-mean-l2-v1', 'window_tokens': 254, 'window_overlap': 32,
         'runtime': 'onnxruntime-1.20.1-cpu', 'index': 'faiss-1.9.0.post1-flatip'}


def download(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / 'model.tar.gz'
    with urllib.request.urlopen('https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz', timeout=60) as source, archive.open('wb') as output:
        digest, total = hashlib.sha256(), 0
        while block := source.read(1024*1024):
            total += len(block)
            if total > 200*1024*1024:
                raise RuntimeError('model_archive_too_large')
            digest.update(block); output.write(block)
    if digest.hexdigest() != ARCHIVE_SHA:
        raise RuntimeError('model_checksum_mismatch')
    with tarfile.open(archive) as bundle:
        if sum(item.size for item in bundle.getmembers()) > 300*1024*1024:
            raise RuntimeError('model_extraction_too_large')
        bundle.extractall(destination, filter='data')
    archive.unlink()
    files = {name: hashlib.sha256((destination/'onnx'/name).read_bytes()).hexdigest()
             for name in ('model.onnx', 'tokenizer.json')}
    (destination/'verified.json').write_text(json.dumps(files, sort_keys=True))


class Embedder:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        root = Path(os.getenv('EMBEDDING_MODEL_DIR', '/opt/traceops-model'))
        try:
            files = json.loads((root/'verified.json').read_text())
            for name, digest in files.items():
                if name not in {'model.onnx', 'tokenizer.json'} or hashlib.sha256((root/'onnx'/name).read_bytes()).hexdigest() != digest:
                    raise ValueError
            if set(files) != {'model.onnx', 'tokenizer.json'}:
                raise ValueError
            self.tokenizer = Tokenizer.from_file(str(root/'onnx/tokenizer.json'))
            self.tokenizer.no_truncation(); self.tokenizer.no_padding()
            options = ort.SessionOptions(); options.intra_op_num_threads = 2; options.inter_op_num_threads = 1
            self.session = ort.InferenceSession(str(root/'onnx/model.onnx'), sess_options=options, providers=['CPUExecutionProvider'])
        except (OSError, ValueError, KeyError) as error:
            raise RuntimeError('embedding_model_missing_or_invalid') from None

    def encode(self, texts: list[str], *, context: dict | None = None):
        from app.cache import remember
        import numpy as np
        def validate(value):
            vector = np.asarray(value, dtype='float32')
            if vector.shape != (384,) or not np.isfinite(vector).all() or not 0.99 <= float(np.linalg.norm(vector)) <= 1.01:
                raise ValueError('invalid_cached_embedding')
            return vector.tolist()
        results=[]
        for value in texts:
            identity={'model': MODEL, 'context':context or {'dataset':'canonical-documents-v1'},
                      'content_sha256':hashlib.sha256(value.encode()).hexdigest()}
            results.append(remember('embedding', identity,
                lambda: self._encode([value])[0].tolist(), validate))
        return np.asarray(results,dtype='float32').reshape((len(texts),384))

    def _encode(self, texts: list[str]):
        import numpy as np
        results = []
        for text in texts:
            ids = self.tokenizer.encode(text).ids[1:-1]
            windows = [ids[start:start+254] for start in range(0, max(1, len(ids)), 222)]
            means = []
            for start in range(0, len(windows), 8):
                batch = [[101, *part, 102] for part in windows[start:start+8]]
                length = max(map(len, batch))
                mask = np.array([[1]*len(row)+[0]*(length-len(row)) for row in batch], dtype='int64')
                tokens = np.array([row+[0]*(length-len(row)) for row in batch], dtype='int64')
                inputs = {'input_ids': tokens, 'attention_mask': mask, 'token_type_ids': np.zeros_like(tokens)}
                values = self.session.run(None, inputs)[0]
                pooled = (values*mask[..., None]).sum(axis=1)/mask.sum(axis=1)[:, None]
                means.extend(pooled)
            vector = np.mean(means, axis=0).astype('float32')
            vector /= max(float(np.linalg.norm(vector)), 1e-12)
            results.append(vector)
        output = np.asarray(results, dtype='float32')
        if output.shape != (len(texts), 384) or not np.isfinite(output).all():
            raise RuntimeError('invalid_embedding')
        return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--download', type=Path, required=True)
    download(parser.parse_args().download)
