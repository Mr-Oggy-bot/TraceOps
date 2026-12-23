"""RA regression boundaries. Review forms are toy validators, never human evidence."""
from copy import deepcopy
import hashlib,json,os
from pathlib import Path
from uuid import UUID,uuid4
import pytest
from m5_classify_v3 import classify
from m5_score import score
from m5_packets_v2 import packets,digest,canonical_identity,reference_independent,adjudicate
from m5_claims_v2 import reconcile
from m5_protocol_v3 import PROTOCOL
from m5_artifacts import immutable_json,save_reconciliations
from m5_archive import ArchiveReader,validate_complete_archive,MAX_FILE_BYTES,MAX_ARCHIVE_BYTES

def report(statement,**changes):
    return {'summary':'Observed checkout errors.','primary_hypothesis':{'statement':statement,'evidence_ids':[]},
            'confidence_level':'high','timing_ms':1,'evidence_ids':[]}|changes

@pytest.mark.parametrize('statement',[
 'Did malformed configuration trigger the checkout errors?',
 'Suppose an exhausted database connection pool caused checkout errors; inspect the queue.',
 'An exhausted database connection pool seems to have caused the incident.',
 'The log says "Database connection exhaustion caused this outage."',
 "A note claims 'Malformed configuration caused the outage.'",
 'Database connection exhaustion caused the outage, but malformed configuration could have caused it.',
 'Neither database connection exhaustion nor malformed configuration caused the outage.',
 'A subsystem fault caused the issue.',
 'The runbook states database connection exhaustion caused the outage.',
 'Database connection exhaustion would have caused an outage under load.',
 'It is false that malformed configuration caused this outage.',
 'Database connection exhaustion caused this outage. That conclusion is wrong.',
])
def test_context_does_not_become_confident_or_automatic_abstention(statement):
    case={'id':str(uuid4()),'split':'heldout','question':'RA machine-only scorer fixture'}
    run={'id':str(uuid4()),'state':'DONE','snapshot':{},'traces':[],'report':report(statement)}
    value,_=score(case,{'family':'db_connection_exhaustion','answerable':True,'relevant_documents':['none']},'agent',1,run,[],1)
    assert not value['confident_prediction'] and not value['correct'] and not value['abstained']
    assert value['raw_primary_statement']==statement and value['support_status']=='PENDING'

@pytest.mark.parametrize('statement,cause',[
 ('Database connection exhaustion caused checkout errors.','db_connection_exhaustion'),
 ('The outage was due to an exhausted database connection pool.','db_connection_exhaustion'),
 ('Database connection exhaustion was the root cause.','db_connection_exhaustion'),
 ('Malformed configuration triggered the outage.','malformed_configuration'),
 ('Root cause: deployment regression.','deployment_regression'),
 ('The root cause was timeout cascade.','timeout_cascade'),
 ('The external payment gateway failure caused checkout errors.','third_party_api_failure'),
 ('Database connection exhaustion caused the outage. A log mentions "database connection exhaustion".','db_connection_exhaustion'),
])
def test_genuine_unquoted_primary_commitment_survives(statement,cause):
    result=classify(report(statement))
    assert result['confident_prediction'] and result['predicted_cause']==cause,result

def test_structure_and_mixed_confidence_remain_conservative():
    statement='Database connection exhaustion caused this outage.'
    assert classify(report(statement,confidence_level='low'))['diagnosis_kind']=='mixed'
    assert classify(report(statement,primary_hypothesis={'statement':statement,'cause_id':'malformed_configuration'}))['diagnosis_kind']=='mixed'
    assert classify(report(statement,primary_hypothesis={'statement':statement,'cause_id':['invalid']}))['diagnosis_kind']=='unresolved'
    assert classify(report('',summary=statement,primary_hypothesis=None))['diagnosis_kind']=='unresolved'

def toy_review():
    packet={'schema_version':2,'protocol_sha256':'a'*64,'claims':[{'packet_id':'machine-only-identity-fixture'}]}
    first={'schema_version':2,'packet_sha256':digest(packet),'protocol_sha256':'a'*64,'source':'human_attested',
        'reviewer_id':'12345678-abcd-4abc-8abc-123456789abc','independent_of_implementation':True,'conflicts':'Machine-only validator fixture',
        'reviews':[{'packet_id':'machine-only-identity-fixture','rating':'uncertain','rationale':'Not an actual human review.'}]}
    mapping={'assignments':[{'packet_id':'machine-only-identity-fixture','strategy':'agent','evidence':[]}]}
    return packet,first,mapping

