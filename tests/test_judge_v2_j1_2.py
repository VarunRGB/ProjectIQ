"""Offline candidate contracts and regression tests; no live inference."""
import copy
import unittest
from pydantic import ValidationError
from projectiq_core.judge_v2_j1.evidence import prepare_packet,SYNTHETIC,digest
from projectiq_core.judge_v2_j1_2.evidence import (convert_packet,verify_packet,validate_findings,response_schema,dimensions,source_ranges,QUESTIONS,canonical,VALID)

DESCRIPTION='Assess the problem, intended users, objectives, constraints and coherent scope.'

def fixture(text=None,description=DESCRIPTION):
    c={'id':'problem_scope','title':'Problem and scope','description':description,'method':'JUDGMENT','applicability':'REQUIRED','allowed_evidence':['REPORT_EXCERPT'],'required_evidence':['REPORT_EXCERPT'],'minimum_evidence':1,'levels':[{'label':'Weak','descriptor':'Reviewed evidence shows no coherent problem or objectives.'},{'label':'Strong','descriptor':'Precise and justified problem.'}]}
    e={'id':'a','kind':'REPORT_EXCERPT','text':text or 'Phone bookings conflict. Receptionists and patients are the users. Prevent double booking. One site only; emergency triage excluded.','label':'Problem statement','data':{'section':'Problem statement'},'eligible_for_review':True,'artifact_sha256':'a'*64,'locator':'section:a','provenance':'REPORT_SNAPSHOT','limitations':[SYNTHETIC,'Bounded excerpt']}
    b={'items':[e],'report_extraction':'COMPLETE','limitations':[SYNTHETIC]}
    return b,c,prepare_packet(b,c,['a'],['a'])

