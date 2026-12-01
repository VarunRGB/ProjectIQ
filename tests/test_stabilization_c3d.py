from projectiq_research.c3_roles import refine_role
from projectiq_core.c3_hybrid import matched_summary


def role(**kw):
    args=dict(status='verified',title='A Visual Masking Technique',abstract='A Visual Masking System (VMS) for image segmentation.',contexts=['VMS [3] was incorporated via an annotation tool to produce segmentation masks.'],claims=['VMS [3] was incorporated via an annotation tool to produce segmentation masks.'],independent=['The pipeline creates segmentation masks.'],method_sentences=[],classification='partially_relevant');args.update(kw)
    return refine_role({'citation_role':'unresolved','role_support':False,'role_task_terms':[],'reported_method_use':[]},**args)

def test_named_reported_adoption_with_and_without_independent_support():
    r=role();assert r['reported_method_use'] and r['citation_role']=='methodological_context' and r['role_support']
    r=role(independent=['The system forecasts stock prices.']);assert r['reported_method_use'] and not r['role_support']
    assert not role(status='metadata_mismatch')['reported_method_use']
    assert not role(contexts=[],claims=[])['reported_method_use']
    assert not role(contexts=['VMS was not incorporated.'],claims=['VMS was not incorporated.'])['reported_method_use']
    assert not role(contexts=['Previous work used VMS.'],claims=['Previous work used VMS.'])['reported_method_use']
    assert not role(contexts=['VMS2 was incorporated.'],claims=['VMS2 was incorporated.'])['reported_method_use']


def test_equivalent_task_but_not_unrelated_source():
    r=role(title='Real-time Object Detection',abstract='Detect objects in images.',contexts=['The study detects objects.'],claims=[],independent=['The algorithm detects objects.']);assert r['role_support'] and r['citation_role']=='background_context'
    assert not role(title='Stock market forecasting',abstract='Time series forecasting.',contexts=['Object detection.'],claims=[],independent=['Object detection.'])['role_support']


def test_native_summary_must_be_exact_and_safe():
    raw={'result_kind':'SUMMARY_ONLY','summary':{'summary':'A complete source sentence. Another complete sentence.','key_points':['The results are reported.']}}
    text='A complete source sentence. Intervening text. Another complete sentence. The results are reported.'
    assert matched_summary(raw,text,[])==raw['summary']
    assert matched_summary(raw,text,['suspect']) is None
    assert matched_summary(raw,text.replace('Another complete sentence.','Different text.'),[]) is None
    assert matched_summary({'result_kind':'LEGACY'},text,[]) is None
