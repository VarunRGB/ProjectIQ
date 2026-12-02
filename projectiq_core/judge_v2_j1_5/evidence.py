"""Conservative diagnostic resolutions and independent NLI candidate. No grades.
NLI scores are fallible model outputs, never proof or eligibility overrides.
"""
from __future__ import annotations
import copy, math
from projectiq_core.judge_v2_j1_4.evidence import dimensions, validate, response_schema, digest, REPORT_ONLY, PLAN

THRESHOLD = .85
MARGIN = .20
# Hypotheses express presence of a fact, not its quality; no fixture vocabulary.
HYPOTHESES = {
 'problem': ('The text states the project problem, need or purpose.', 'The text explicitly says the project problem is unspecified.'),
 'users': ('The text identifies the people who use or are affected by the project.', 'The text explicitly says the project users are not identified.'),
 'objectives': ('The text describes a goal or intended functionality of the project.', 'The text explicitly says the project objectives are unspecified.'),
 'measurable': ('The text states an observable acceptance target for the project.', 'The text explicitly says measurable project objectives are unspecified.'),
 'scope': ('The text states a deployment, operational or resource boundary of the project itself.', 'The text explicitly says the project scope is unspecified.'),
 'exclusions': ('The text explicitly excludes functionality from the project itself.', 'The text explicitly says project exclusions are unspecified.'),
 'decisions': ('The text describes a technical design decision or its justification.', 'The text explicitly says design decisions are not described.'),
 'technology': ('The text describes a technical choice or technology and its purpose.', 'The text explicitly says technology choices are not described.'),
 'interfaces': ('The text describes components, their interfaces or a data model.', 'The text explicitly says interfaces or data models are not described.'),
 'tradeoffs': ('The text describes a design trade-off or limitation of the chosen design.', 'The text explicitly says design trade-offs are not described.'),
 'strategy': ('The text describes a test scenario, method or test setup.', 'The text explicitly says test scenarios are not described.'),
 'expected': ('The text describes an expected test outcome or assertion.', 'The text explicitly says expected test outcomes are not described.'),
 'negative': ('The text describes a negative test scenario or rejection expectation.', 'The text explicitly says negative tests are not documented.'),
 'limitations': ('The text describes test reproducibility, setup, limitations or execution status.', 'The text explicitly says test limitations are not described.'),
}

def rule_resolve(packet, h, raw, *, vectors=None):
    validate(packet,h,raw,vectors=vectors)  # never repair an invalid input silently
    result=copy.deepcopy(raw); events=[]
    for d in dimensions(packet):
        did=d['id']; s=h['signals'][did]; gaps=list(dict.fromkeys(s['explicit_gap'])); cues=set(s['positive_cue'])-set(gaps)
        # Resolve only the literal text-level omission when its scope is clear,
        # all original source spans were considered, no competing positive cue
        # and the model did not cite a potentially positive competing span.
        r=raw[did]; chosen=set(r['spans']); other=chosen-set(gaps)
        full=(packet['request']['report_extraction']=='COMPLETE' and packet['request']['coverage']['omitted_count']==0 and set(h['ranking'][did]['omitted'])<=set(s['report_scope_only']))
        if gaps and full and not cues and not other and r['status'] in ('PRESENT','NOT_FOUND','UNASSESSABLE','EXPLICIT_GAP') and len(gaps)<=4:
            nextrow={'status':'EXPLICIT_GAP','spans':gaps}
            if r!=nextrow:
                result[did]=nextrow;events.append({'dimension_id':did,'before':r,'after':nextrow,'reason':'EXPLICIT_TEXT_OMISSION_NO_RECORDED_COMPETITOR','provisional':True})
        elif gaps and r['status']!='CONFLICT':
            events.append({'dimension_id':did,'reason':'OMISSION_REQUIRES_REVIEW','candidate_complete':full,'competing_cues':sorted(cues),'other_citations':sorted(other),'provisional':True})
    verified=validate(packet,h,result,vectors=vectors)
    return {'raw':result,'result':verified,'events':events,'grade':None}


