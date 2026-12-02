"""Offline tests of J1 contracts; no Ollama, VM, or agent calls."""
import copy
import unittest
from projectiq_core.judge_v2_j1.evidence import (
    SYNTHETIC,canonical,digest,dimensions,prepare_packet,validate_findings,verify_packet_source)
from projectiq_core.judge_v2_j1.runner import response_schema


def fixture():
    criterion={'id':'problem_scope','title':'Problem and scope','description':'Assess target users, measurable objectives, and explicit scope constraints.',
               'method':'JUDGMENT','applicability':'REQUIRED','allowed_evidence':['REPORT_EXCERPT'],
               'required_evidence':['REPORT_EXCERPT'],'minimum_evidence':1,
               'levels':[{'label':'Weak','descriptor':'Vague scope'},{'label':'Strong','descriptor':'Specific users and measurable goals'}]}
    def item(i,text,label='Problem statement',kind='REPORT_EXCERPT',eligible=True):
        return {'id':i,'kind':kind,'text':text,'label':label,'data':{'section':label},'eligible_for_review':eligible,
                'artifact_sha256':'a'*64,'locator':'section:'+i,'provenance':'REPORT_SNAPSHOT','limitations':[SYNTHETIC,'Bounded excerpt']}
    bundle={'items':[item('a','Receptionists and patients are the users. Prevent double booking. One site only; emergency triage excluded.'),
                     item('b','The implementation uses a database.','Architecture'),item('c','Unknown evidence','Unverified',eligible=False)],
            'report_extraction':'COMPLETE','limitations':[SYNTHETIC]}
    return bundle,criterion


