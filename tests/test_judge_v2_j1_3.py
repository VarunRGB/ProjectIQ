"""Offline contract tests for J1.3. No model calls or real grade assignment."""
import copy, unittest
from pydantic import ValidationError
from test_judge_v2_j1_2 import fixture
from projectiq_core.judge_v2_j1_2.evidence import convert_packet,VALID
from projectiq_core.judge_v2_j1_3.evidence import cleaned,call_spec,validate_calls,digest
from projectiq_core.judge_v2_j1_3.runner import choose,aggregate
from projectiq_core.judge_v2_j1_3.reference import audit,EXPANSION,REFERENCE

class TestJ13(unittest.TestCase):
    def setUp(self):
        self.b,self.c,old=fixture('Problem statement\nPhone bookings conflict. Receptionists and patients are the users. Prevent double booking. One site only; emergency triage excluded.')
        self.p=convert_packet(old)
        self.req,self.ids,self.removed=cleaned(self.p)
        self.raw={d['id']:{'status':'SUPPORTED','spans':[self.ids[i]]} for i,d in enumerate(self.p['dimensions'])}
    def test_heading_removed(self):self.assertEqual(self.removed,['S1']);self.assertNotIn('S1',self.ids)
    def test_original_unmodified(self):self.assertIn('S1',self.p['span_map']);self.assertIn('S1',self.p['request']['sources']['E1']['spans'])
    def test_metadata_retained(self):self.assertEqual(self.req['sources']['E1']['label'],'Problem statement')
    def test_stable_ids(self):self.assertEqual(self.ids,['S2','S3','S4','S5'])
    def test_no_guessing_short_sentence(self):self.assertIn('Phone bookings conflict.',self.req['sources']['E1']['spans'].values())
    def test_all_heading_blocked(self):
        _,_,o=fixture('Problem statement');p=convert_packet(o)
        with self.assertRaisesRegex(ValueError,'NO_SELECTABLE_SPANS'):cleaned(p)
    def test_batch_same_questions(self):self.assertEqual(call_spec(self.p,'batch')[0]['criterion'],self.p['request']['criterion'])
    def test_single_only_one_question(self):self.assertEqual([x['id'] for x in call_spec(self.p,'single','D2')[0]['criterion']['questions']],['D2'])
    def test_single_same_sources(self):self.assertEqual(call_spec(self.p,'single','D2')[0]['sources'],self.req['sources'])
    def test_bad_mode(self):
        with self.assertRaises(ValueError):call_spec(self.p,'other')
    def test_bad_dimension(self):
        with self.assertRaises(ValueError):call_spec(self.p,'single','D9')
    def test_heading_not_in_schema(self):
        r=copy.deepcopy(self.raw);r['D2']['spans']=['S1']
        with self.assertRaises(ValidationError):validate_calls(self.p,'batch',[r])
    def test_batch_valid(self):self.assertEqual(validate_calls(self.p,'batch',[self.raw])['status'],VALID)
    def test_single_merge_matches_batch(self):self.assertEqual(validate_calls(self.p,'single',[{k:v} for k,v in self.raw.items()]),validate_calls(self.p,'batch',[self.raw]))
    def test_wrong_single_order(self):
        with self.assertRaises(ValidationError):validate_calls(self.p,'single',[{k:v} for k,v in reversed(list(self.raw.items()))])
    def test_missing_call(self):
        with self.assertRaises(ValueError):validate_calls(self.p,'single',[{'D1':self.raw['D1']}])
    def test_duplicate_citation(self):
        r=copy.deepcopy(self.raw);r['D2']['spans']*=2
        with self.assertRaises(ValueError):validate_calls(self.p,'batch',[r])
    def test_no_grade(self):
        r=copy.deepcopy(self.raw);r['grade']=100
        with self.assertRaises(ValidationError):validate_calls(self.p,'batch',[r])
    def test_gap_without_span(self):
        r=copy.deepcopy(self.raw);r['D2']={'status':'EXPLICIT_GAP','spans':[]}
        with self.assertRaises(ValidationError):validate_calls(self.p,'batch',[r])
    def test_rehash_tamper(self):
        p=copy.deepcopy(self.p);p['request']['sources']['E1']['spans']['S2']='fake';p['request_sha256']=digest(p['request'])
        with self.assertRaises(ValueError):cleaned(p)
    def test_quote_exact(self):
        r=validate_calls(self.p,'batch',[self.raw]);x=r['findings'][1]['citations'][0]
        self.assertEqual(x['quote'],self.b['items'][0]['text'][x['excerpt_start']:x['excerpt_end']]);self.assertIsNone(r['grade'])
    def test_no_candidate(self):self.assertIsNone(choose({'B':dict(total=12,cases=3,valid=3,matched=9,release_ok=True,seconds=1)}))
    def test_quality_first(self):
        a=dict(total=12,cases=3,valid=3,matched=10,release_ok=True,seconds=1);b=dict(a,matched=12,seconds=10)
        self.assertEqual(choose({'B':a,'C':b}),'C')
    def test_release_gate(self):
        a=dict(total=12,cases=3,valid=3,matched=12,release_ok=False,seconds=1);self.assertIsNone(choose({'B':a}))
    def test_structure_gate(self):
        a=dict(total=12,cases=3,valid=2,matched=12,release_ok=True,seconds=1);self.assertIsNone(choose({'B':a}))
    def test_tiebreak_time(self):
        a=dict(total=12,cases=3,valid=3,matched=11,release_ok=True,seconds=5);self.assertEqual(choose({'B':a,'D':dict(a,seconds=4)}),'D')
    def test_expansion_count(self):self.assertEqual(len(EXPANSION),5);self.assertEqual(sum(len(REFERENCE[x]) for x in EXPANSION),20)
    def test_audit_missing(self):self.assertEqual(audit('clinic-weak','problem_scope',[])['matched'],0)
    def test_reference_no_leak(self):self.assertNotIn('required_reference_text',str(self.req));self.assertNotIn('expected_status_options',str(self.req))
    def test_aggregate_failed(self):
        a=aggregate([{'audit':{'matched':0,'total':4},'result':{'status':'ERROR','elapsed_seconds':2,'release_status':'RELEASE_NOT_VERIFIED','calls':[]}}]);self.assertEqual(a['valid'],0);self.assertFalse(a['release_ok'])
if __name__=='__main__':unittest.main()
