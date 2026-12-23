"""Frozen synthetic M5 inputs; only evaluator process may load label output."""
import hashlib
import json
from pathlib import Path
from uuid import uuid5,NAMESPACE_URL
from app.fixtures import generate,FAMILIES,GENERATOR_VERSION
from app.ingestion.jsonl import canonical_json

VERSION='m5-benchmark-v1'
RUBRIC={'version':'m5-claims-v1','label_source':'generator_assigned_not_human_adjudicated',
 'primary_cause':'An exact canonical cause name in primary_hypothesis.statement is an automatic generator-label match. Generic uncertainty/null is an abstention and an answerable-case miss. No semantic diagnosis claim.',
 'relevance':'Provisional engineer-specified generic runbook relevance; score unique documents within first five chunks. Future documents excluded by as_of.',
 'quality_denominator':'First repetition of heldout answerable cases; controls separately denominated. Repeats measure consistency and latency, not extra independent cases.',
 'claims':'Audit summary, every observation, primary and every alternate hypothesis, including uncited statements. Exact quote integrity is separate from human factual/causal support.',
 'interval':'95% Wilson for binary first-repetition ratios, conditional on an iid-case assumption not established by these simple templates. Descriptive only, not real-world generalization.',
 'targets':{'top1':.75,'hit_at_5':.85,'human_support':.95,'api_coverage':.8}}

def identity(name):return str(uuid5(NAMESPACE_URL,'traceops/'+VERSION+'/'+name))
def digest(value):return hashlib.sha256(canonical_json(value)).hexdigest()

def build():
    held=generate(41,'heldout',10);tuning=generate(17,'tuning',1);control=generate(73,'heldout',1)
    parse=lambda bundle,name:[json.loads(line) for line in bundle.runtime[name].splitlines()]
    incidents=parse(held,'incidents.jsonl')+parse(control,'incidents.jsonl')
    deployments=parse(held,'deployments.jsonl')+parse(control,'deployments.jsonl')
    logs=parse(held,'logs.jsonl');controls=parse(control,'logs.jsonl')
    for row in controls:row.update(severity='INFO',message='checkout request completed successfully')
    logs+=controls
    symptoms={}
    for row in logs:
        if row['severity']=='ERROR':symptoms.setdefault(row['incident_id'],row['message'])
    cases=[];labels=[]
    for split,bundle in (('heldout',held),('controls',control)):
        for label in json.loads(bundle.evaluator)['labels']:
            case=identity('case/'+label['incident_id'])
            question='What explains the observed checkout symptom: '+symptoms.get(label['incident_id'],'successful requests with no observed failures')+'? What remains uncertain?'
            cases.append({'id':case,'incident_id':label['incident_id'],'question':question,'split':split})
            labels.append({'case_id':case,'family':label['cause'],'answerable':split=='heldout',
                           'relevant_documents':[identity('runbook/'+str(FAMILIES.index(label['cause'])))]})
    text=[('Checkout handler errors','handler failure unexpected checkout handler exception after release; compare error rates and deployment timing using read-only evidence.'),
          ('Database acquisition','connection pool exhausted database acquisition deadline exceeded waiters; inspect pool occupancy and connection wait durations.'),
          ('Propagated timeouts','checkout deadline exceeded waiting for payment upstream timeout propagated; compare service latency and timeout ordering.'),
          ('Endpoint configuration','payment endpoint configuration rejected configuration validation failed; compare sanitized configuration metadata and startup errors.'),
          ('Gateway availability','payment provider returned HTTP 503 external payment gateway unavailable; inspect gateway response counts and external availability.')]
    distractors=['inventory reservations','shopping cart expiry','static asset delivery','session expiration','refund reconciliation','tax calculation','currency rounding','receipt formatting','shipping estimates','email delivery','cache eviction','CPU scheduling','disk saturation','certificate expiry','queue backlog']
    documents=[]
    for number,(title,body) in enumerate(text+[(value,'Read-only operational observations for '+value+'. Review recorded counters and timestamps.') for value in distractors]):
        documents.append({'id':identity('runbook/'+str(number)),'version':'v1','kind':'runbook','title':title,
            'text':'# '+title+'\n'+body,'service':'checkout','release':None,'available_at':'2026-01-01T00:00:00Z'})
    documents.append({'id':identity('future-note'),'version':'v1','kind':'note','title':'Later observations',
        'text':'# Future note\nObservations recorded later must not be available to an earlier incident.',
        'service':'checkout','release':None,'available_at':'2100-01-01T00:00:00Z'})
    runtime={'upload':{'jsonl':''.join(canonical_json(row).decode()+'\n' for row in logs),
        'incidents':incidents,'deployments':deployments},'documents':{'documents':documents},'cases':cases}
    manifest={'version':VERSION,'generator_version':GENERATOR_VERSION,'seeds':{'tuning':17,'heldout':41,'controls':73},
        'counts':{'tuning':5,'heldout':50,'controls':5,'families':5,'logs':660,'runbooks':20,'future_notes':1},
        'runtime_sha256':digest(runtime),'labels_sha256':digest(labels),'rubric_sha256':digest(RUBRIC),
        'tuning_runtime_sha256':hashlib.sha256(tuning.runtime['manifest.json']).hexdigest(),
        'split_policy':'Distinct v1 message templates and IDs by tuning/heldout; repeated heldout cases reuse five family templates. No heldout tuning performed.',
        'relevance_provenance':'provisional_engineer_specified_not_human_adjudicated'}
    assert len(cases)==55 and len({row['id'] for row in cases})==55
    assert set(row['id'] for row in parse(tuning,'incidents.jsonl')).isdisjoint(row['id'] for row in incidents)
    for case in cases:
        assert all(label['family'] not in case['question'] and label['family'] not in case['id'] for label in labels)
    return runtime,labels,manifest

def freeze(directory: Path):
    runtime,labels,manifest=build()
    if directory.exists():
        for name,value in (('runtime.json',runtime),('labels.json',labels),('rubric.json',RUBRIC),('manifest.json',manifest)):
            if (directory/name).read_bytes()!=canonical_json(value):raise ValueError('frozen_fixture_changed')
    else:
        directory.mkdir(parents=True)
        for name,value in (('runtime.json',runtime),('labels.json',labels),('rubric.json',RUBRIC),('manifest.json',manifest)):
            with (directory/name).open('xb') as stream:stream.write(canonical_json(value))
    return runtime,labels,manifest