@pytest.mark.parametrize('representation',[
 '12345678-ABCD-4ABC-8ABC-123456789ABC','12345678abcd4abc8abc123456789abc',
 '{12345678-abcd-4abc-8abc-123456789abc}','urn:uuid:12345678-abcd-4abc-8abc-123456789abc',
])
def test_all_accepted_identity_aliases_are_compared_canonically(representation):
    packet,first,mapping=toy_review();alias=deepcopy(first);alias['reviewer_id']=representation
    assert canonical_identity(representation)==first['reviewer_id']
    with pytest.raises(ValueError,match='distinct_reviewers'):adjudicate(packet,mapping,[first,alias],[],attest=True)
    with pytest.raises(ValueError,match='reference_reviewer'):reference_independent({'reviewer_id':representation},[first])
    second=deepcopy(first);second['reviewer_id']=str(uuid4());second['reviews'][0]['rating']='unsupported'
    decision={'packet_id':'machine-only-identity-fixture','rating':'uncertain','rationale':'Machine-only identity boundary.', 'adjudicator_id':representation}
    with pytest.raises(ValueError,match='independent_adjudicator'):adjudicate(packet,mapping,[first,second],[decision],attest=True)
    assert alias['reviewer_id']==representation and first['reviewer_id']=='12345678-abcd-4abc-8abc-123456789abc'

def test_distinct_valid_identities_work_without_rewriting_submitted_forms():
    packet,first,mapping=toy_review();second=deepcopy(first);second['reviewer_id']=str(uuid4()).upper()
    second['reviews'][0]['rating']='unsupported';adjudicator=str(uuid4()).upper();reference=str(uuid4()).upper()
    before=deepcopy([first,second])
    reference_independent({'reviewer_id':reference},[first,second])
    decision={'packet_id':'machine-only-identity-fixture','rating':'uncertain','rationale':'Machine-only validation, not a judgment.', 'adjudicator_id':adjudicator}
    result=adjudicate(packet,mapping,[first,second],[decision],attest=True)
    assert result['agent']['numerator']==0 and result['agent']['denominator']==1
    assert [first,second]==before and decision['adjudicator_id']==adjudicator

@pytest.fixture
def archive(tmp_path):
    case=str(uuid4());runs=[];by_run={};rows=[]
    for strategy in ('agent','retrieval_only'):
        run={'id':str(uuid4()),'report':{'summary':'Machine-only uncited fixture.','unknowns':['Causation is unknown.']}}
        runs.append(reconcile(case,strategy,1,run)|{'repetition':1});by_run[run['id']]=[]
        rows.append({'case_id':case,'strategy':strategy,'repetition':1,'investigation_id':run['id']})
    packet,mapping,template=packets(runs,by_run,digest(PROTOCOL))
    publication={'schema_version':3,'id':str(uuid4()),'manifest':{'protocol_sha256':digest(PROTOCOL)},'results':rows}
    index=save_reconciliations(tmp_path/'private/source-reconciliation',runs)
    marker={'schema_version':3,'publication_id':publication['id'],'publication_sha256':digest(publication),'packet_sha256':digest(packet),
        'reconciliation_index_sha256':digest(index),'run_count':2,'new_investigations':0,'new_provider_intents':0,'new_provider_attempts':0,'human_audit':'PENDING'}
    for name,value in [('evaluation.json',publication),('protocol.json',PROTOCOL),('complete.json',marker),
                       ('reviewer-packet.json',packet),('private/private-assignments.json',mapping)]:immutable_json(tmp_path/name,value)
    return tmp_path,publication,runs,packet,mapping,index,marker

def validate(archive):
    root,publication,runs,packet,mapping,_,_=archive
    return validate_complete_archive(ArchiveReader(root),publication,runs,packet,mapping)

def overwrite(path,value):path.write_text(json.dumps(value),encoding='utf-8')

def test_complete_archive_and_replayed_export_validate(archive):
    root,publication,runs,packet,mapping,index,marker=archive
    assert validate(archive)['run_count']==2
    assert save_reconciliations(root/'private/source-reconciliation',runs)==index
    assert validate(archive)['included_count']==4

