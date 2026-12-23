"""Conservative clause commitment, independently of evidence support.

Only affirmative, unqualified primary causal clauses establish commitment.
Polarity spans the subject, relation and outcome within sentence/contrast
boundaries. Negative quantifiers deny the proposition; negated or absent
support leaves it unresolved. Quoted/reported data never creates commitment.
This finite lexical grammar defers unsupported syntax; it is not an NLU judge.
"""
import re
VERSION='m5-commitment-v4'
ALIASES={
 'deployment_regression':r'\bdeployment[ _-]regression\b|\b(?:bad|faulty|new) (?:deployment|release)\b',
 'db_connection_exhaustion':r'\bdb_connection_exhaustion\b|\bdatabase connection exhaustion\b|\bconnection pool (?:exhaustion|exhausted)\b|\bexhausted (?:database )?connection pool\b',
 'timeout_cascade':r'\btimeout[ _-]cascade\b|\bpropagat(?:ed|ing) timeouts?\b',
 'malformed_configuration':r'\bmalformed[ _-]configuration\b|\b(?:invalid|bad) (?:endpoint )?configuration\b',
 'third_party_api_failure':r'\bthird[ _-]party[ _-]api[ _-]failure\b|\bexternal (?:payment )?gateway (?:failure|outage)\b'}
RELATION=re.compile(r'\bcaus(?:ed|es|ing)\b|\bdue to\b|\b(?:root )?cause\s*[:=]|\b(?:root )?cause (?:is|was)\b|\b(?:is|was) (?:the )?(?:root )?cause\b|\b(?:led to|resulted from|triggered|attribut(?:ed|able) to)\b',re.I)
ABSTAIN=re.compile(r'\b(?:root cause|cause|causation)\b.{0,35}\b(?:not (?:been )?(?:established|identified|verified|determined)|remains? (?:unknown|unverified|unresolved))\b|\b(?:cannot|unable to) (?:identify|determine|establish) (?:the |a )?(?:root )?cause\b|\bno (?:root )?cause (?:was |has been )?(?:identified|established|determined)\b',re.I)
HEDGE=re.compile(r'\b(?:may|might|could|would|should|must|possibly|possible|perhaps|likely|unlikely|probably|probable|potential(?:ly)?|hypothes(?:is|ize)|suspect(?:ed)?|appears?|seems?|suggests?|consistent with|cannot rule out|not ruled out)\b',re.I)
NEGATED=re.compile(r"\b(?:not|never|no evidence|ruled out|neither|false|incorrect|untrue|didn't|wasn't|isn't|cannot|can't)\b",re.I)
# Shared grammatical polarity classes, independent of cause family.
NEGATIVE_QUANTIFIER=re.compile(r'\b(?:no|none|nothing|nobody|neither|zero)\b|(?<![\w.])0(?:\.0+)?(?![\w.])',re.I)
ABSENCE=re.compile(r'\b(?:without|lack(?:s|ed|ing)?|absence|absent|insufficient|unsupported|unsubstantiated|unproven|unverified)\b',re.I)
EPISTEMIC=re.compile(r'\b(?:evidence|support(?:s|ed|ing)?|proof|indicat(?:e|es|ed|ing|ion)|establish(?:es|ed)?|confirm(?:s|ed|ation)?|demonstrat(?:e|es|ed|ion)|show(?:s|n)?)\b',re.I)
CAUSAL_REFERENCE=re.compile(r'\b(?:diagnosis|claim|assertion|conclusion|hypothesis|cause|causation)\b',re.I)

def polarity(clause):
    hedged=bool(HEDGE.search(clause))
    negative=bool(NEGATED.search(clause) or NEGATIVE_QUANTIFIER.search(clause))
    # Denial of support establishes neither a cause nor its absence.
    if ABSENCE.search(clause) or (negative and EPISTEMIC.search(clause)):return 'unresolved'
    if re.search(r'cannot rule out|not ruled out',clause,re.I):return 'qualified'
    if negative:return 'unresolved' if hedged or re.search(r'\bnot only\b',clause,re.I) else 'denied'
    return 'qualified' if hedged else 'affirmative'

CONDITIONAL=re.compile(r'\b(?:if|unless|whether|assuming|suppos(?:e|ing)|hypothetic(?:al|ally)|provided that|in the event)\b',re.I)
ALTERNATIVE=re.compile(r'\b(?:or|either|alternatively|instead|rather than)\b',re.I)
QUESTION=re.compile(r'^\s*(?:did|does|do|is|are|was|were|can|could|would|should|has|have|what|why|how|whether)\b',re.I)
REPORTED=re.compile(r'\b(?:says?|said|states?|stated|claims?|claimed|reports?|reported|asks?|asked|wrote|according to|example)\b',re.I)
REPUDIATION=re.compile(r'\b(?:that|this|the) (?:claim|assertion|conclusion|diagnosis|hypothesis) (?:is|was) (?:wrong|incorrect|false|unproven|unverified)\b',re.I)
QUOTED=re.compile(r'"[^"\n]*"|“[^”\n]*”|`[^`\n]*`|(?<!\w)\'[^\'\n]+\'(?!\w)')

def codes(text):
    return [code for code,pattern in ALIASES.items() if re.search(pattern,text,re.I)]

