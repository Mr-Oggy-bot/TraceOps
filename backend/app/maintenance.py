"""Operator-only derived index retention. Never exposed as an agent/API tool."""
from __future__ import annotations
import argparse
import json
import shutil
from sqlalchemy import text
from app.db import engine
from app.retrieval.index import index_root


def derived(apply=False):
    root=index_root().resolve()
    with engine('admin').begin() as connection:
        # Admission and claims serialize with maintenance. Applying requires no
        # active/queued job, so publication cannot race reference inspection.
        connection.execute(text('SELECT pg_advisory_xact_lock(7002)'))
        connection.execute(text('SELECT pg_advisory_xact_lock(7003)'))
        active=connection.execute(text("SELECT count(*) FROM jobs WHERE state IN ('QUEUED','RUNNING')")).scalar()
        if apply and active: raise RuntimeError('maintenance_requires_drained_queue')
        pinned=set(connection.execute(text('SELECT c.manifest->>\'path\' FROM corpora c JOIN corpus_head h ON h.corpus_id=c.id')).scalars())
        pinned.update(connection.execute(text("SELECT c.manifest->>'path' FROM corpora c JOIN jobs j ON c.id::text=j.payload->>'corpus_id' WHERE j.state IN ('QUEUED','RUNNING')")).scalars())
        paths=list(root.glob('*/*'))
        if len(paths)>4096: raise RuntimeError('derived_inventory_limit')
        removable=[]
        for path in paths:
            # Verify resolved absolute deletion target, excluding symlink parents.
            if path.is_symlink() or path.parent.is_symlink() or not path.is_dir(): continue
            resolved=path.resolve()
            if resolved.parent.parent!=root: raise RuntimeError('unsafe_derived_path')
            relative=resolved.relative_to(root).as_posix()
            if relative in pinned: continue
            removable.append(relative)
            if apply: shutil.rmtree(resolved)
        return {'applied':apply,'pinned':sorted(pinned),'removable':sorted(removable),'outstanding_jobs':active}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true')
    print(json.dumps(derived(parser.parse_args().apply),sort_keys=True))
