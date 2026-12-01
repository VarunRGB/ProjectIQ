"""Advisory citation roles, separate from semantic relevance and adoption proof.

A linked citation, verified identity and independently shared task terminology
are needed for bounded background support. This is not a proof of claim support.
"""
import re

# Extend with independently validated task families, not generic ML vocabulary.
_TASKS={
 'object detection':r'\bobject (?:detection|detectors?)\b',
 'semantic segmentation':r'\bsemantic segmentation\b',
 'instance segmentation':r'\binstance segmentation\b',
 'image segmentation':r'\bimage segmentation\b',
 'speech recognition':r'\bspeech recognition\b',
 'machine translation':r'\bmachine translation\b',
 'sentiment analysis':r'\bsentiment analysis\b',
 'access control':r'\baccess control\b',
 'time series forecasting':r'\btime[- ]series forecast(?:ing|s)?\b',
 'information retrieval':r'\binformation retrieval\b',
 'named entity recognition':r'\bnamed entity recognition\b',
 'optical character recognition':r'\boptical character recognition\b',
}
_ADOPTION=re.compile(r'\b(?:we (?:use|used|adopt|adopted|implement|implemented|train|trained|apply|applied|fine[- ]tune|fine[- ]tuned|employ|employed|integrate|integrated)|(?:was|were|is|are) (?:used|adopted|implemented|trained|applied|employed|integrated))\b',re.I)
_NEGATED=re.compile(r'\b(?:not|never|without|instead of|rather than|future|would|could|plan to)\b',re.I)


def citation_role(*,status,title,abstract,contexts,independent,method_sentences,classification,raw=''):
    source=' '.join([title or '',abstract or '']);ctx=' '.join(contexts);body=' '.join(independent)
    common=[name for name,pattern in _TASKS.items() if all(re.search(pattern,t,re.I) for t in (source,ctx,body))]
    # Explicit named technique in a reported method sentence, not generic tokens.
    names=set(re.findall(r'\b(?:[A-Z][A-Z0-9]{2,}(?:[- ]?[vV]?\d+)?|[A-Za-z]+(?:Net|Former)\d*)\b',title or ''))
    names.update(re.findall(r'\(([A-Z][A-Z0-9]{2,12})\)',source))
    if status=='non_academic_source':names.update(re.findall(r'\b[A-Z]{3,}[vV]\d+\b',raw))
    names-={'IEEE','CVPR','ICCV','ACM','CNN','RNN','GPU','CPU','AI','ML','DNN','NLP'}
    if title and 2<=len(title.split())<=4:names.add(title)
    traces=[]
    for name in sorted(names):
        # Exact version boundary: YOLOv7 is not YOLOv8, SAM is not SAM2.
        pattern=r'(?<![\w])'+re.escape(name)+r'(?![\w])'
        for sentence in method_sentences:
            if re.search(pattern,sentence,re.I) and _ADOPTION.search(sentence) and not _NEGATED.search(sentence):
                traces.append(sentence[:350]);break
    role='unresolved';support=False
    if status=='non_academic_source':
        role='dataset_provenance' if re.search(r'\bdataset\b|kaggle',raw,re.I) else 'technical_resource'
    elif status=='verified' and contexts:
        if classification in ('directly_relevant','methodologically_relevant'):
            role='direct_research' if classification=='directly_relevant' else 'methodological_context';support=True
        elif common:
            role='background_context';support=True
    return {'citation_role':role,'role_support':support,'role_task_terms':common,
            'reported_method_use':traces[:3] if contexts else [],
            'role_limitation':'Shared task terms and cited context indicate possible background support, not independent proof of method adoption or claim correctness.'}