class TestJ1(unittest.TestCase):
    def setUp(self):
        self.b,self.c=fixture();self.p=prepare_packet(self.b,self.c,['a','b'],['a']);self.alias=next(k for k,v in self.p['alias_map'].items() if v=='a')
    def response(self):
        q=['Receptionists and patients are the users.','Prevent double booking.','One site only; emergency triage excluded.']
        return {'findings':[{'dimension_id':d['id'],'status':'SUPPORTED','claim':q[i],'citations':[{'alias':self.alias,'quote':q[i]}]} for i,d in enumerate(self.p['request']['criterion']['dimensions'])]}
    def test_valid_findings(self):
        r=validate_findings(self.p,self.response());self.assertIsNone(r['grade']);self.assertTrue(r['teacher_review_required'])
        self.assertEqual(r['status'],'STRUCTURALLY_VALID_NOT_SEMANTICALLY_QUALIFIED')
        for f in r['findings']:
            self.assertEqual(f['semantic_status'],'UNVERIFIED_MODEL_INTERPRETATION')
            x=f['citations'][0];self.assertEqual(self.b['items'][0]['text'][x['excerpt_start']:x['excerpt_end']],x['quote'])
    def test_source_rebinding(self):self.assertTrue(verify_packet_source(self.p,self.b,self.c))
    def test_source_mutation(self):
        b=copy.deepcopy(self.b);b['items'][0]['text']+=' changed'
        with self.assertRaisesRegex(ValueError,'SOURCE_BINDING_MISMATCH'):verify_packet_source(self.p,b,self.c)
    def test_mapping_mutation(self):
        p=copy.deepcopy(self.p);p['alias_map'][self.alias]='c'
        with self.assertRaisesRegex(ValueError,'INELIGIBLE_SOURCE'):verify_packet_source(p,self.b,self.c)
    def test_provenance_mutation(self):
        p=copy.deepcopy(self.p);p['provenance'][self.alias]['locator']='elsewhere'
        with self.assertRaisesRegex(ValueError,'SOURCE_PROVENANCE_MISMATCH'):verify_packet_source(p,self.b,self.c)
    def test_no_provenance_contamination(self):
        self.assertNotIn(SYNTHETIC,canonical(self.p['request']).decode());self.assertIn(SYNTHETIC,self.p['bundle_limitations']);self.assertIn(SYNTHETIC,self.p['provenance'][self.alias]['limitations'])
        self.assertIn('Bounded excerpt',self.p['request']['evidence'][self.alias]['limitations'])
    def test_eligibility(self):
        self.assertNotIn('c',self.p['alias_map'].values());self.assertIn('c',self.p['excluded_by_policy'])
        with self.assertRaisesRegex(ValueError,'INELIGIBLE_EVIDENCE'):prepare_packet(self.b,self.c,['a','c'],['a'])
    def test_wrong_kind(self):
        b=copy.deepcopy(self.b);b['items'][1]['kind']='TEST_OBSERVATION'
        with self.assertRaisesRegex(ValueError,'INELIGIBLE_EVIDENCE'):prepare_packet(b,self.c,['a','b'],['a'])
    def test_priority_not_eligible(self):
        with self.assertRaisesRegex(ValueError,'BAD_ELIGIBLE_POOL'):prepare_packet(self.b,self.c,['a'],['b'])
    def test_unconfirmed_import(self):
        self.b['items'][0]['provenance']='IMPORTED_UNCONFIRMED'
        with self.assertRaisesRegex(ValueError,'INELIGIBLE_EVIDENCE'):prepare_packet(self.b,self.c,['a'],['a'])
    def test_duplicate_evidence_ids(self):
        self.b['items'].append(copy.deepcopy(self.b['items'][0]))
        with self.assertRaisesRegex(ValueError,'DUPLICATE_EVIDENCE_ID'):prepare_packet(self.b,self.c,['a'],['a'])
    def test_minimum_distinct_source(self):
        self.b['items'][1]['locator']=self.b['items'][0]['locator'];self.c['minimum_evidence']=2
        with self.assertRaisesRegex(ValueError,'INSUFFICIENT_PACKET_COVERAGE'):prepare_packet(self.b,self.c,['a','b'],['a'])
    def test_required_kind(self):
        self.c['allowed_evidence'].append('STATIC_SOURCE');self.c['required_evidence'].append('STATIC_SOURCE')
        with self.assertRaisesRegex(ValueError,'REQUIRED_KIND_UNAVAILABLE'):prepare_packet(self.b,self.c,['a','b'],['a'])
    def test_budget_omission(self):
        self.b['items'][1]['text']='x'*15000
        p=prepare_packet(self.b,self.c,['a','b'],['a'],max_chars=2500)
        self.assertEqual(p['omitted']['b'],'CONTEXT_BUDGET');self.assertEqual(p['request']['coverage']['omitted_count'],1)
        self.assertTrue(p['request']['coverage']['absence_is_not_proven'])
    def test_priority_budget_failure(self):
        self.b['items'][0]['text']='x'*15000
        with self.assertRaisesRegex(ValueError,'PRECHECKED_CANDIDATES_EXCEED_BUDGET'):prepare_packet(self.b,self.c,['a'],['a'],max_chars=2500)
    def test_input_immutable(self):
        b=copy.deepcopy(self.b);c=copy.deepcopy(self.c);prepare_packet(self.b,self.c,['a','b'],['a']);self.assertEqual(self.b,b);self.assertEqual(self.c,c)
    def test_custom_rubric(self):
        self.c['id']='custom';self.c['description']='Evaluate accessibility; keyboard navigation and screen-reader support.'
        p=prepare_packet(self.b,self.c,['a'],['a']);self.assertEqual(p['criterion_id'],'custom')
        for d in p['request']['criterion']['dimensions']:self.assertEqual(self.c['description'][d['start']:d['end']],d['rubric_excerpt'])
    def test_long_rubric_no_loss(self):
        self.c['description']=', '.join('aspect '+str(i) for i in range(12));self.assertEqual(dimensions(self.c)[0]['rubric_excerpt'],self.c['description'])
    def test_no_objective_or_excluded(self):
        self.c['method']='EXACT'
        with self.assertRaisesRegex(ValueError,'NOT_JUDGMENT'):prepare_packet(self.b,self.c,['a'],['a'])
        self.c['method']='JUDGMENT';self.c['applicability']='EXCLUDED'
        with self.assertRaisesRegex(ValueError,'NOT_JUDGMENT'):prepare_packet(self.b,self.c,['a'],['a'])
    def test_fake_quote(self):
        r=self.response();r['findings'][0]['citations'][0]['quote']='Fabricated evidence'
        with self.assertRaisesRegex(ValueError,'QUOTE_NOT_IN_EVIDENCE'):validate_findings(self.p,r)
    def test_unknown_alias(self):
        r=self.response();r['findings'][0]['citations'][0]['alias']='E999'
        with self.assertRaisesRegex(ValueError,'UNKNOWN_ALIAS'):validate_findings(self.p,r)
    def test_duplicate_dimension(self):
        r=self.response();r['findings'][1]['dimension_id']=r['findings'][0]['dimension_id']
        with self.assertRaisesRegex(ValueError,'UNKNOWN_OR_DUPLICATE_DIMENSION'):validate_findings(self.p,r)
    def test_missing_dimension(self):
        r=self.response();r['findings'].pop()
        with self.assertRaisesRegex(ValueError,'MISSING_DIMENSION'):validate_findings(self.p,r)
    def test_no_score_field(self):
        r=self.response();r['findings'][0]['score']=1
        with self.assertRaisesRegex(ValueError,'INVALID_FINDING_FIELDS'):validate_findings(self.p,r)
    def test_absence_scoped(self):
        r=self.response();r['findings'][0].update(status='NOT_FOUND',citations=[],claim='Not located in provided excerpts')
        self.assertEqual(validate_findings(self.p,r)['findings'][0]['scope'],'SUPPLIED_EXCERPTS_ONLY')
    def test_absence_cannot_be_certified_by_quote(self):
        r=self.response();r['findings'][0]['status']='NOT_FOUND'
        with self.assertRaisesRegex(ValueError,'ABSENCE_OR_UNCERTAINTY'):validate_findings(self.p,r)
    def test_supported_requires_quote(self):
        r=self.response();r['findings'][0]['citations']=[]
        with self.assertRaisesRegex(ValueError,'MISSING_QUOTE'):validate_findings(self.p,r)
    def test_ambiguous_quote(self):
        self.b['items'][0]['text']+=' Prevent double booking.';p=prepare_packet(self.b,self.c,['a','b'],['a']);r=self.response()
        # Fix aliases if rank changed.
        a=next(k for k,v in p['alias_map'].items() if v=='a')
        for f in r['findings']:f['citations'][0]['alias']=a
        with self.assertRaisesRegex(ValueError,'AMBIGUOUS_QUOTE'):validate_findings(p,r)
    def test_duplicate_quote(self):
        r=self.response();r['findings'][0]['citations']*=2
        with self.assertRaisesRegex(ValueError,'DUPLICATE_QUOTE'):validate_findings(self.p,r)
    def test_packet_mutation(self):
        p=copy.deepcopy(self.p);p['request']['coverage']['omitted_count']=99
        with self.assertRaisesRegex(ValueError,'PACKET_DIGEST_MISMATCH'):validate_findings(p,self.response())
    def test_schema_constrains_unknown_alias(self):
        schema=response_schema(self.p);self.assertEqual(schema.model_validate(self.response()).model_dump(),self.response());r=self.response();r['findings'][0]['citations'][0]['alias']='E999'
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):schema.model_validate(r)
    def test_stable_order(self):
        b=copy.deepcopy(self.b);b['items'].reverse();p=prepare_packet(b,self.c,['b','a'],['a']);self.assertEqual(self.p['alias_map'],p['alias_map']);self.assertEqual(self.p['request'],p['request'])
    def test_semantic_uncertainty_even_for_exact_quote(self):
        r=self.response();r['findings'][0]['claim']='Unrelated and possibly false interpretation'
        self.assertEqual(validate_findings(self.p,r)['findings'][0]['semantic_status'],'UNVERIFIED_MODEL_INTERPRETATION')

if __name__=='__main__':unittest.main()