def high(scores):
    if set(scores)!={'entailment','contradiction','neutral'} or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in scores.values()) or abs(sum(scores.values())-1)>.001:
        raise ValueError('BAD_NLI_PROBABILITIES')
    return scores['entailment']>=THRESHOLD and scores['entailment']-max(scores['contradiction'],scores['neutral'])>=MARGIN


def nli_pairs(packet,h):
    """Every selectable span is tested against both hypotheses, within a bound."""
    rows=[]
    for d in dimensions(packet):
        did=d['id']; focus=d['focus']
        if focus not in HYPOTHESES:continue  # custom criteria are never silently mapped
        for sid in h['request']['questions'][did]['candidate_spans']:
            for kind,hyp in zip(('positive','gap'),HYPOTHESES[focus]):
                rows.append((did,sid,kind,h['request']['sources'][sid]['text'],hyp))
    if len(rows)>480:raise ValueError('NLI_PAIR_LIMIT')
    return rows


def nli_candidate(packet,h,scores,*,vectors=None,prior=None):
    """Independent factual proposal, with an optional raw LLM prior only for
    scoped absence. It may abstain rather than force a match. No reference data.
    """
    pairs=nli_pairs(packet,h);keys={(d,s,k) for d,s,k,_,_ in pairs}
    if set(scores)!=keys:raise ValueError('NLI_COVERAGE_MISMATCH')
    supported={k:high(v) for k,v in scores.items()}
    raw={};events=[]
    for d in dimensions(packet):
        did=d['id'];focus=d['focus']; sig=h['signals'][did]; gaps=set(sig['explicit_gap']); banned=set(sig['report_scope_only'])
        ids=h['request']['questions'][did]['candidate_spans']
        positive=[s for s in ids if supported.get((did,s,'positive')) and s not in gaps and s not in banned and not supported.get((did,s,'gap'))]
        # Explicit omission requires a narrow rule AND NLI entailment. Do not
        # promote arbitrary model guesses to missing-information declarations.
        negative=[s for s in ids if s in gaps and supported.get((did,s,'gap'))]
        positive.sort(key=lambda s:(-scores[did,s,'positive']['entailment'],ids.index(s)))
        negative.sort(key=lambda s:(-scores[did,s,'gap']['entailment'],ids.index(s)))
        unresolved_gaps=gaps-set(negative)
        if focus not in HYPOTHESES:
            status='UNASSESSABLE'; chosen=[]
        elif positive and negative and not unresolved_gaps:
            # Possible positive/negative conflict about the same dimension;
            # preserve both and defer semantic confirmation to manual review.
            status='CONFLICT';chosen=[positive[0],negative[0]]
        elif negative and not positive and not unresolved_gaps and not (set(sig['positive_cue'])-gaps):
            status='EXPLICIT_GAP';chosen=negative[:2]
        elif positive and not gaps:
            status='PRESENT';chosen=positive[:1]
        elif gaps or sig['positive_cue']:
            status='UNASSESSABLE';chosen=[]
        else:
            # Scoped NOT_FOUND is only a search outcome, not proof of absence.
            # Require complete candidate search (except report-only limitations),
            # no high-confidence positive/gap, and no near-threshold answer.
            complete=set(h['ranking'][did]['omitted'])<=banned
            max_ent=max((scores[did,s,k]['entailment'] for s in ids for k in ('positive','gap') if (did,s,k) in scores),default=1.)
            status='NOT_FOUND' if complete and max_ent<.50 else 'UNASSESSABLE';chosen=[]
        raw[did]={'status':status,'spans':chosen};events.append({'dimension_id':did,'positive_candidates':positive,'gap_candidates':negative,'unresolved_gap_cues':sorted(unresolved_gaps),'prior':None if prior is None else prior.get(did),'status':status})
    result=validate(packet,h,raw,vectors=vectors)
    return {'raw':raw,'result':result,'events':events,'grade':None}
