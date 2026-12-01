"""Evidence coverage and feedback checks for new automatic proposals only.

No mark calibration, no change to faculty overrides, no semantic certainty.
"""
from __future__ import annotations
import re
from collections import defaultdict
from difflib import SequenceMatcher


def section(e):return str(e.data.get('section','')).strip().casefold()

def content(e):
    value=e.text.strip();heading=str(e.data.get('section','')).strip()
    return value[len(heading):].strip() if heading and value.startswith(heading) else value


def report_content(e):
    if e.kind!='REPORT_EXCERPT' or not e.eligible_for_review:return False
    if re.search(r'front matter|references|bibliograph|works cited|acknowledg|author contributions',section(e)):return False
    from .stabilization_signals import meaningful
    return meaningful(e.text,str(e.data.get('section',''))) and len(content(e).split())>=12


def coverage_groups(c,eligible,facts):
    """Two distinct, meaningful evidence groups if the report supports them.

    Apply only to standard broad criteria with a required report evidence kind.
    Preserve the teacher's minimum and every required evidence kind.
    """
    if 'REPORT_EXCERPT' not in c.required_evidence:return []
    rows=[e for e in eligible if report_content(e)]
    if c.id=='report_quality':
        sections=defaultdict(list)
        for e in rows:sections[section(e)].append(e)
        # Longer substantive sections first, with deterministic order.
        groups=sorted(sections.values(),key=lambda g:(-sum(len(content(e)) for e in g),section(g[0])))
        if len(groups)>=2:return [groups[0],groups[1]]
    if c.id in ('technical_design','testing_strategy'):
        key='design_description' if c.id=='technical_design' else 'test_scenarios'
        rows=[e for e in rows if e.id in facts.get(key,[])]
        # Two separate excerpts, not two aliases of the same native location.
        unique=[];seen=set()
        for e in rows:
            k=(e.artifact_sha256,e.locator)
            if k in seen or any(SequenceMatcher(None,content(e)[:800],content(x)[:800],autojunk=False).ratio()>.8 for x in unique):continue
            seen.add(k);unique.append(e)
        if len(unique)>=2:return [unique[::2],unique[1::2]]
    return []


def broaden_candidates(best,ranked,groups,limit):
    """Reserve one candidate per group before filling the existing prompt budget."""
    if not groups:return best
    out=[];seen=set()
    def add(e):
        k=(e.artifact_sha256,e.locator)
        if k not in seen:out.append(e);seen.add(k)
    # Protect all previously reserved non-report evidence.
    for e in best:
        if e.kind!='REPORT_EXCERPT':add(e)
    for group in groups:
        ids={e.id for e in group};pick=next((e for e in ranked if e.id in ids),None)
        if pick:add(pick)
    for e in best+ranked:
        if len(out)>=max(limit,len(out)):break
        add(e)
    return out


def add_coverage_slots(slots,pairs,groups,minimum):
    if not groups:return slots
    # Repartition just the report aliases; retain other required and minimum slots.
    # Only use this when the standard one-kind minimum permits a safe refinement.
    if minimum>1 or set(slots)!={'REPORT_EXCERPT'}:return slots
    refined={}
    for i,g in enumerate(groups,1):
        ids={e.id for e in g};values=[a for a,e in pairs if e.id in ids]
        if not values:raise ValueError('REPORT_DIVERSITY_UNAVAILABLE')
        refined['REPORT_SECTION_'+str(i)]=values
    return refined


def coverage_ok(refs,groups):
    ids={e.id for e in refs}
    return all(ids.intersection(e.id for e in group) for group in groups)


def feedback_error(c,level,feedback,refs):
    if not feedback:return None
    # Restrict stricter narrative checks to broad default criteria with substantial
    # evidence. Short fixtures and sparse evidence retain the established policy.
    if c.id not in {'problem_scope','report_quality','technical_design','testing_strategy'}:return None
    if sum(len(content(e).split()) for e in refs if e.kind=='REPORT_EXCERPT')<120:return None
    limitation=feedback.limitation.strip();strength=feedback.strength.strip()
    vague=re.compile(r'^(?:some |major |important |key |several |certain |various )?(?:unexplained design choices or )?(?:missing components|components are missing|constraints or users (?:are )?omitted|important constraints or users (?:are )?omitted|limited specificity or evidence presentation|major unexplained design choices or missing components)[.! ]*$',re.I)
    if vague.fullmatch(limitation):return 'VAGUE_UNSUPPORTED_LIMITATION'
    def norm(s):return ' '.join(re.findall(r'[a-z0-9]+',s.casefold()))
    # Exact or near-verbatim copying of achievement descriptors is not feedback.
    # Individual short generic phrases alone are not grounds for rejection.
    prose=norm(strength+' '+limitation)
    if len(prose.split())>=8:
        for lv in c.levels:
            desc=norm(lv.descriptor)
            if len(desc.split())>=8 and SequenceMatcher(None,prose,desc,autojunk=False).ratio()>=.88:
                return 'RUBRIC_DESCRIPTOR_REPEATED_AS_FEEDBACK'
    return None
