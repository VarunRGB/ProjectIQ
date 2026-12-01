"""Conservative lexical evidence eligibility and documented experimental signals.

These are claims in a report, never independently executed tests or grade credit.
"""
from __future__ import annotations
import re


def meaningful(text: str, heading: str='', *, research: bool=False) -> bool:
    body=text.strip()
    if heading and body.startswith(heading):body=body[len(heading):].strip()
    words=re.findall(r'\b[^\W\d_][\w-]*\b',body,re.UNICODE)
    distinct=len(set(w.casefold() for w in words))
    if len(words)>=8 and distinct>=5 and len(body)>=35:
        return True
    # A concise cited claim may be substantive. Only research candidates use
    # this exception; native reference identity/relevance/linkage is unchanged.
    if not research or len(words)<5 or distinct<5 or len(body)<25:
        return False
    if re.search(r'bibliograph|references|works cited',heading,re.I):
        return False
    citation=re.search(r"\[\s*\d+(?:\s*[,;\u2013-]\s*\d+)*\s*\]|\([A-Z][^\n()]{1,70},\s*(?:19|20)\d{2}[a-z]?\)|\b[A-Z][\w\x27-]+(?:\s+et al\.|\s+and\s+[A-Z][\w\x27-]+)?\s*\((?:19|20)\d{2}[a-z]?\)",body)
    relation=re.search(r"\b(?:supports?|informs?|describes?|proposes?|demonstrates?|shows?|compares?|evaluates?|investigates?|uses?|provides?|extends?|adapts?|motivates?|reports?|finds?|establishes?|applies?|introduces?)\b",body,re.I)
    return bool(citation and relation)


_CONTEXT=re.compile(r'experiment|evaluation|validation|test|results|discussion|ablation|benchmark|methodology',re.I)
_EXPERIMENT=re.compile(r'\b(?:ablation|baseline|held[- ]out|validation set|test set|cross[- ]validation|confusion matrix|confusion matrices|benchmark|experiment(?:s|al)?)\b',re.I)
_ACTION=re.compile(r'\b(?:trained|tested|evaluated|compared|measured|computed|reverted|switched|removed|disabled|enabled|used|applied|assessed|ran|conducted|performed|split|varied|increased|decreased|reduced)\b',re.I)
_MEASURE=re.compile(r'\b(?:mAP(?:@\d+(?:\.\d+)?)?|precision|recall|accuracy|f1(?:[- ]score)?|false positives?|false negatives?|misclassifications?|confusion matr(?:ix|ices)|loss|latency|error rate|rmse|mae|auc|iou|fps|throughput)\b',re.I)
_RESULT=re.compile(r'\b(?:result(?:s|ed)?|observed|show(?:s|ed|n)?|reported|measured|achieved|increased|decreased|reduced|improved|failed|remained|versus|compared|Table\s+\d+|Figure\s+\d+)\b|\d+(?:\.\d+)?\s*%',re.I)
_NEGATIVE=re.compile(r'\b(?:false positives?|false negatives?|misclassif\w*|failure modes?|zero recall|failed|incorrect predictions?|error analysis|underperform\w*)\b',re.I)
_LIMIT=re.compile(r'\b(?:drawbacks?|limitations?|generalization|generalisation|remains? ambiguous|not (?:implemented|evaluated|tested)|no solutions? for)\b',re.I)


def experimental_facts(items):
    """Return cited empirical-validation signals only with action + metric + result.

    A bare claim 'we use ML', a future experiment, or a list of metrics is insufficient.
    Reported results are distinct from actual runtime evidence.
    """
    scenarios=[];negative=[];limitations=[]
    for e in items:
        t=' '.join(e.text.split());h=str(e.data.get('section',''))
        if not meaningful(t,h):continue
        if _CONTEXT.search(h) and _EXPERIMENT.search(t) and _ACTION.search(t) and _MEASURE.search(t) and _RESULT.search(t):
            scenarios.append(e.id)
            if _NEGATIVE.search(t):negative.append(e.id)
        if _LIMIT.search(t) and (_CONTEXT.search(h) or 'future' in h.lower()):limitations.append(e.id)
    return {'test_scenarios':scenarios,'negative_checks':negative,'limitations':limitations}


RECOVERY_GUIDANCE={
    'RESEARCH_CONFLICT_CITATION_REQUIRED':'Cite a verified linked positive source AND a conflicting source, not one instead of the other.',
    'RESEARCH_CONFLICT_DISCLOSURE_REQUIRED':'Name the DOI or metadata discrepancy in the limitation and explain that faculty review is needed.',
    'REPORT_DIVERSITY_REQUIRED':'Select the required distinct evidence groups, not multiple aliases from one group.',
    'VAGUE_UNSUPPORTED_LIMITATION':'Identify the concrete documented component, result or uncertainty. Do not claim unnamed missing components or users.',
    'RUBRIC_DESCRIPTOR_REPEATED_AS_FEEDBACK':'Describe actual features or measured results from the selected excerpts and a specific gap. Do not copy an achievement descriptor.',
    'UNSPECIFIED_MISSING_COMPONENTS':'Do not claim that components are missing unless you identify the specific component required by this criterion and cite evidence establishing its absence. Describe the documented components and a specific uncertainty in the selected evidence. If no grounded limitation can be stated, choose D.',
    'DESIGN_CITATION_NOT_SUBSTANTIVE':'Cite an actual component, data flow, interface or model architecture excerpt, not a generic assertion or caption.',
    'TEST_PLAN_CITATION_REQUIRED':'Cite a documented test or experimental validation signal. Distinguish reported experiments from independently executed tests.',
    'NEGATIVE_CHECK_CONTRADICTION':'Do not say negative checks are absent where the supplied evidence documents them.',
    'LIMITATION_CONTRADICTION':'Do not claim limitations are absent where supplied evidence documents them.',
    'TEST_STRATEGY_CONTRADICTION':'Describe documented validation and specific remaining uncertainty rather than denying existing evidence.',
    'VERIFIED_RELEVANT_SOURCE_CITATION_REQUIRED':'Cite a verified, relevant and linked native source record; do not invent a publication.',
}
