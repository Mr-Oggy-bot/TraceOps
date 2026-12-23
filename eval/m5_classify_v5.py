"""Additional causal relations, with the complete v4 polarity and data rules."""
import re

from m5_classify_v4 import RELATION, classify as classify_v4

VERSION = "m5-commitment-v5"
RELATIONS = re.compile(
    RELATION.pattern + r"|\b(?:responsible for|broke|breaks|introduced|introduces|because(?: of)?|"
    r"resulted in|brought down|knocked out|disrupted|stemmed from|owing to)\b", re.I)


def classify(report):
    # A relation without a recognized cause remains unresolved for review.
    return classify_v4(report, relations=RELATIONS)
