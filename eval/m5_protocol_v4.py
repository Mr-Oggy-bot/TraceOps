"""Follow-up commitment policy. Historical V2/V3 protocol objects are unchanged."""
from copy import deepcopy
from m5_protocol_v3 import PROTOCOL as V3
PROTOCOL=deepcopy(V3)
PROTOCOL.update({
 'version':'m5-protocol-v4','metric_version':'m5-metrics-v4','commitment_version':'m5-commitment-v4',
 'causal_grading':'Only an affirmative, unqualified independent primary causal clause establishes commitment. Polarity spans its subject, relation and outcome within sentence/contrast boundaries. Negative quantifiers deny the clause; absent or negated evidence/support leaves interpretation unresolved. Questions, conditionals, alternatives, qualification, repudiation and contradictory author commitments do not earn confident credit. Collect quoted/reported data separately across fields: it cannot create commitment or erase a genuine independent primary assertion merely by mentioning a cause. A conflicting quoted/reported causal proposition remains reviewable. Unresolved interpretation is never automatic abstention; human evidential support remains separate and pending.'})
