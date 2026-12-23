"""Frozen measurement policy; reference benchmark/labels remain v1 unchanged."""
PROTOCOL={
 'version':'m5-protocol-v2','metric_version':'m5-metrics-v2','rubric_version':'m5-claims-v2',
 'unit':'Each occurrence of a claim-bearing report leaf, retaining exact value and field path. Do not deduplicate occurrences across records/evidence.',
 'include':['summary','observation text','primary/alternative statements','contradiction notes','all unknown/uncertainty prose','unexpected prose fields; fail open into review, not exclusion'],
 'exclude':{'provenance':'IDs, hashes, schema/model/tool versions and explicit citation references are identity metadata.',
   'measurements':'Execution states, timings, usage/cache/resource counters and verifier flags are machine-audited metadata.',
   'quotation_backing':'Observation quote duplicates its reviewed observation text and is retained as source context.',
   'event_projection':'Timeline timestamp/evidence pointer is a mechanically checked source projection, retained as context.',
   'verification_action':'Only the three exact frozen imperative verification instructions are excluded. Unexpected step prose is reviewed.'},
 'causal_grading':'A cause identifier is distinct from commitment and evidential support. Explicit uncertainty without a cause is abstention; missing canonical label alone is not. Unsupported syntax/conflicts require review.',
 'correctness':'Confident, unambiguous primary predictions matching frozen reference family receive automatic label agreement; qualified matches are separately recorded, not full-credit diagnoses.',
 'support':'PENDING until real blinded claim review. A citation or confident assertion does not establish causal support.',
 'human_ratings':{'supported':'The cited evidence supports the entire claim at its stated strength and scope; causal attribution requires causal evidence, not only timing/correlation.',
   'unsupported':'Evidence contradicts or does not support the claim at its stated strength, or the claim lacks a required citation.',
   'uncertain':'Available material or context is insufficient to resolve support. Remains in denominator; never treated as supported.'},
 'adjudication':'Retain original responses and conflicts. An identified independent adjudicator records final rating/reason. Unresolved conflicts block complete review; no selective omission.',
 'blinding':'Claim packets omit strategy, reference family/correctness, case/run/dataset IDs and original evidence IDs. UUID identifiers in displayed prose/excerpts are redacted to an opaque marker; private mappings and canonical evidence retain exact originals/hashes. Semantic wording is retained. Style may suggest an arm; perfect blinding is not asserted.',
 'review_assignment':'All first-repetition included occurrences require two distinct human reviewers independent of implementation. Disagreements require a third adjudicator. No assignments or judgments are fabricated. Reference labels/relevance require separate identified human signoff.'}
