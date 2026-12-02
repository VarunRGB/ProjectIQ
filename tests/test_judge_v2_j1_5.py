"""Synthetic offline tests: no downloads, NLI weights, paid calls or grades."""
import copy, unittest, tempfile, json, os
from pathlib import Path
from unittest.mock import patch,MagicMock
from test_judge_v2_j1_2 import fixture
from projectiq_core.judge_v2_j1_2.evidence import convert_packet
from projectiq_core.judge_v2_j1_4.evidence import prepare,validate,VALID,embedding_inputs
from projectiq_core.judge_v2_j1_5.evidence import rule_resolve,nli_pairs,nli_candidate,high
from projectiq_core.judge_v2_j1_5.reference import audit,summarize,qualifies,FOCUS_JOBS,EXPANSION,REF,availability,interpretation_summary
from projectiq_core.judge_v2_j1_5.models import api_infer,api_schema,API_MODEL,sanity,SANITY,score_packet
from projectiq_core.judge_v2_j1_5.runner import select,read_old

ENT={'entailment':.96,'neutral':.03,'contradiction':.01}
NEU={'entailment':.03,'neutral':.96,'contradiction':.01}
CON={'entailment':.01,'neutral':.03,'contradiction':.96}

class J15(unittest.TestCase):
    def packet(self,text,desc=None):
        _,_,o=fixture(text,**({'description':desc} if desc else {}));p=convert_packet(o);return p,prepare(p)
    def setUp(self):
        self.p,self.h=self.packet('Problem statement\nQueues cause delays. Intended users are operators. The service registers requests. The acceptance target is to answer within 5 seconds. Deployment is limited to one office. Billing is explicitly excluded.')
    def raw(self,h):return {d:{'status':'NOT_FOUND','spans':[]} for d in h['request']['questions']}
    def sid(self,h,needle):return next(s for s,v in h['request']['sources'].items() if needle in v['text'])
    def scores(self,p,h):return {(d,s,k):dict(NEU) for d,s,k,_,_ in nli_pairs(p,h)}
    def test_rule_gap_only(self):
        p,h=self.packet('The exact users and scope are not specified.');raw=self.raw(h);s=self.sid(h,'not specified');raw['D2']={'status':'PRESENT','spans':[s]};r=rule_resolve(p,h,raw);self.assertEqual(r['raw']['D2'],{'status':'EXPLICIT_GAP','spans':[s]});self.assertEqual(raw['D2']['status'],'PRESENT')
    def test_rule_no_competing_positive(self):
        p,h=self.packet('The intended users are operators. The intended users are not identified.');raw=self.raw(h);r=rule_resolve(p,h,raw);self.assertEqual(r['raw']['D2']['status'],'NOT_FOUND');self.assertTrue(any(x['reason']=='OMISSION_REQUIRES_REVIEW' for x in r['events']))
    def test_rule_other_citation_preserved(self):
        p,h=self.packet('The intended users are not identified. A server stores requests.');r=self.raw(h);r['D2']={'status':'PRESENT','spans':list(h['request']['sources'])};self.assertEqual(rule_resolve(p,h,r)['raw']['D2'],r['D2'])
    def test_rule_no_gap_no_change(self):
        r=self.raw(self.h);self.assertEqual(rule_resolve(self.p,self.h,r)['raw'],r)
    def test_rule_invalid_raw(self):
        r=self.raw(self.h);r['D2']={'status':'PRESENT','spans':['S999']};self.assertRaises(ValueError,rule_resolve,self.p,self.h,r)
    def test_rule_conflict_preserved(self):
        p,h=self.packet('The intended users are operators. The intended users are not identified.');r=self.raw(h);r['D2']={'status':'CONFLICT','spans':list(h['request']['sources'])};self.assertEqual(rule_resolve(p,h,r)['raw']['D2'],r['D2'])
    def test_rule_incomplete_pool(self):
        p,h=self.packet('The intended users are not identified. '+ ' '.join(f'Unrelated detail number {i}.' for i in range(15)));h=prepare(p,top_k=2);r=self.raw(h);self.assertEqual(rule_resolve(p,h,r)['raw']['D2']['status'],'NOT_FOUND')
    def test_probability_entailment(self):self.assertTrue(high(ENT));self.assertFalse(high(NEU));self.assertFalse(high(CON))
    def test_probability_bad_sum(self):self.assertRaises(ValueError,high,{'entailment':.9,'neutral':.9,'contradiction':.0})
    def test_probability_nan(self):self.assertRaises(ValueError,high,{'entailment':float('nan'),'neutral':.1,'contradiction':.0})
    def test_probability_bool(self):self.assertRaises(ValueError,high,{'entailment':True,'neutral':0,'contradiction':0})
    def test_nli_full_pair_coverage(self):
        rows=nli_pairs(self.p,self.h);self.assertEqual(len(rows),2*sum(len(r['candidate_spans']) for r in self.h['request']['questions'].values()))
    def test_nli_positive_single_cite(self):
        sc=self.scores(self.p,self.h);s=self.sid(self.h,'operators');sc['D2',s,'positive']=ENT;r=nli_candidate(self.p,self.h,sc);self.assertEqual(r['raw']['D2'],{'status':'PRESENT','spans':[s]});self.assertFalse(r['result']['findings'][1]['usable_for_scoring'])
    def test_nli_gap_requires_rule_and_entailment(self):
        p,h=self.packet('The intended users are not identified.');sc=self.scores(p,h);s=self.sid(h,'not identified');sc['D2',s,'gap']=ENT;r=nli_candidate(p,h,sc);self.assertEqual(r['raw']['D2']['status'],'EXPLICIT_GAP')
    def test_nli_not_gap_from_arbitrary_entailment(self):
        sc=self.scores(self.p,self.h);s=self.sid(self.h,'operators');sc['D2',s,'gap']=ENT;self.assertNotEqual(nli_candidate(self.p,self.h,sc)['raw']['D2']['status'],'EXPLICIT_GAP')
    def test_nli_gap_cannot_be_positive(self):
        p,h=self.packet('The intended users are not identified.');sc=self.scores(p,h);s=self.sid(h,'not identified');sc['D2',s,'positive']=ENT;self.assertEqual(nli_candidate(p,h,sc)['raw']['D2']['status'],'UNASSESSABLE')
    def test_nli_conflict_preserves_both(self):
        p,h=self.packet('The intended users are operators. The intended users are not identified.');sc=self.scores(p,h);a=self.sid(h,'operators');b=self.sid(h,'not identified');sc['D2',a,'positive']=ENT;sc['D2',b,'gap']=ENT;r=nli_candidate(p,h,sc);self.assertEqual(r['raw']['D2'],{'status':'CONFLICT','spans':[a,b]})
    def test_nli_neutral_not_found_scoped(self):
        p,h=self.packet('A server stores requests.');r=nli_candidate(p,h,self.scores(p,h));self.assertEqual(r['raw']['D6']['status'],'NOT_FOUND')
    def test_nli_near_threshold_abstain(self):
        sc=self.scores(self.p,self.h);s=self.sid(self.h,'operators');sc['D2',s,'positive']={'entailment':.75,'neutral':.24,'contradiction':.01};self.assertEqual(nli_candidate(self.p,self.h,sc)['raw']['D2']['status'],'UNASSESSABLE')
    def test_nli_missing_scores(self):self.assertRaisesRegex(ValueError,'NLI_COVERAGE_MISMATCH',nli_candidate,self.p,self.h,{})
    def test_nli_bad_custom_does_not_guess(self):
        p,h=self.packet('Energy per operation is 5 J.','Assess energy efficiency against the baseline.');self.assertEqual(nli_pairs(p,h),[]);self.assertEqual(nli_candidate(p,h,{})['raw']['D1']['status'],'UNASSESSABLE')
    def test_nli_no_grades(self):self.assertIsNone(nli_candidate(self.p,self.h,self.scores(self.p,self.h))['grade'])
    def test_reference_counts(self):self.assertEqual(sum(len(REF[k]) for k in FOCUS_JOBS),18);self.assertEqual(sum(len(REF[k]) for k in EXPANSION),56)
    def test_reference_irrelevant_citation_penalized(self):
        rows=audit('clinic-weak','problem_scope',[{'dimension_id':'D1','status':'PRESENT','citations':[{'quote':'The project is a website for appointment management.'},{'quote':'No tests have been executed.'}]}])['rows'];self.assertTrue(rows[0]['match']);self.assertFalse(rows[0]['strict_match']);self.assertEqual(rows[0]['relevant_count'],1)
    def test_reference_no_empty_precision_reward(self):self.assertIsNone(summarize([])['citation_precision'])
    def test_reference_gap_not_found_different(self):
        row=audit('clinic-weak','problem_scope',[{'dimension_id':'D2','status':'NOT_FOUND','citations':[]}])['rows'][1];self.assertFalse(row['status_match'])
    def test_reference_coverage_failure(self):self.assertFalse(qualifies(summarize([]),3,18))
    def qualified(self):return dict(jobs=3,valid=3,total=18,strict_matched=18,citation_precision=1.,citation_recall=1.,positive_matched=12,positive_total=12,negative_matched=6,negative_total=6,critical_flags=0)
    def test_gate_precision(self):s=self.qualified();s['citation_precision']=.89;self.assertFalse(qualifies(s,3,18))
    def test_gate_negative(self):s=self.qualified();s['negative_matched']=4;self.assertFalse(qualifies(s,3,18))
    def test_gate_critical(self):s=self.qualified();s['critical_flags']=1;self.assertFalse(qualifies(s,3,18))
    def test_gate_success(self):self.assertTrue(qualifies(self.qualified(),3,18))
    def test_selection_no_baseline(self):self.assertIsNone(select({'A':self.qualified()}))
    def test_selection_prefers_strict_score(self):s=self.qualified();s['strict_matched']=16;self.assertEqual(select({'B':s,'C':self.qualified()}),'C')
    def test_api_requires_opt_in(self):self.assertRaisesRegex(ValueError,'OPT_IN',api_infer,self.p,self.h,vectors=None,model=API_MODEL)
    def test_api_rejects_model_alias(self):self.assertRaisesRegex(ValueError,'OPT_IN',api_infer,self.p,self.h,vectors=None,model='gpt-4.1',authorized=True)
    def test_api_requires_key(self):
        with patch.dict(os.environ,{'OPENAI_API_KEY':''}):self.assertRaisesRegex(ValueError,'KEY_NOT_SET',api_infer,self.p,self.h,vectors=None,model=API_MODEL,authorized=True)
    def test_api_schema_exact_dimensions(self):self.assertEqual(set(api_schema(self.h)['required']),set(self.h['request']['questions']))
    def test_api_mock_valid(self):
        raw=self.raw(self.h);m=MagicMock();m.status_code=200;m.content=b'x';m.json.return_value={'model':API_MODEL,'id':'synthetic','choices':[{'finish_reason':'stop','message':{'content':json.dumps(raw)}}]};
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-only'}),patch('requests.Session') as s:
            post=s.return_value.__enter__.return_value.post;post.return_value=m;r=api_infer(self.p,self.h,vectors=None,model=API_MODEL,authorized=True);self.assertEqual(r['status'],VALID);self.assertFalse(post.call_args.kwargs['allow_redirects']);self.assertFalse(post.call_args.kwargs['json']['store']);self.assertNotIn('test-only',json.dumps(r))
    def test_api_mock_wrong_identity(self):
        m=MagicMock();m.status_code=200;m.content=b'x';m.json.return_value={'model':'different','choices':[{}]}
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-only'}),patch('requests.Session') as s:
            s.return_value.__enter__.return_value.post.return_value=m;r=api_infer(self.p,self.h,vectors=None,model=API_MODEL,authorized=True);self.assertEqual(r['error_code'],'API_MODEL_IDENTITY_MISMATCH')
    def test_sanity_label_mapping(self):
        n=MagicMock();n.score.return_value=[{'entailment':ENT,'neutral':NEU,'contradiction':CON}[e] for _,_,e in SANITY];self.assertTrue(sanity(n)['pass'])
    def test_score_count_mismatch(self):
        n=MagicMock();n.score.return_value=[];self.assertRaisesRegex(ValueError,'COUNT_MISMATCH',score_packet,n,self.p,self.h)
    def test_availability_is_separate(self):
        p,h=self.packet('A server stores requests.');a=availability('clinic-weak','problem_scope',p,h);self.assertEqual(a['available_groups'],0);self.assertTrue(all(r['status']=='UPSTREAM_PACKET_OMISSION' for r in a['rows']))
    def test_conditional_audit_preserves_original(self):
        ar=audit('clinic-weak','problem_scope',[]);rows=[{'case_id':'clinic-weak','criterion_id':'problem_scope','audit':ar,'result':{'status':VALID}}];cov=[{'case_id':'clinic-weak','criterion_id':'problem_scope','rows':[{'dimension_id':'D2','status':'UPSTREAM_PACKET_OMISSION'}]}];d=interpretation_summary(rows,cov);self.assertEqual(d['stats']['total'],5);self.assertEqual(summarize(rows)['total'],6);self.assertFalse(d['qualification'])
    def test_old_zip_hash_guard(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'wrong.zip';p.write_bytes(b'wrong');self.assertRaisesRegex(ValueError,'ARCHIVE_IDENTITY',read_old,p,{}, {})

if __name__=='__main__':unittest.main()
