import json
import os
import copy
from uuid import uuid4
import httpx
from tests.integration.test_runtime import upload
from app.worker import claim,publish


def test_nested_key_order_idempotency_conflict():
    with httpx.Client(base_url=os.environ["API_URL"],timeout=15) as c:
        response=c.post('/api/v1/session',headers={'X-Bootstrap-Secret':os.environ['BOOTSTRAP_SECRET']})
        assert response.status_code==200
        c.headers['Authorization']='Bearer '+response.json()['access_token']
        original=upload(122); reordered=copy.deepcopy(original)
        reordered['incidents'][0]=dict(reversed(list(original['incidents'][0].items())))
        assert original==reordered
        key=str(uuid4())
        first=c.post('/api/v1/ingest/logs',json=original,headers={'Idempotency-Key':key})
        second=c.post('/api/v1/ingest/logs',json=reordered,headers={'Idempotency-Key':key})
        assert first.status_code==202 and second.status_code==409
        assert publish(claim())
        print(json.dumps({'probe':'idempotency_key_order','equal_validated_data':True,'codes':[202,409]}))


def test_malformed_credentials_rejected():
    with httpx.Client(base_url=os.environ['API_URL'],timeout=15) as c:
        codes=[c.get('/api/v1/jobs/'+str(uuid4()),headers={'Authorization':header}).status_code
               for header in ('','Basic invalid','Bearer','Bearer unknown')]
        assert codes==[401]*4
        print(json.dumps({'probe':'malformed_credentials','codes':codes}))