def classify(report, *, relations=RELATION):
    base={'diagnosis_kind':'unresolved','diagnosis_attempted':False,'predicted_cause':None,'confident_prediction':False,
          'uncited_confident_assertion':False,'classification_flags':[],'qualified_label_match':False}
    if not isinstance(report,dict) or not report:return base|{'classification_flags':['invalid_or_empty_report']}
    if report.get('status')=='FAILED':return base|{'diagnosis_kind':'execution_failure'}
    primary=report.get('primary_hypothesis') or {}
    if not isinstance(primary,dict):return base|{'classification_flags':['invalid_primary']}
    alternatives=report.get('alternative_hypotheses',[])
    if not isinstance(alternatives,list) or len(alternatives)>8:return base|{'classification_flags':['invalid_alternatives']}
    fields=[('primary',primary.get('statement','')),('summary',report.get('summary',''))]
    for alternative in alternatives:
        if not isinstance(alternative,dict):return base|{'classification_flags':['invalid_alternatives']}
        fields.append(('alternative',alternative.get('statement','')))
    positives=[];primary_positives=[];qualified=[];negatives=[];explicit=False;unparsed=False;attempted=False;flags=[];data_context=[]
    for field,value in fields:
        if not isinstance(value,str) or len(value)>4000:return base|{'classification_flags':['invalid_report_text']}
        quotations=QUOTED.findall(value)
        unquoted=QUOTED.sub(lambda match:' '*len(match.group()),value)
        if REPUDIATION.search(unquoted):unparsed=True;flags.append('repudiated_context')
        field_positive=[]
        for sentence in re.findall(r'[^.!?;\n]+(?:[.!?;\n]+|$)',unquoted):
            found=codes(sentence);relation=bool(relations.search(sentence)) or sentence.strip() in ALIASES
            attempted|=bool(found or relation)
            # Retain modality before removing punctuation/splitting conjunctions.
            if (found or relation or ABSTAIN.search(sentence)) and (
                    '?' in sentence or QUESTION.search(sentence) or CONDITIONAL.search(sentence) or ALTERNATIVE.search(sentence)
                    or re.search(r'["“”`]',sentence)):
                unparsed=True;flags.append('nonassertive_context');continue
            if (found or relation) and REPORTED.search(sentence):
                data_context.append((found,relation,polarity(sentence)));continue
            for clause in re.split(r'\b(?:but|however|although)\b',sentence,flags=re.I):
                found=codes(clause)
                abstain=bool(ABSTAIN.search(clause));explicit|=abstain
                relation=bool(relations.search(clause)) or clause.strip() in ALIASES
                if abstain:continue
                state=polarity(clause)
                if not found:
                    if relation or (CAUSAL_REFERENCE.search(clause) and state in {'unresolved','denied'}):
                        unparsed=True
                    continue
                if state=='unresolved':unparsed=True;flags.append('unresolved_polarity')
                elif state=='denied':negatives+=found
                elif state=='qualified' or field=='alternative' or (field=='primary' and not relation):qualified+=found
                elif relation:
                    positives+=found;field_positive+=found
                    if field=='primary':primary_positives+=found
        for quotation in quotations:
            quoted_codes=codes(quotation)
            if quoted_codes or relations.search(quotation):
                attempted=True
                data_context.append((quoted_codes,bool(relations.search(quotation) or CAUSAL_REFERENCE.search(quotation)),polarity(quotation)))
    # Resolve data across fields after identifying independent author assertions.
    # A quoted name is harmless; conflicting causal data still requires review.
    for found,relation,state in data_context:
        if (not primary_positives or (found and state in {'denied','unresolved'})
                or (relation and (not found or set(found)-set(primary_positives)))):
            unparsed=True;flags.append('quoted_or_reported_causal_data')
    structured=primary.get('cause_id')
    if structured is not None and (not isinstance(structured,str) or structured not in ALIASES):
        return base|{'diagnosis_attempted':attempted,'classification_flags':['invalid_structured_cause']}
    combined=set(positives+qualified)
    if structured is not None and combined and combined!={structured}:flags.append('structured_prose_disagreement')
    if structured is not None and not combined:unparsed=True;flags.append('structured_without_prose_commitment')
    if positives and not primary_positives:unparsed=True;flags.append('summary_without_primary_commitment')
    low=report.get('confidence_level') in {'low','uncertain'}
    conflict=(len(combined)>1 or set(positives+qualified).intersection(negatives)
              or (positives and (qualified or explicit or low)) or 'structured_prose_disagreement' in flags)
    if conflict:kind='mixed'
    elif unparsed:kind='unresolved'
    elif primary_positives:kind='confident_prediction'
    elif qualified:kind='qualified_hypothesis'
    elif explicit:kind='explicit_abstention'
    elif negatives:kind='negated_assertion'
    else:kind='non_causal_text'
    if kind in {'mixed','unresolved'}:flags.append('classification_review_required')
    candidate=next(iter(combined)) if len(combined)==1 and kind not in {'mixed','unresolved'} else None
    confident=kind=='confident_prediction'
    return base|{'diagnosis_kind':kind,'diagnosis_attempted':bool(attempted or structured),
        'predicted_cause':candidate,'confident_prediction':confident,
        'uncited_confident_assertion':confident and not bool(primary.get('evidence_ids')),
        'classification_flags':list(dict.fromkeys(flags))[:8]}
