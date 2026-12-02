"""Test-only reference cues; never included in model requests.
Not independent faculty labels; known development examples only.
"""
from scripts.judge_v2_j1_2_replay import REFERENCE as ORIGINAL
from copy import deepcopy
FOCUS=tuple(ORIGINAL)
REFERENCE={(name,'problem_scope'):deepcopy(ref) for name,ref in ORIGINAL.items()}
REFERENCE['clinic-reordered','problem_scope']=deepcopy(ORIGINAL['clinic-strong'])
REFERENCE['clinic-plain','problem_scope']={
 'D1':(['SUPPORTED'],['phone bookings create conflicting appointment slots']),
 'D2':(['SUPPORTED'],['receptionists and patients']),
 'D3':(['SUPPORTED'],['prevent double-booking a clinician slot']),
 'D4':(['SUPPORTED'],['one site only','emergency triage and medical records are outside the scope'])}
REFERENCE['lab-strong','problem_scope']={
 'D1':(['SUPPORTED'],['shared equipment bookings conflict during practical sessions']),
 'D2':(['SUPPORTED'],['laboratory assistants and students']),
 'D3':(['SUPPORTED'],['prevent overlapping reservations for a device']),
 'D4':(['SUPPORTED'],['scope is restricted to one site','external laboratory access and offline use are explicitly excluded'])}
REFERENCE['lab-strong','technical_design']={
 'D1':(['SUPPORTED','PARTIALLY_SUPPORTED'],['central database enforces consistency']),
 'D2':(['SUPPORTED','PARTIALLY_SUPPORTED'],['central database enforces consistency']),
 'D3':(['SUPPORTED'],['browser interface calls a booking service']),
 'D4':(['SUPPORTED'],['central database enforces consistency but makes offline booking unavailable'])}
REFERENCE['lab-strong','testing_strategy']={
 'D1':(['SUPPORTED','PARTIALLY_SUPPORTED'],['fresh database seeded with two records']),
 'D2':(['SUPPORTED','PARTIALLY_SUPPORTED'],['expect http 201 and exactly one new record']),
 'D3':(['SUPPORTED'],['unauthenticated request or overlapping booking must be rejected']),
 'D4':(['SUPPORTED','PARTIALLY_SUPPORTED'],['reset state before each scenario'])}
EXPANSION=tuple(k for k in REFERENCE if k[0] not in FOCUS)

def audit(name,cid,findings):
    ref=REFERENCE[name,cid]; by={f['dimension_id']:f for f in findings}; rows=[]
    for dim,(statuses,need) in ref.items():
        f=by.get(dim,{});quotes=[x['quote'] for x in f.get('citations',[])];joined=' '.join(quotes).lower()
        ok=f.get('status') in statuses; relevant=all(x in joined for x in need)
        rows.append({'dimension':dim,'status':f.get('status'),'quotes':quotes,'expected_status_options':statuses,'required_reference_text':need,'status_match':ok,'reference_text_match':relevant,'match':ok and relevant})
    return {'matched':sum(r['match'] for r in rows),'total':len(rows),'rows':rows,'semantic_qualification':False}
