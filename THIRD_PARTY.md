# Third-party software and data

This source preview includes build instructions, dependency declarations, synthetic examples and screenshots of the TraceOps demo. The [project license](LICENSE) covers TraceOps material. Downloads retain their own licenses. No dependency bundles, model weights, font files, rendered PDFs or container images accompany this source release.

## What setup downloads

- The [Python runtime lock](backend/requirements.lock) includes FastAPI, SQLAlchemy, LangGraph, NumPy, FAISS, ONNX Runtime, ReportLab and other dependencies. Preserve package notices. Check the LGPL terms for Psycopg and its binary and pool packages, and file-level MPL terms for certifi, tqdm and meteorjson when redistributing.
- The [UI lock](frontend/package-lock.json) includes Next.js and React (MIT), TypeScript (Apache-2.0), platform-specific Sharp and libvips packages (including LGPL components) and [Can I use data](https://caniuse.com/) via caniuse-lite ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). The lock references the upstream data without local changes.
- The [community stack](infrastructure/community.yml) uses PostgreSQL 17.2 and Redis 7.4.2 Alpine. [Redis 7.4 server terms](https://redis.io/legal/licenses/) offer RSALv2 or SSPLv1. The Python Redis client is a separate package.
- The [CPU model downloader](backend/app/retrieval/model.py) checks the SHA-256 of Chroma’s ONNX archive for [sentence-transformers/all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2). The model card lists Apache-2.0. Check the converted weights and tokenizer separately before redistribution.
- The [PDF renderer](backend/app/investigations/pdf_renderer.py) uses Bitstream Vera from ReportLab. Consult the font license and preserve applicable notices if sharing embedded or standalone fonts.
- The [verification image](backend/Dockerfile.m6-verification) adds [test dependencies](backend/requirements-test.lock), pypdf and [PyMuPDF](https://pypi.org/project/PyMuPDF/1.28.2/) (AGPLv3 or commercial terms). Playwright and Chromium run in a [separate test image](frontend/Dockerfile.test).

Before shipping builds, review the actual platform artifacts, including base layers, native libraries, fonts and browser components. Carry their license texts, notices, attribution, modification records and applicable source or relinking provisions. This guide identifies dependencies and does not grant rights to redistribute them.
