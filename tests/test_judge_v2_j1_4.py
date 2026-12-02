"""Offline candidate tests. No model requests, no actual grading."""
import copy,unittest,math,tempfile
from pathlib import Path
from unittest.mock import patch
from pydantic import ValidationError
from test_judge_v2_j1_2 import fixture
from projectiq_core.judge_v2_j1_2.evidence import convert_packet
from projectiq_core.judge_v2_j1_4.evidence import (prepare,validate,dimensions,explicit_gap,positive_cue,embedding_inputs,response_schema,cosine,REPORT_ONLY,VALID,digest)
from projectiq_core.judge_v2_j1_4.reference import REF,FOCUS,EXPANSION,audit
from projectiq_core.judge_v2_j1_4.runner import validate_vectors,qualifies,summarize

class J14(unittest.TestCase):
    def setUp(self):
        self.b,self.c,o=fixture('Problem statement\nManual queues cause delays, affecting operators. The service allows operators to register requests. The acceptance target is to answer within 5 seconds. Deployment is limited to one office. Billing is explicitly excluded. Production measurements are outside this report.')
        self.p=convert_packet(o);self.h=prepare(self.p)
    def raw(self,h=None):
        h=h or self.h;return {d:{'status':'NOT_FOUND','spans':[]} for d in h['request']['questions']}
    def sid(self,needle,h=None):
        h=h or self.h;return next(s for s,v in h['request']['sources'].items() if needle in v['text'])
    def packet(self,text,description=None):
        _,_,o=fixture(text,**({'description':description} if description is not None else {}));return convert_packet(o)
    def test_scope_atoms(self):self.assertEqual([d['focus'] for d in dimensions(self.p)],['problem','users','objectives','measurable','scope','exclusions'])
    def test_custom_preserved(self):
        t='Assess energy consumption relative to the teacher-specified baseline.';p=self.packet('Energy per request is 5 J.',t);self.assertEqual(len(dimensions(p)),1);self.assertIn(t,dimensions(p)[0]['question'])
    def test_no_achievement_descriptors(self):self.assertNotIn(self.c['levels'][0]['descriptor'],str(self.h['request']))
    def test_no_reference_labels(self):self.assertNotIn('required_phrase_groups',str(self.h['request']))
    def test_no_heading(self):self.assertNotIn('S1',self.h['request']['sources'])
    def test_preserve_exact_quote(self):
        r=self.raw();r['D2']={'status':'PRESENT','spans':[self.sid('affecting operators')]};f=validate(self.p,self.h,r)['findings'][1]['citations'][0];self.assertEqual(f['quote'],self.b['items'][0]['text'][f['excerpt_start']:f['excerpt_end']])
    def test_no_grades(self):self.assertIsNone(validate(self.p,self.h,self.raw())['grade'])
    def test_not_scoring_ready(self):self.assertFalse(any(f['usable_for_scoring'] for f in validate(self.p,self.h,self.raw())['findings']))
    def test_explicit_coordinated_gap(self):
        for k in ('users','scope'):self.assertTrue(explicit_gap('The exact users and scope are not specified.',k))
    def test_explicit_no_users(self):self.assertTrue(explicit_gap('No intended users are identified.','users'))
    def test_no_functional_negation_as_gap(self):self.assertFalse(explicit_gap('No unauthorized user can create a booking.','users'))
    def test_exclusion_not_gap(self):self.assertFalse(explicit_gap('Medical records are explicitly excluded.','scope'))
    def test_report_scope_not_project(self):self.assertTrue(REPORT_ONLY.search('Performance targets are outside this report.'));self.assertNotIn(self.sid('outside this report'),self.h['request']['questions']['D5']['candidate_spans'])
    def test_project_scope_cue(self):self.assertTrue(positive_cue('Deployment is limited to a single depot.','scope'))
    def test_named_users_cue(self):self.assertTrue(positive_cue('The intended users are dispatchers and supervisors.','users'))
    def test_scope_not_user_cue(self):self.assertFalse(positive_cue('It is intended for one site.','users'))
    def test_gap_positive_flag(self):
        p=self.packet('The exact users and scope are not specified.');h=prepare(p);r=self.raw(h);s=next(iter(h['request']['sources']));r['D2']={'status':'PRESENT','spans':[s]};f=validate(p,h,r)['findings'][1];self.assertIn('POSITIVE_CITES_ONLY_EXPLICIT_GAP',f['review_flags']);self.assertEqual(len(f['deterministic_findings']),1)
    def test_gap_missing_flag(self):
        p=self.packet('The intended users are not identified.');h=prepare(p);f=validate(p,h,self.raw(h))['findings'][1];self.assertIn('EXPLICIT_GAP_NOT_RECONCILED',f['review_flags'])
    def test_gap_cited_valid(self):
        p=self.packet('The intended users are not identified.');h=prepare(p);r=self.raw(h);r['D2']={'status':'EXPLICIT_GAP','spans':[next(iter(h['request']['sources']))]};self.assertEqual(validate(p,h,r)['findings'][1]['review_flags'],[])
    def test_cross_dimension_cue(self):
        r=self.raw();r['D1']={'status':'PRESENT','spans':[self.sid('affecting operators')]};self.assertIn('CROSS_DIMENSION_CUE_NOT_RECONCILED',validate(self.p,self.h,r)['findings'][1]['review_flags'])
    def test_conflict_two_sides(self):
        p=self.packet('The intended users are operators. The intended users are not identified.');h=prepare(p);r=self.raw(h);r['D2']={'status':'CONFLICT','spans':list(h['request']['sources'])};f=validate(p,h,r)['findings'][1];self.assertEqual(f['status'],'CONFLICT');self.assertEqual(len(f['citations']),2)
    def test_conflict_duplicate(self):
        p=self.packet('Same text. Same text.');h=prepare(p);r=self.raw(h);r['D1']={'status':'CONFLICT','spans':list(h['request']['sources'])};self.assertRaisesRegex(ValueError,'CONFLICT_DUPLICATE_TEXT',validate,p,h,r)
    def test_missing_dimension(self):r=self.raw();del r['D6'];self.assertRaises(ValidationError,validate,self.p,self.h,r)
    def test_invalid_span(self):r=self.raw();r['D1']={'status':'PRESENT','spans':['S999']};self.assertRaises(ValidationError,validate,self.p,self.h,r)
    def test_empty_positive(self):r=self.raw();r['D1']['status']='PRESENT';self.assertRaises(ValidationError,validate,self.p,self.h,r)
    def test_empty_gap(self):r=self.raw();r['D1']['status']='EXPLICIT_GAP';self.assertRaises(ValidationError,validate,self.p,self.h,r)
    def test_no_grade_in_schema(self):r=self.raw();r['grade']=100;self.assertRaises(ValidationError,validate,self.p,self.h,r)
    def test_no_partial_sufficiency(self):r=self.raw();r['D1']['status']='PARTIALLY_SUPPORTED';self.assertRaises(ValidationError,validate,self.p,self.h,r)
    def test_no_applicability(self):r=self.raw();r['D1']['status']='NOT_APPLICABLE';self.assertRaises(ValidationError,validate,self.p,self.h,r)
    def test_duplicate_spans(self):r=self.raw();s=self.sid('Manual queues');r['D1']={'status':'PRESENT','spans':[s,s]};self.assertRaisesRegex(ValueError,'DUPLICATE_SPAN',validate,self.p,self.h,r)
    def test_packet_tampering(self):h=copy.deepcopy(self.h);h['request']['sources'][self.sid('Manual queues')]['text']='fake';h['request_sha256']=digest(h['request']);self.assertRaisesRegex(ValueError,'HYBRID_PACKET_BINDING_MISMATCH',validate,self.p,h,self.raw())
    def test_ranking_tamper(self):h=copy.deepcopy(self.h);h['ranking']['D1']['omitted']=[];h['ranking']['D1']['lexical_rank'].reverse();self.assertRaisesRegex(ValueError,'HYBRID_PACKET_BINDING_MISMATCH',validate,self.p,h,self.raw())
    def test_invalid_budget(self):self.assertRaises(ValueError,prepare,self.p,top_k=1)
    def test_neural_retrieval(self):
        v={k:[1.0,0.0] if 'Q:' in k else [0.0,1.0] for k,_ in embedding_inputs(self.p)};h=prepare(self.p,v);self.assertEqual(h['retrieval'],'BM25_RRF_EMBEDDINGS');self.assertTrue(h['ranking']['D1']['semantic_rank']);self.assertEqual(validate(self.p,h,self.raw(h),vectors=v)['status'],VALID)
    def test_missing_vectors(self):self.assertRaisesRegex(ValueError,'EMBEDDING_COVERAGE_MISMATCH',prepare,self.p,{})
    def test_cosine(self):self.assertAlmostEqual(cosine([1,1],[1,1]),1);self.assertEqual(cosine([1,0],[0,1]),0)
    def test_nan_vectors(self):self.assertRaises(ValueError,cosine,[math.nan,1],[1,1])
    def test_zero_vectors(self):self.assertRaises(ValueError,cosine,[0,0],[1,1])
    def test_mixed_dimensions(self):self.assertRaises(ValueError,validate_vectors,['a','b'],[[1,2],[3]])
    def test_bad_vector_type(self):self.assertRaises(ValueError,validate_vectors,['a'],[[True,1]])
    def test_valid_vectors(self):self.assertEqual(validate_vectors(['a'],[[1,2]]),{'a':[1,2]})
    def test_vector_count(self):self.assertRaises(ValueError,validate_vectors,['a','b'],[[1,2]])
    def test_reference_counts(self):self.assertEqual(sum(len(REF[n,'problem_scope']) for n in FOCUS),18);self.assertEqual(sum(len(REF[k]) for k in EXPANSION),44)
    def test_missing_reference_is_failure(self):self.assertEqual(audit('clinic-weak','problem_scope',[])['matched'],0)
    def test_gate_critical(self):
        s=dict(cases=3,valid=3,total=18,matched=18,critical_flags=1,resource_ok=True);self.assertFalse(qualifies(s,3,18,16));s['critical_flags']=0;self.assertTrue(qualifies(s,3,18,16))
    def test_gate_resource(self):self.assertFalse(qualifies(dict(cases=3,valid=3,total=18,matched=18,critical_flags=0,resource_ok=False),3,18,16))
    def test_gate_low_accuracy(self):self.assertFalse(qualifies(dict(cases=3,valid=3,total=18,matched=15,critical_flags=0,resource_ok=True),3,18,16))
    def test_empty_summary(self):self.assertEqual(summarize([])['cases'],0)
if __name__=='__main__':unittest.main()
