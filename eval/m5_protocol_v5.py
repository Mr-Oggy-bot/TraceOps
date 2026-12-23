from copy import deepcopy
from m5_protocol_v4 import PROTOCOL as V4

PROTOCOL = deepcopy(V4)
PROTOCOL.update(version="m5-protocol-v5", metric_version="m5-metrics-v5",
                commitment_version="m5-commitment-v5")
PROTOCOL["causal_grading"] += (
    " Also screen responsibility, breakage, introduction, disruption and explanatory "
    "relations in m5_classify_v5. Route unmatched causal relations for human review.")
