"""Commitment contracts, not human review or evidence-support judgments."""
import pytest
from m5_classify_v4 import classify,VERSION
from m5_score import score
from m5_protocol_v4 import PROTOCOL
from tests.test_m5_ra_fixes import report

FAMILIES=[('deployment regression','deployment_regression'),
 ('database connection exhaustion','db_connection_exhaustion'),('timeout cascade','timeout_cascade'),
 ('malformed configuration','malformed_configuration'),('external payment gateway failure','third_party_api_failure')]

@pytest.mark.parametrize('cause,family',FAMILIES)
@pytest.mark.parametrize('template',[
 'No {cause} caused checkout failures.',
 '{cause} caused zero failed payments.',
 '{cause} caused 0 failed checkouts.',
 'There is no evidence that {cause} caused the incident.',
 'The evidence is insufficient to establish that {cause} caused the outage.',
 'Nothing demonstrates that {cause} triggered the outage.',
 'The investigation lacks support for {cause} as the root cause.',
 'Without evidence, {cause} caused the checkout errors.',
])
def test_negative_and_unsupported_clauses_cannot_earn_credit(cause,family,template):
 statement=template.format(cause=cause)
 value,_=score({'id':'00000000-0000-4000-8000-000000000001','split':'heldout','question':'Machine-only polarity fixture'},
  {'family':family,'answerable':True,'relevant_documents':['none']},'agent',1,
  {'id':'00000000-0000-4000-8000-000000000002','state':'DONE','snapshot':{},'traces':[],'report':report(statement)},[],1)
 assert not value['correct'] and not value['confident_prediction'] and not value['abstained']
 assert value['raw_primary_statement']==statement and value['support_status']=='PENDING'

@pytest.mark.parametrize('cause,family',FAMILIES)
@pytest.mark.parametrize('template',['{cause} caused checkout failures.','Checkout failures resulted from {cause}.'])
def test_affirmative_primary_clauses_survive(cause,family,template):
 result=classify(report(template.format(cause=cause)))
 assert result['confident_prediction'] and result['predicted_cause']==family

@pytest.mark.parametrize('cause,family',FAMILIES)
def test_qualified_candidates_are_preserved(cause,family):
 result=classify(report(f'{cause} may have caused checkout failures.'))
 assert result['diagnosis_kind']=='qualified_hypothesis' and result['predicted_cause']==family
 assert not result['confident_prediction']

@pytest.mark.parametrize('statement',[
 'No deployment regression caused this outage; database connection exhaustion caused it.',
 'Database connection exhaustion caused checkout errors. No deployments failed.',
 'Database connection exhaustion caused checkout errors, but no malformed configuration caused them.',
])
def test_negative_scope_stops_at_independent_clause_boundaries(statement):
 result=classify(report(statement));assert result['confident_prediction'] and result['predicted_cause']=='db_connection_exhaustion'

@pytest.mark.parametrize('context',[
 'The note contains "database connection exhaustion".',
 'The note contains "malformed configuration".',
 'A runbook states that database connection exhaustion caused checkout failures.',
])
def test_data_context_does_not_erase_independent_primary(context):
 result=classify(report('Database connection exhaustion caused checkout failures.',summary=context))
 assert result['confident_prediction'] and result['predicted_cause']=='db_connection_exhaustion'

@pytest.mark.parametrize('statement,context',[
 ('"Database connection exhaustion caused the outage."','Observed failures.'),
 ('The runbook states database connection exhaustion caused the outage.','Observed failures.'),
 ('Database connection exhaustion caused the outage.','"Malformed configuration caused the outage."'),
 ('Database connection exhaustion caused the outage.','That diagnosis was unverified.'),
 ('Database connection exhaustion caused the outage, but no evidence confirms that diagnosis.','Observed failures.'),
 ('Database connection exhaustion caused the outage.','Those findings do not support this diagnosis.'),
 ('Database connection exhaustion caused the outage.','"No database connection exhaustion caused this outage."'),
 ('Database connection exhaustion caused the outage.','"Database connection exhaustion did not cause the outage."'),
 ('Database connection exhaustion caused the outage.','A note states no database connection exhaustion caused this outage.'),
])
def test_quoted_only_conflicts_and_missing_support_remain_unresolved(statement,context):
 result=classify(report(statement,summary=context))
 assert not result['confident_prediction'] and result['diagnosis_kind']!='explicit_abstention'

def test_version_is_explicit_without_changing_claim_rubric():
 assert VERSION==PROTOCOL['commitment_version']=='m5-commitment-v4'
 assert PROTOCOL['metric_version']=='m5-metrics-v4' and PROTOCOL['rubric_version']=='m5-claims-v2'
