"""Conservative extractive summary selection from substantive report sections."""
import re


def summary_v2(text,chunks):
    # Excerpts come from the exact normalized text, only whitespace is collapsed.
    groups={'problem':[],'method':[],'result':[],'limit':[],'conclusion':[]}
    # Rejoin exact contiguous chunks before sentence segmentation; a chunk cut
    # can occur in the middle of a sentence. Never splice separate sections.
    merged=[]
    for start,end,part,section in chunks:
        if merged and merged[-1][1]==start and merged[-1][3]==section:
            a,_,old,h=merged[-1];merged[-1]=(a,end,old+part,h)
        else:merged.append((start,end,part,section))
    for _,_,part,section in merged:
        h=section.casefold()
        if re.search(r'front matter|references|bibliograph|works cited|acknowledg|author contributions|literature|related work',h):continue
        body=part.strip()
        if body.startswith(section):body=body[len(section):].lstrip(': –—-\n')
        # Preserve paragraph breaks and split at numbered subheading boundaries.
        for line in re.split(r'\n\s*\n|(?<=[.!?])\s+(?=[A-Z])|\n(?=[A-Z][.]\s|\d+[)]\s)',body):
            s=' '.join(line.split());n=len(s.split())
            if not 12<=n<=90 or len(s)>480 or not re.match(r'[A-Z“"(]',s):continue
            if not re.search(r'[.!?]$',s) or '@' in s or s.count('=')>=1 and bool(re.search(r'\b(?:equation|kernel|coordinates|indices)\b|[Σ∑∫]',s,re.I)) or re.search(r'\b(?:index terms|keywords)\s*[:—-]|^\s*(?:algorithm|figure|fig\.|table|step)\s+\d|^\d+[.)]\s|\b(?:department of|corresponding author)\b',s,re.I):continue
            if not re.search(r'\b(?:is|are|was|were|has|have|can|could|will|use[sd]?|show[sn]?|achiev\w+|propos\w+|develop\w+|evaluat\w+|improv\w+|result\w+|detect\w+|train\w+|provid\w+|requir\w+|support\w+|demonstrat\w+)\b',s,re.I):continue
            if re.search(r'\b(?:limitations?|drawbacks?|failed|false positives?|false negatives?|not (?:executed|verified|tested|implemented)|no tests|remains? (?:unresolved|ambiguous|limited)|requires? (?:manual|independent)|independent verification|zero recall|generalization issues|generalisation issues)\b',s,re.I):bucket='limit'
            elif re.search(r'result|experiment|evaluation|testing|validation|discussion',h):bucket='result'
            elif re.search(r'method|design|architecture|implementation',h):bucket='method'
            elif re.search(r'abstract|introduction|problem|objective|scope',h):bucket='problem'
            elif re.search(r'conclusion|future work',h):bucket='conclusion'
            else:continue
            score=1+bool(re.search(r'\d+(?:\.\d+)?\s*%|\bmAP(?:@\d+)?\b',s) or re.search(r'\b(?:accuracy|recall|precision)\b',s,re.I))*2
            if re.match(r'^(?:In addition|Moreover|Furthermore|These|This|As shown|Figure|Fig\.|Table|Although|However|It)\b',s):score-=2
            if re.search(r'^\d+[)]|^[A-Z][.]\s',s):continue
            if bucket=='problem' and re.search(r'objective|aim|propos|research problem|challenge',s,re.I):score+=5
            if bucket=='problem' and re.search(r'central research problem|primary objective|this (?:work|research|paper) (?:proposes|aims|investigates)',s,re.I):score+=4
            if bucket=='method':
                score+=sum(bool(re.search(term,s,re.I)) for term in ('pipeline','data acquisition','preprocess','architect','object detection','train','implement','component','fundamental'))
            if bucket=='result' and (re.search(r'\bmAP(?:@\d+)?\b',s) or re.search(r'\b(?:precision|recall|accuracy|baseline|ablation)\b',s,re.I)) and re.search(r'\d',s):score+=3
            if bucket=='limit' and re.search(r'not (?:executed|verified|tested)|independent verification|no tests',s,re.I):score+=4
            groups[bucket].append((score,s))
    chosen=[];seen=set()
    for k in ('problem','method','result','limit','conclusion'):
        for _,s in sorted(groups[k],key=lambda x:-x[0]):
            if s.casefold() in seen:continue
            seen.add(s.casefold());chosen.append(s);break
    if not chosen:return None
    return {'summary':' '.join(chosen[:3]),'key_points':chosen[3:]}