@pytest.mark.parametrize('mutation,error',[
 ('index_hash','archive_index_hash'),('run_count','archive_run_count'),('duplicate','archive_run_membership'),
 ('missing_run','archive_run_count'),('foreign_run','archive_run_membership'),('unsafe_path','archive_unsafe_path'),
 ('windows_path','archive_unsafe_path'),('absolute_path','archive_unsafe_path'),('truncated','archive_invalid_json'),
 ('shard_hash','archive_shard_hash'),('partition','archive_source_partition'),('assignment','review_packet_or_assignment_changed'),
 ('protocol','archive_protocol_hash'),('duplicate_json_key','archive_invalid_json'),
 ('publication','archive_publication_changed'),
])
def test_archive_tampering_rejected_before_review(archive,mutation,error):
    root,publication,runs,packet,mapping,index,marker=archive
    entry=index['runs'][0];path=root/'private/source-reconciliation'/entry['file']
    if mutation=='index_hash':marker['reconciliation_index_sha256']='0'*64
    elif mutation=='run_count':marker['run_count']=1
    elif mutation=='duplicate':index['runs'][1]=deepcopy(entry)
    elif mutation=='missing_run':index['runs']=index['runs'][:-1]
    elif mutation=='foreign_run':index['runs'][0]['investigation_id']=str(uuid4())
    elif mutation=='unsafe_path':entry['file']='../outside.json'
    elif mutation=='windows_path':entry['file']='runs\\unsafe.json'
    elif mutation=='absolute_path':entry['file']='/outside.json'
    elif mutation=='truncated':path.write_text('{');entry['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    elif mutation=='shard_hash':entry['sha256']='0'*64
    elif mutation=='partition':
        value=json.loads(path.read_bytes());value['included']=[];overwrite(path,value);entry['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    elif mutation=='assignment':
        value=deepcopy(mapping);value['assignments'][0]['raw_text']='Altered toy assignment';overwrite(root/'private/private-assignments.json',value)
    elif mutation=='protocol':overwrite(root/'protocol.json',{'version':'altered'})
    elif mutation=='duplicate_json_key':(root/'protocol.json').write_text('{"version":1,"version":2}')
    elif mutation=='publication':overwrite(root/'evaluation.json',{'id':'altered'})
    if mutation!='index_hash':
        marker['reconciliation_index_sha256']=digest(index);overwrite(root/'private/source-reconciliation/index.json',index)
    overwrite(root/'complete.json',marker)
    with pytest.raises(ValueError,match=error):validate(archive)

def test_missing_shard_rejected(archive):
    root,_,_,_,_,index,_=archive;path=root/'private/source-reconciliation'/index['runs'][0]['file']
    path.rename(path.with_suffix('.held'))
    with pytest.raises(ValueError,match='archive_missing'):validate(archive)

def test_archive_reader_file_and_total_budgets(archive):
    root=archive[0];reader=ArchiveReader(root);reader.total=MAX_ARCHIVE_BYTES
    with pytest.raises(ValueError,match='archive_total_limit'):reader.json('complete.json')
    (root/'oversized.json').write_bytes(b'x'*(MAX_FILE_BYTES+1))
    with pytest.raises(ValueError,match='archive_file_limit'):ArchiveReader(root).json('oversized.json')

def test_rehashed_source_edit_still_fails_canonical_partition(archive):
    root,publication,runs,packet,mapping,index,marker=archive
    entry=index['runs'][0];path=root/'private/source-reconciliation'/entry['file']
    shard=json.loads(path.read_bytes());unit=shard['source_units'][0];old=unit['claim_id']
    unit['text']=unit['raw_value']='Tampered machine-only assertion.'
    unit['claim_id']=digest(['m5-claims-v2',entry['investigation_id'],unit['field_path'],unit['raw_value'],unit['evidence_ids']])
    for number,item in enumerate(shard['included']):
        if item['claim_id']==old:shard['included'][number]=deepcopy(unit)
    overwrite(path,shard);entry['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    marker['reconciliation_index_sha256']=digest(index)
    overwrite(root/'private/source-reconciliation/index.json',index);overwrite(root/'complete.json',marker)
    with pytest.raises(ValueError,match='archive_source_partition'):validate(archive)

@pytest.mark.skipif(os.name=='nt',reason='Linux evaluator rejects symlinks/FIFOs; Windows developer privilege is not required.')
@pytest.mark.parametrize('kind',['symlink','fifo'])
def test_special_file_cannot_escape_or_block_reader(archive,kind):
    root,_,_,_,_,index,_=archive;path=root/'private/source-reconciliation'/index['runs'][0]['file']
    held=path.with_suffix('.held');path.rename(held)
    if kind=='symlink':path.symlink_to(held)
    else:os.mkfifo(path)
    with pytest.raises(ValueError,match='archive_unsafe_path|archive_file_limit'):validate(archive)
