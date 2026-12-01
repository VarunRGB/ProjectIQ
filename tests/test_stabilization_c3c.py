import pytest,json
from projectiq_core.phase2.contracts import Evidence,EvidenceBundle,Rubric,Decision,DecisionSet,Feedback
from projectiq_core.phase2.scoring import empty_decisions,assess
from projectiq_core.c3_recovery import repair_request,apply_repair,recover_feedback,FeedbackRepair


def fixture():
    h='a'*64
    e=Evidence(id='E1',agent='report',kind='REPORT_EXCERPT',label='Methods',text='The service uses signed tokens and a PostgreSQL transaction to store each request.',artifact_sha256=h,locator='extracted_text:0:80',provenance='REPORT_SNAPSHOT',eligible_for_review=True)
    b=EvidenceBundle(evaluation_sha256=h,submission_id='test',report_sha256=h,report_extraction='COMPLETE',agent_checks={},items=[e],observations={'assessment_upgrade':'C3C'},limitations=[])
    r=Rubric(id='test',title='Test rubric',total_points=10,criteria=[{'id':'custom','title':'Design','description':'Evaluate documented design','group':'design','weight':1,'required_evidence':['REPORT_EXCERPT'],'feedback_required':True,'levels':[{'id':'none','label':'None','fraction':0,'descriptor':'No design'},{'id':'adequate','label':'Adequate','fraction':.5,'descriptor':'Some coherent design'},{'id':'full','label':'Full','fraction':1,'descriptor':'Thorough design'}]}])
    base=empty_decisions(b,r);d=DecisionSet(evidence_sha256=base.evidence_sha256,rubric_sha256=base.rubric_sha256,decisions=[Decision(criterion_id='custom',source='MODEL',action='DEFER',rationale='Rejected draft')])
    draft={'criterion_id':'custom','level_id':'adequate','evidence_ids':['E1'],'original_code':'VAGUE_UNSUPPORTED_LIMITATION','original_feedback':None}
    return b,r,d,draft


def test_compact_fixed_score_and_evidence(monkeypatch):
    b,r,d,draft=fixture();wire=FeedbackRepair(choice='CONFIRM',justification='The documented PostgreSQL transaction supports an adequate design, but the excerpt does not establish retry behavior.',feedback=Feedback(strength='Signed tokens and PostgreSQL transactions are documented.',limitation='Retry behavior is not established by this excerpt.',improvement='Document the retry policy for transaction failures.',observed_failure=False))
    req=json.loads(repair_request(b,r,d,'custom',draft));assert len(req['cited_evidence'])==1 and len(req['adjacent_levels'])==2
    class Model:
        calls=0
        def chat_json(self,*a,**kw):self.calls+=1;return wire
    m=Model();log={};out,status=recover_feedback(b,r,m,d,'custom',draft,log)
    assert m.calls==1 and status=='PROPOSAL_ACCEPTED' and out.decisions[0].level_id=='adequate' and out.decisions[0].evidence_ids==['E1']
    assert assess(b,r,out).criteria[0].status=='PROPOSED'
    assert d.decisions[0].action=='DEFER'
    assert log['mode']=='COMPACT_FEEDBACK_REPAIR' and log['prompt_characters']>0


def test_defer_and_invalid_coverage_stay_unassessed():
    b,r,d,draft=fixture();out,status=apply_repair(b,r,d,'custom',draft,FeedbackRepair(choice='DEFER',justification='Insufficient evidence',feedback=None));assert out==d and status=='COMPACT_MODEL_DEFERRED'
    draft['evidence_ids']=['UNKNOWN']
    with pytest.raises(ValueError,match='REPAIR_EVIDENCE_UNAVAILABLE'):repair_request(b,r,d,'custom',draft)
    draft['evidence_ids']=['E1'];b.items[0].eligible_for_review=False
    with pytest.raises(ValueError,match='REPAIR_EVIDENCE_INELIGIBLE'):repair_request(b,r,d,'custom',draft)


def test_repair_does_not_bypass_full_validation():
    b,r,d,draft=fixture();wire=FeedbackRepair(choice='CONFIRM',justification='The tests failed.',feedback=Feedback(strength='Signed tokens are documented.',limitation='Runtime failures were observed.',improvement='Fix observed failures.',observed_failure=True))
    with pytest.raises(ValueError,match='UNSUPPORTED_OBSERVED_FAILURE'):apply_repair(b,r,d,'custom',draft,wire)