class TestJ12(unittest.TestCase):
    def setUp(self):self.b,self.c,self.old=fixture();self.p=convert_packet(self.old)
    def response(self,p=None):
        p=p or self.p;ids=list(p['span_map']);return {d['id']:{'status':'SUPPORTED','spans':[ids[i%len(ids)]]} for i,d in enumerate(p['dimensions'])}
    def test_exact_binding(self):self.assertTrue(verify_packet(self.p,self.b,self.c))
    def test_no_descriptors(self):
        s=canonical(self.p['request']).decode();self.assertNotIn('descriptors',s);self.assertNotIn(self.c['levels'][0]['descriptor'],s);self.assertEqual(self.old,self.p['j1_packet'])
    def test_questions(self):self.assertEqual([x['focus'] for x in self.p['dimensions']],['problem','users','objectives','scope'])
    def test_custom_policy(self):
        _,_,o=fixture(description='Assess energy efficiency, but only relative to a stated baseline.');p=convert_packet(o);self.assertEqual(len(p['dimensions']),1);self.assertEqual(p['request']['criterion']['description'],'Assess energy efficiency, but only relative to a stated baseline.')
    def test_all_default_questions(self):
        for desc in QUESTIONS:self.assertTrue(all(x['question'].endswith(('?','.')) for x in dimensions(desc)))
    def test_no_provenance_leak(self):self.assertNotIn(SYNTHETIC,canonical(self.p['request']).decode());self.assertIn(SYNTHETIC,self.p['j1_packet']['bundle_limitations']);self.assertIn('Bounded excerpt',canonical(self.p['request']).decode())
    def test_exact_quotations(self):
        r=validate_findings(self.p,self.response());self.assertEqual(r['status'],VALID);self.assertIsNone(r['grade']);self.assertTrue(r['teacher_review_required'])
        for f in r['findings']:
            x=f['citations'][0];self.assertEqual(x['quote'],self.b['items'][0]['text'][x['excerpt_start']:x['excerpt_end']]);self.assertEqual(f['semantic_status'],'UNVERIFIED_MODEL_INTERPRETATION')
    def test_scope_exclusion_preserved(self):self.assertIn('emergency triage excluded',canonical(self.p['request']).decode());self.assertEqual(validate_findings(self.p,self.response())['findings'][3]['status'],'SUPPORTED')
    def test_repeated_text_distinct_offsets(self):
        _,_,o=fixture('Repeat. Repeat.');p=convert_packet(o);self.assertEqual(len(p['span_map']),2);self.assertNotEqual(p['span_map']['S1']['excerpt_start'],p['span_map']['S2']['excerpt_start'])
    def test_unicode_long_text_coverage(self):
        t='  café 😀.\r\n'+('long words '*150)+'\nend.';ranges=list(source_ranges(t));self.assertTrue(all(b-a<=600 for a,b in ranges));self.assertEqual(''.join(ch for ch in t if not ch.isspace()),''.join(ch for a,b in ranges for ch in t[a:b] if not ch.isspace()))
    def test_no_whitespace_span(self):self.assertEqual(list(source_ranges('  \n  ')),[])
    def test_offset_tamper(self):
        p=copy.deepcopy(self.p);p['span_map']['S1']['excerpt_end']-=1
        with self.assertRaisesRegex(ValueError,'SPAN_PACKET_BINDING_MISMATCH'):verify_packet(p)
    def test_rehashed_request_tamper(self):
        p=copy.deepcopy(self.p);p['request']['sources']['E1']['spans']['S1']='invented';p['request_sha256']=digest(p['request'])
        with self.assertRaisesRegex(ValueError,'SPAN_PACKET_BINDING_MISMATCH'):verify_packet(p)
    def test_source_tamper(self):
        b=copy.deepcopy(self.b);b['items'][0]['text']+=' revised'
        with self.assertRaisesRegex(ValueError,'SOURCE_BINDING_MISMATCH'):verify_packet(self.p,b,self.c)
    def test_old_request_tamper(self):
        o=copy.deepcopy(self.old);o['request']['evidence']['E1']['text']='invented'
        with self.assertRaisesRegex(ValueError,'V1_PACKET_DIGEST_MISMATCH'):convert_packet(o)
    def test_old_provenance_tamper(self):
        o=copy.deepcopy(self.old);o['provenance']['E1']['locator']='other';p=convert_packet(o)
        with self.assertRaisesRegex(ValueError,'SOURCE_PROVENANCE_MISMATCH'):verify_packet(p,self.b,self.c)
    def test_budget(self):
        _,_,o=fixture('a sentence. '*500)
        with self.assertRaisesRegex(ValueError,'SPAN_CONTEXT_BUDGET_EXCEEDED'):convert_packet(o,max_chars=2000)
    def test_schema_shape(self):self.assertEqual(response_schema(self.p).model_validate(self.response()).model_dump(),self.response())
    def reject(self,r):
        with self.assertRaises((ValidationError,ValueError)):validate_findings(self.p,r)
    def test_no_grade(self):r=self.response();r['grade']=100;self.reject(r)
    def test_no_free_claim(self):r=self.response();r['D1']['claim']=self.c['levels'][0]['descriptor'];self.reject(r)
    def test_no_model_quote(self):r=self.response();r['D1']['quote']='invented';self.reject(r)
    def test_no_applicability(self):r=self.response();r['D2']={'status':'NOT_APPLICABLE','spans':[]};self.reject(r)
    def test_positive_requires_span(self):r=self.response();r['D1']['spans']=[];self.reject(r)
    def test_gap_requires_span(self):r=self.response();r['D1']={'status':'EXPLICIT_GAP','spans':[]};self.reject(r)
    def test_absence_cannot_cite(self):r=self.response();r['D1']['status']='NOT_FOUND';self.reject(r)
    def test_unassessable_cannot_cite(self):r=self.response();r['D1']['status']='UNASSESSABLE';self.reject(r)
    def test_unresolved_valid(self):r=self.response();r['D1']={'status':'UNASSESSABLE','spans':[]};self.assertEqual(validate_findings(self.p,r)['findings'][0]['scope'],'SUPPLIED_EXCERPTS_ONLY')
    def test_conflict_two_sources(self):r=self.response();r['D1']['status']='CONTRADICTED';self.reject(r)
    def test_duplicate_span(self):r=self.response();r['D1']['spans']*=2;self.reject(r)
    def test_unknown_span(self):r=self.response();r['D1']['spans']=['S999'];self.reject(r)
    def test_missing_dimension(self):r=self.response();del r['D2'];self.reject(r)
    def test_extra_dimension(self):r=self.response();r['D999']=r['D1'];self.reject(r)
    def test_weak_users_gap(self):
        _,_,o=fixture('The exact users and scope are not specified.');p=convert_packet(o);r=self.response(p)
        with self.assertRaisesRegex(ValueError,'EXPLICIT_USER_GAP'):validate_findings(p,r)
        r['D2']['status']='EXPLICIT_GAP';self.assertEqual(validate_findings(p,r)['findings'][1]['status'],'EXPLICIT_GAP')
    def test_named_users(self):self.assertIn('Receptionists and patients',validate_findings(self.p,self.response())['findings'][1]['citations'][0]['quote'])
    def test_unrelated_span_not_claimed_verified(self):
        r=self.response();r['D2']['spans']=['S1'];self.assertEqual(validate_findings(self.p,r)['findings'][1]['semantic_status'],'UNVERIFIED_MODEL_INTERPRETATION')
    def test_report_plan_not_runtime(self):
        _,_,o=fixture('These are proposed tests, not executed results.',description=list(QUESTIONS)[3]);p=convert_packet(o);r=validate_findings(p,self.response(p));self.assertEqual(r['findings'][0]['citations'][0]['claim_scope'],'REPORTED_CLAIM_OR_PLAN')
    def test_legacy_response_rejected(self):self.reject({'findings':[{'dimension_id':'D2','status':'NOT_APPLICABLE','claim':'intended users','citations':[]}]})
    def test_deterministic_rebuild(self):self.assertEqual(self.p,convert_packet(self.old))
if __name__=='__main__':unittest.main()
