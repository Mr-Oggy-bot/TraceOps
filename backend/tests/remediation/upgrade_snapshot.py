"""Read-only fingerprints: never prints evidence, payloads or credentials."""
import hashlib
import json
from sqlalchemy import text
from app.db import engine
from app.ingestion.jsonl import canonical_json
result={}
with engine('admin').connect() as c:
    for table in ('jobs','incidents','deployments','log_events'):
        column='payload' if table=='jobs' else 'data'
        rows=c.execute(text(f'SELECT id,{column} FROM {table} ORDER BY id')).all()
        result[table+'_count']=len(rows)
        digest=hashlib.sha256()
        for identity,value in rows:
            digest.update(str(identity).encode()); digest.update(canonical_json(value))
        result[table+'_hash']=digest.hexdigest()
    result['canonical_total']=sum(len(canonical_json(row[0])) for row in c.execute(text('SELECT payload FROM jobs')))
    present=c.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name='jobs' AND column_name='canonical_bytes'")).first()
    if present: result['charged_total']=int(c.execute(text('SELECT sum(canonical_bytes) FROM jobs')).scalar() or 0)
print(json.dumps(result,sort_keys=True))
