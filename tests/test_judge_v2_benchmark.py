"""J0 infrastructure tests. Production-path tests use the actual ProjectIQ modules."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import pytest
from scripts import judge_v2_benchmark as b
from scripts import judge_v2_corpus as c
from scripts import judge_v2_j0 as j0


def bare(mode='control', expected=None):
    return {'id':'sample','mode':mode,'family':'sample','split':'development','expected':expected or {'x':c.exact(None)},'expected_error':None,'pair':None,'repeat':False,'rubric':{'criteria':[{'id':'x','allowed_evidence':['REPORT_EXCERPT'],'required_evidence':['REPORT_EXCERPT'],'minimum_evidence':1}]},'bundle':{'items':[]}}


def result(f=None, *, mode='live',status=None):
    return {'case_id':'sample','mode':mode,'error':None,'cancelled':False,'prepared_model_batches':0,'model_metrics':[],'model_release':'NOT_REQUESTED','assessment':{'criteria':[{'id':'x','fraction':f,'status':status or ('UNASSESSED' if f is None else 'OBJECTIVE_PROVISIONAL')}],'unresolved_criterion_ids':['x'] if f is None else [],'proposed_points':None if f is None else f*100,'reviewed_points':None,'assessed_subtotal_points':0 if f is None else f*100},'telemetry':{}}


def test_zero_is_not_missing():
    case=bare();assert all(x['pass'] for x in b.checks_for(case,result()))
    assert not b.checks_for(case,result(0))[0]['pass']
    case['expected']['x']=c.exact(0);assert b.checks_for(case,result(0))[0]['pass'];assert not b.checks_for(case,result())[0]['pass']


def test_unresolved_total_must_be_withheld():
    r=result();r['assessment']['proposed_points']=0
    assert any(not x['pass'] for x in b.checks_for(bare(),r))


def test_preview_does_not_claim_band():
    case=bare('qualitative',{'x':c.band(.75,1)});assert b.checks_for(case,result(mode='preview'))[0]['pass'] is None


def test_qualitative_invalid_citation_is_not_accepted():
    case=bare('qualitative',{'x':c.band(.5,1)});r=result(.75,status='PROPOSED');r['assessment']['criteria'][0]['evidence_ids']=['invented']
    assert any(x['check']=='eligible_citations' and x['pass'] is False for x in b.checks_for(case,r))


def test_expected_rejection_must_match():
    case=bare();case['expected_error']='UNKNOWN_EVIDENCE_REFERENCE';r=result();r['error']='INELIGIBLE_EVIDENCE';assert not b.checks_for(case,r)[0]['pass'];r['error']=case['expected_error'];assert b.checks_for(case,r)[0]['pass']


def test_precheck_model_call_not_allowed():
    case=bare('precheck');r=result();r['prepared_model_batches']=1;assert any(not x['pass'] for x in b.checks_for(case,r))


def test_resume_record_integrity(tmp_path):
    case=bare();r=result();r['checks']=b.checks_for(case,r);m={'mode':'live'};record={'job_id':'sample','case_sha256':j0.digest(case),'manifest_sha256':j0.digest(m),'result':r};record['record_sha256']=j0.digest(record);p=tmp_path/'record.json';j0.write_new(p,record);assert b.verify_case_file(p,'sample',case,m)==r
    record['result']['error']='tampered';p.unlink();j0.write_new(p,record)
    with pytest.raises(ValueError,match='CASE_RECORD_MISMATCH'):b.verify_case_file(p,'sample',case,m)


def test_repeat_is_separate_from_primary_denominator():
    case=bare('qualitative',{'x':c.band(.5,1)});case['repeat']=True;corpus={'cases':[case]};r=result(.5);r['checks']=b.checks_for(case,r);z=b.summarize(corpus,{'sample':r},'live');assert z['status']=='INCOMPLETE';assert z['qualitative']['planned_criteria']==1;assert z['planned_jobs']==2;assert z['qualitative']['resolved']==1


def test_missing_run_is_not_zero_score_or_accuracy():
    case=bare('qualitative',{'x':c.band(.5,1)});z=b.summarize({'cases':[case]},{},'live');assert z['status']=='INCOMPLETE';assert z['qualitative']['coverage_percent']==0;assert z['qualitative']['within_band_percent_of_resolved'] is None;assert z['faculty_mae'] is None


def test_external_labels_require_two_distinct_reviewers(tmp_path):
    case=bare('qualitative',{'x':c.band(.5,1)});case['bundle']['items']=[{'id':'E1','eligible_for_review':True}];p=tmp_path/'labels.csv';p.write_text('case_id,criterion_id,reviewer_id,fraction_0_to_1,rationale,evidence_ids\nsample,x,A,0.75,Grounded,E1\n',encoding='utf-8');z=b.faculty_metrics(p,{'cases':[case]},{'sample':result(.5)});assert z['dual_rated_criteria']==0
    with p.open('a',encoding='utf-8') as f:f.write('sample,x,B,0.75,Grounded,E1\n')
    z=b.faculty_metrics(p,{'cases':[case]},{'sample':result(.5)});assert z['mae_points_per_100_resolved']==25
    with p.open('a',encoding='utf-8') as f:f.write('sample,x,B,0.75,Grounded,E1\n')
    with pytest.raises(ValueError,match='DUPLICATE'):b.faculty_metrics(p,{'cases':[case]},{})


def test_corpus_and_all_controls_production():
    corpus=b.validate_corpus(c.build_corpus());assert len(corpus['cases'])==70
    assert len(b.planned_jobs(corpus,'controls'))==40;assert len(b.planned_jobs(corpus,'preview'))==70;assert len(b.planned_jobs(corpus,'live'))==72
    assert all(x['split']=='heldout' for x in corpus['cases'] if x['family'] in c.HOLDOUT)
    s,config=j0.settings_snapshot(); failures=[]
    for _,case in b.planned_jobs(corpus,'controls'):
        r=b.execute_case(case,s,config,mode='controls');checks=b.checks_for(case,r)
        if not all(x['pass'] is True for x in checks):failures.append((case['id'],r['error'],checks))
        assert not r['model_metrics']
    assert not failures,failures


def test_all_qualitative_previews_production():
    corpus=c.build_corpus();s,config=j0.settings_snapshot();failures=[]
    for _,case in b.planned_jobs(corpus,'preview'):
        if case['mode']!='qualitative':continue
        r=b.execute_case(case,s,config,mode='preview')
        if r['error'] or not r['assessment'] or r['model_metrics']:failures.append((case['id'],r['error']))
    assert not failures,failures
