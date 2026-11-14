"""Safe diagnostics for an isolated failing worker (no SQL/input dumps)."""
from app.db import engine
from app.worker import publish
from sqlalchemy import text
import json
with engine('admin').connect() as c:
    states=c.execute(text('SELECT state,generation,count(*) FROM jobs GROUP BY state,generation')).all()
print(json.dumps({'states':[list(row) for row in states]}))
with engine('worker').connect() as c:
    row=c.execute(text("SELECT * FROM jobs WHERE state='RUNNING' AND lease_until>now() LIMIT 1")).mappings().first()
if row:
    try:
        print(json.dumps({'publish':publish(dict(row))}))
    except Exception as exc:
        original=getattr(exc,'orig',None)
        message=str(original)
        markers=[item for item in ('permission denied','immutable_job','invalid_job_transition','invalid_dataset_transition','immutable_dataset','dataset_not_owned','statement timeout','syntax error') if item in message]
        print(json.dumps({'type':type(exc).__name__,'driver':type(original).__name__,'sqlstate':getattr(original,'sqlstate',None),'markers':markers}))
