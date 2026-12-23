"""Versioned RA commitment/identity/archive policy; v2 is unchanged."""
from copy import deepcopy
from m5_protocol_v2 import PROTOCOL as V2
PROTOCOL=deepcopy(V2)
PROTOCOL.update({
 'version':'m5-protocol-v3','metric_version':'m5-metrics-v3','commitment_version':'m5-commitment-v3',
 'causal_grading':'Preserve sentence interrogative/conditional context and quoted-data boundaries before clause analysis. Reported speech, counterfactuals, qualification, alternatives, incompatible structured prose, negation and unresolved interpretation never earn confident-correct credit. Only an unambiguous unquoted primary assertion can be a confident prediction. Explicit abstention is separate from unresolved language.',
 'review_identity':'Compare parsed canonical UUID identities across both reviewers, adjudicators and reference reviewers; retain raw forms. Distinct UUIDs do not establish distinct or independent people.',
 'complete_archive':'Before review validation/publication, check publication/packet/index bindings, exact run membership/count, bounded safe-path shards, every shard hash, full canonical source partitions and exact assignments. At most 8 MiB/file and 64 MiB/archive.'})
