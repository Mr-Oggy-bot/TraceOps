"""Additive v3 commitment-policy publication; historical schemas stay readable."""
from typing import Literal
from app.evaluations.v2 import ManifestV2,PublicationV2

class ManifestV3(ManifestV2):
    # Same serialization/metric fields; explicitly version changed grading.
    metric_version: Literal['m5-metrics-v3','m5-metrics-v4','m5-metrics-v5']='m5-metrics-v3'

class PublicationV3(PublicationV2):
    schema_version: Literal[3]=3
    manifest: ManifestV3
