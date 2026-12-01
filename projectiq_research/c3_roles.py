"""Advisory citation-role improvements, not new identity or execution evidence."""
import re

# Explicit equivalent expressions, not fuzzy matches across unrelated tasks.
_FAMILIES={
 'object detection':r'\b(?:object (?:detection|detectors?|locali[sz]ation)|detect(?:ing|s)? objects?|locali[sz](?:ing|es?) objects?)\b',
 'image segmentation':r'\b(?:(?:image|semantic|instance|panoptic) segmentation|segmentation masks?|segment(?:ing|s)? images?)\b',
 'speech recognition':r'\b(?:speech recognition|speech[- ]to[- ]text|automatic speech transcription)\b',
 'optical character recognition':r'\b(?:optical character recognition|OCR|recognition of (?:printed|handwritten) characters)\b',
 'time series forecasting':r'\b(?:time[- ]series forecast(?:ing|s)?|forecast(?:ing|s)? time series)\b',
 'machine translation':r'\b(?:machine translation|automatic translation|neural translation)\b',
}
_ADOPT=re.compile(r'\b(?:we\s+(?:use[ds]?|adopt(?:ed)?|incorporat(?:e|ed)|integrat(?:e|ed)|implement(?:ed)?|employ(?:ed)?|appl(?:y|ied))|(?:was|were|is|are|has been|have been)\s+(?:used|adopted|incorporated|integrated|implemented|employed|applied))\b',re.I)
_NEGATED=re.compile(r'\b(?:not|never|rather than|instead of|would|could|might|future|plan(?:ned)? to|proposed to)\b',re.I)
_OTHER=re.compile(r'\b(?:previous|prior|earlier|other|related|original)\s+(?:work|study|studies|paper|research|authors?|approach)|\b(?:authors?|researchers?)\s+(?:used|adopted|incorporated|implemented|applied)\b',re.I)
_GENERIC={'IEEE','CVPR','ICCV','ACM','CNN','RNN','GPU','CPU','AI','ML','DNN','NLP','OCR','API','HTTP','URL','RGB','PDF'}


def _norm(value):return ' '.join(re.findall(r'[a-z0-9]+',value.casefold()))


def _names(title,abstract):
    # Aliases must appear in verified source metadata, not only student text.
    names=set(re.findall(r'\b(?:[A-Z][A-Z0-9]{2,}(?:[vV]\d+)?|[A-Za-z]+(?:Net|Former)\d*)\b',title or ''))
    names.update(re.findall(r'\(([A-Z][A-Z0-9]{2,12})\)',abstract or ''))
    if title and 2<=len(title.split())<=4:names.add(title)
    return {n for n in names if n not in _GENERIC and len(n)>=3}


def refine_role(role,*,status,title,abstract,contexts,claims,independent,method_sentences,classification):
    result=dict(role)
    if status!='verified' or not contexts:return result
    source=' '.join([title or '',abstract or '']);ctx=' '.join(contexts);body=' '.join(independent)
    shared=[k for k,p in _FAMILIES.items() if all(re.search(p,x,re.I) for x in (source,ctx,body))]
    traces=list(role.get('reported_method_use',[]));names=_names(title,abstract)
    # Citation-linked claims and surrounding complete sentences are additional
    # diagnostic candidates. We require a matching verified name and adoption
    # verb in one sentence. This never establishes actual use by itself.
    candidates=list(claims)+[s for block in contexts for s in re.split(r'(?<=[.!?])\s+(?=[A-Z])',block)]
    for sentence in candidates:
        sentence=' '.join(sentence.split())
        if not 20<=len(sentence)<=700 or not _ADOPT.search(sentence) or _NEGATED.search(sentence) or _OTHER.search(sentence):continue
        # Avoid crediting a nearby other paper's method: require an exact
        # source name near the adoption verb, with no intervening sentence end.
        for name in names:
            pat=r'(?<![\w])'+re.escape(name)+r'(?![\w])'
            for m in re.finditer(pat,sentence,re.I):
                if any(abs(a.start()-m.start())<=180 for a in _ADOPT.finditer(sentence)):
                    if sentence not in traces:traces.append(sentence[:350])
                    break
    result['reported_method_use']=list(dict.fromkeys(traces))[:3]
    result['role_task_terms']=sorted(set(role.get('role_task_terms',[]))|set(shared))
    if role.get('citation_role')=='unresolved' and shared:
        result['citation_role']='background_context';result['role_support']=True
    if result['reported_method_use'] and result.get('citation_role') in ('unresolved','background_context'):
        result['citation_role']='methodological_context'
        # Preserve independent support; a reported use alone is never positive
        # grading evidence and does not change main semantic classification.
    if result['reported_method_use']:
        result['role_limitation']='Named method use is reported in linked text; implementation and claim support are not independently established. Background support requires a separate corroborated task connection.'
    return result
