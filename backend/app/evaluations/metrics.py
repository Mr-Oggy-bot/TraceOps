"""Version m5-metrics-v1. No labels, grading heuristics or inference here."""
import math

def ratio(numerator,denominator,*,wilson=False):
    value=numerator/denominator if denominator else None
    interval=None
    if denominator and wilson:
        z=1.959963984540054;center=(value+z*z/(2*denominator))/(1+z*z/denominator)
        radius=z*math.sqrt(value*(1-value)/denominator+z*z/(4*denominator**2))/(1+z*z/denominator)
        interval=[max(0,min(value,center-radius)),min(1,max(value,center+radius))]
    return {'numerator':numerator,'denominator':denominator,'value':value,'interval_95':interval}

def percentile(values,fraction):
    if not values:return 0.0
    values=sorted(values);return values[max(0,math.ceil(fraction*len(values))-1)]

def aggregate(results,*,human=None):
    answer={}
    for strategy in ('agent','retrieval_only'):
        rows=[row for row in results if row['strategy']==strategy]
        primary=[row for row in rows if row['repetition']==1 and row['split']=='heldout']
        controls=[row for row in rows if row['repetition']==1 and row['split']=='controls']
        claims=[row for row in rows if row['repetition']==1]
        groups={}
        for row in rows:groups.setdefault(row['case_id'],[]).append(row)
        repeated=[group for group in groups.values() if len(group)>1]
        answer[strategy]={
          'top1_generator_agreement':ratio(sum(row['correct'] for row in primary),len(primary),wilson=True),
          'hit_at_5':ratio(sum(row['hit_at_5'] for row in primary),len(primary),wilson=True),
          'set_recall_at_5':ratio(sum(row['set_recall_at_5'] for row in primary),len(primary)),
          'mrr':ratio(sum(row['reciprocal_rank'] for row in primary),len(primary)),
          'citation_coverage':ratio(sum(row['cited_claims'] for row in claims),sum(row['substantive_claims'] for row in claims)),
          'human_citation_support':(human or {}).get(strategy,ratio(0,0)),
          'abstention':ratio(sum(row['abstained'] for row in primary),len(primary),wilson=True),
          'controls_abstention':ratio(sum(row['abstained'] for row in controls),len(controls),wilson=True),
          'repeat_consistency':ratio(sum(len({(r['status'],r['predicted_cause'],r['hit_at_5']) for r in group})==1 for group in repeated),len(repeated)),
          'citation_integrity_errors':sum(row['citation_integrity_errors'] for row in rows),
          'error_count':sum(any(code in row['error_categories'] for code in ('execution_failure','tool_error','citation_error')) for row in rows),
          'p50_ms':percentile([row['elapsed_ms'] for row in rows],.5),'p95_ms':percentile([row['elapsed_ms'] for row in rows],.95),
          'api_p50_ms':percentile([row['api_ms'] for row in rows],.5),'api_p95_ms':percentile([row['api_ms'] for row in rows],.95),
          'peak_child_rss_mib':max((row['peak_child_rss_mib'] for row in rows),default=0),
          'input_bytes_upper_bound':sum(row['input_bytes_upper_bound'] for row in rows),
          'output_bytes_upper_bound':sum(row['output_bytes_upper_bound'] for row in rows),
          'external_calls':0,'reserved_usd':'0','retrieval_hits':sum(row['retrieval_hits'] for row in rows),'retrieval_requests':len(rows)}
    return answer
