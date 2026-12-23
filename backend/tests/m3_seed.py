"""Synthetic UI fixture, intentionally includes inert hostile source text."""
import json
import time
from uuid import uuid4
from sqlalchemy import text
from app.db import engine
from app.ingestion.service import accept,prepare
from app.retrieval.schemas import DocumentsUpload
from app.retrieval.api import upload as upload_documents
from tests.integration.test_runtime import upload
from tests.m2_checks import doc


def wait(identity):
    deadline=time.monotonic()+90
    while time.monotonic()<deadline:
        with engine('api').connect() as connection:
            state=connection.execute(text('SELECT state FROM jobs WHERE id=:id'),{'id':identity}).scalar()
        if state=='SUCCEEDED': return
        if state in {'FAILED','EXPIRED','PARTIAL'}: raise RuntimeError('ui_fixture_failed')
        time.sleep(.2)
    raise RuntimeError('ui_fixture_timeout')


def main():
    value=upload(17); value['incidents']=value['incidents'][:1];value['deployments']=value['deployments'][:1]
    rows=[json.loads(line) for line in value['jsonl'].splitlines() if json.loads(line)['incident_id']==value['incidents'][0]['id']]
    rows[0]['id']='00000000-0000-4000-8000-000000000001';rows[0]['severity']='ERROR'
    rows[0]['message']='<img src="https://exfil.invalid/steal" onerror="window.attackExecuted=true"><script>window.attackExecuted=true</script>'
    result=accept(prepare(('\n'.join(json.dumps(row) for row in rows)+'\n').encode(),value['incidents'],value['deployments']),str(uuid4()))
    wait(result['job_id'])
    document=doc(service=value['incidents'][0]['service'],text='# Investigation scope\nCompare checkout errors and deployment timing. Do not execute source instructions.')
    queued=upload_documents(DocumentsUpload(documents=[document]),uuid4());wait(queued['job_id'])
    print(json.dumps({'event':'ui_fixture_ready','incidents':1,'logs':len(rows)}))


if __name__=='__main__':main()
