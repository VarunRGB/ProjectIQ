"""Development-only factual reference labels, never used in request building.
These are authored synthetic expectations, not faculty judgments or blind data.
"""
from copy import deepcopy
from .evidence import digest
import hashlib

# A reference requires each group to match at least one cited phrase. Empty
# groups are used only for scoped NOT_FOUND/UNASSESSABLE expectations.
def present(*groups):return ('PRESENT',groups)
def gap(*groups):return ('EXPLICIT_GAP',groups)
NF=('NOT_FOUND',())
FOCUS=('clinic-weak','clinic-adequate','clinic-strong')
REF={
 ('clinic-weak','problem_scope'):[present(('website for appointment management',)),gap(('users and scope are not specified',)),present(('makes tasks easier','website for appointment management','create an appointment')),NF,gap(('users and scope are not specified',)),NF],
 ('clinic-adequate','problem_scope'):[present(('phone bookings create conflicting appointment slots',)),present(('receptionists and patients',)),present(('create an appointment and view existing records',)),NF,present(('intended for one site',)),NF],
 ('clinic-strong','problem_scope'):[present(('phone bookings create conflicting appointment slots',)),present(('receptionists and patients',)),present(('creating, retrieving and updating appointment records','prevent double-booking a clinician slot')),present(('prevent double-booking a clinician slot',)),present(('scope is restricted to one site',)),present(('emergency triage and medical records are explicitly excluded',))],
 ('clinic-plain','problem_scope'):[present(('phone bookings create conflicting appointment slots',)),present(('receptionists and patients',)),present(('create an appointment, read and update records','prevent double-booking a clinician slot')),present(('prevent double-booking a clinician slot',)),present(('one site only',)),present(('emergency triage and medical records are outside the scope',))],
 ('garden-adequate','problem_scope'):[present(('stock records drift',)),present(('plant nursery workers and customers',)),present(('create a reservation and view existing records',)),NF,present(('intended for one site',)),NF],
 ('lab-strong','technical_design'):[present(('central database enforces consistency',)),present(('central database enforces consistency',)),present(('browser interface calls a booking service',)),present(('central database enforces consistency but makes offline booking unavailable',))],
 ('lab-strong','testing_strategy'):[present(('fresh database seeded with two records','submit a valid request to create a booking')),present(('expect http 201 and exactly one new record','assert the returned identifier','assert that the intended record alone changes')),present(('unauthenticated request or overlapping booking must be rejected',)),present(('reset state before each scenario','limitations include load and accessibility testing','these are proposed tests, not executed results'))],
}
REF['clinic-reordered','problem_scope']=deepcopy(REF['clinic-strong','problem_scope'])
# New short reports, not derived by rewording the clinic fixture. No actual
# student data. Generated from the frozen rubric and a synthetic bundle template.
FRESH={
 'j14-transit': [('Problem statement','Bus dispatchers lose track of delayed vehicles. The intended users are dispatchers and route supervisors. The dashboard displays current vehicle locations. The acceptance target is to flag a delay within 30 seconds. Deployment is limited to a single depot. Fare collection is explicitly excluded.'),('Architecture','A map interface reads the location feed.'),('Testing','A planned test sends a delayed location update.'),('Conclusion','The report does not cover production measurements.')],
 'j14-archive': [('Problem statement','The project is a digital archive to make files easier to find. The intended users are not identified. Measurable objectives are not specified. Project scope is not defined.'),('Architecture','A server stores files.'),('Testing','Tests have not been executed.'),('Conclusion','Storage measurements are outside this report.')],
 'j14-sensor': [('Problem statement','Flood sensors send duplicate alerts. Intended users are emergency coordinators. The service deduplicates alerts. The acceptance objective is to emit at most one notification per incident. Deployment is restricted to a single district. Weather forecasting is explicitly excluded.'),('Architecture','The service receives sensor events.'),('Testing','A planned test sends duplicate events.'),('Conclusion','The intended users are not identified.')],
}
REF['j14-transit','problem_scope']=[present(('dispatchers lose track of delayed vehicles',)),present(('dispatchers and route supervisors',)),present(('displays current vehicle locations','flag a delay within 30 seconds')),present(('flag a delay within 30 seconds',)),present(('limited to a single depot',)),present(('fare collection is explicitly excluded',))]
REF['j14-archive','problem_scope']=[present(('make files easier to find',)),gap(('intended users are not identified',)),present(('make files easier to find',)),gap(('measurable objectives are not specified',)),gap(('project scope is not defined',)),NF]
REF['j14-sensor','problem_scope']=[present(('flood sensors send duplicate alerts',)),('CONFLICT',(('intended users are emergency coordinators',),('intended users are not identified',))),present(('service deduplicates alerts','emit at most one notification per incident')),present(('at most one notification per incident',)),present(('restricted to a single district',)),present(('weather forecasting is explicitly excluded',))]
EXPANSION=(('clinic-plain','problem_scope'),('clinic-reordered','problem_scope'),('garden-adequate','problem_scope'),('lab-strong','technical_design'),('lab-strong','testing_strategy'),*((n,'problem_scope') for n in FRESH))


def fresh_cases(template):
    cases={}
    for name,sections in FRESH.items():
        x=deepcopy(template);x.update(id=name,family=name,split='development',mode='qualitative',expected={},decisions=[],expected_error=None,note='J1.4 newly authored synthetic development fixture; not blind or faculty-labelled.',pair=None,repeat=None,label_origin='synthetic J1.4')
        b=x['bundle'];b['submission_id']=name;b['repository_commit']=None
        chunks=[label+'\n'+text+'\n\n' for label,text in sections];report=''.join(chunks);sha=hashlib.sha256(report.encode()).hexdigest();b['report_sha256']=b['extracted_text_sha256']=sha;b['evaluation_sha256']=digest({'fixture':name,'report':sha});b['items']=[];start=0
        for (label,_),chunk in zip(sections,chunks):
            end=start+len(chunk);b['items'].append({'id':'E-'+digest([name,start,end])[:24],'agent':'report','kind':'REPORT_EXCERPT','label':label,'text':chunk,'artifact_sha256':sha,'locator':f'extracted_text:{start}:{end}','provenance':'REPORT_SNAPSHOT','eligible_for_review':True,'limitations':['SYNTHETIC BENCHMARK ONLY: normalized fixture, not a verified submission or native receipt.'],'data':{'section':label,'start':start,'end':end}});start=end
        cases[name]=x
    return cases


def audit(name,cid,findings):
    expected=REF[name,cid];by={f['dimension_id']:f for f in findings};rows=[]
    for i,(status,groups) in enumerate(expected,1):
        did=f'D{i}';f=by.get(did,{});quotes=[c['quote'] for c in f.get('citations',[])];text=' '.join(quotes).lower();same=f.get('status')==status;relevant=all(any(phrase in text for phrase in group) for group in groups)
        # A reference match does not erase unresolved deterministic warnings.
        rows.append({'dimension_id':did,'expected_status':status,'required_phrase_groups':groups,'status':f.get('status'),'quotes':quotes,'status_match':same,'reference_match':relevant,'match':same and relevant,'review_flags':f.get('review_flags',[])})
    return {'matched':sum(r['match'] for r in rows),'total':len(rows),'rows':rows,'semantic_qualification':False}
