"""Private authored synthetic reference proxy: never included in inference.
Precision is a strict phrase-based audit, not exhaustive semantic truth.
"""
from copy import deepcopy
import hashlib
from projectiq_core.judge_v2_j1_4.reference import REF as OLD, FOCUS, EXPANSION as OLD_EXPANSION, fresh_cases as old_fresh
from projectiq_core.judge_v2_j1_4.evidence import digest
REF=deepcopy(OLD)
# Additional acceptable supporting phrases; required groups stay unchanged.
# A valid alternative paraphrase might be undercounted. Inspect all extra spans.
ALTERNATES={
 ('clinic-strong','problem_scope','D3'):('architecture and proposed tests address the acceptance goal',),
 ('clinic-reordered','problem_scope','D3'):('architecture and proposed tests address the acceptance goal',),
 ('lab-strong','technical_design','D3'):('api input validation precedes persistence','database stores equipment and time slots','authorization module handles roles'),
 ('lab-strong','testing_strategy','D1'):('retrieve it and assert the returned identifier','update it and assert that the intended record alone changes','negative test: an unauthenticated request'),
 ('lab-strong','testing_strategy','D2'):('must be rejected with no new row',),
 ('lab-strong','testing_strategy','D4'):('fresh database seeded with two records','no executed test results or production readiness are claimed'),
}
# Authored after J1.4; not blind or faculty-labelled. Include negated feature
# vs information gap, report-only limitations, and semantic alternative words.
NEW={
 'j15-museum': [('Problem statement','Visitors cannot locate available exhibit tours. Intended users are visitors and gallery staff. The kiosk lists tours. The acceptance target is to display a tour list within two seconds. Deployment is limited to one museum. Ticket sales are explicitly excluded.'),('Architecture','A touchscreen reads a tour catalogue.'),('Testing','A planned check requests the tour list.'),('Conclusion','Visitors cannot purchase tickets through the kiosk. Latency measurements are outside this report.')],
 'j15-workshop': [('Problem statement','The project helps organize workshop tools. The target users are not named. Intended users are workshop technicians. The service tracks tools. Measurable objectives are not stated. Project scope is not documented.'),('Architecture','A service stores tool identifiers.'),('Testing','No tests have been executed.'),('Conclusion','Battery measurements are outside this report. The program rejects invalid identifiers.')],
}
P=lambda *g:('PRESENT',g)
G=lambda *g:('EXPLICIT_GAP',g)
NF=('NOT_FOUND',())
REF['j15-museum','problem_scope']=[P(('visitors cannot locate available exhibit tours',)),P(('intended users are visitors and gallery staff',)),P(('kiosk lists tours','display a tour list within two seconds')),P(('display a tour list within two seconds',)),P(('deployment is limited to one museum',)),P(('ticket sales are explicitly excluded',))]
REF['j15-workshop','problem_scope']=[P(('helps organize workshop tools',)),('CONFLICT',(('target users are not named',),('intended users are workshop technicians',))),P(('service tracks tools','helps organize workshop tools')),G(('measurable objectives are not stated',)),G(('project scope is not documented',)),NF]
ALTERNATES['j15-museum','problem_scope','D6']=('visitors cannot purchase tickets through the kiosk',)
EXPANSION=(*OLD_EXPANSION,*((n,'problem_scope') for n in NEW))
FOCUS_JOBS=tuple((n,'problem_scope') for n in FOCUS)


def all_fresh(template):
    cases=old_fresh(template)
    for name,sections in NEW.items():
        x=deepcopy(template);x.update(id=name,family=name,split='development',mode='qualitative',expected={},decisions=[],expected_error=None,note='J1.5 authored synthetic diagnostic fixture, not blind or faculty-labelled.',pair=None,repeat=None,label_origin='synthetic J1.5')
        b=x['bundle'];b['submission_id']=name;b['repository_commit']=None
        chunks=[label+'\n'+text+'\n\n' for label,text in sections];report=''.join(chunks);sha=hashlib.sha256(report.encode()).hexdigest();b['report_sha256']=b['extracted_text_sha256']=sha;b['evaluation_sha256']=digest({'fixture':name,'report':sha});b['items']=[];start=0
        for (label,_),chunk in zip(sections,chunks):
            end=start+len(chunk);b['items'].append({'id':'E-'+digest([name,start,end])[:24],'agent':'report','kind':'REPORT_EXCERPT','label':label,'text':chunk,'artifact_sha256':sha,'locator':f'extracted_text:{start}:{end}','provenance':'REPORT_SNAPSHOT','eligible_for_review':True,'limitations':['SYNTHETIC BENCHMARK ONLY: normalized fixture, not a verified submission or native receipt.'],'data':{'section':label,'start':start,'end':end}});start=end
        cases[name]=x
    return cases


def audit(name,cid,findings):
    expected=REF[name,cid];by={f['dimension_id']:f for f in findings};rows=[]
    for i,(status,groups) in enumerate(expected,1):
        did=f'D{i}';f=by.get(did,{});cites=f.get('citations',[]);quotes=[c['quote'].lower() for c in cites]
        allphrases=[p.lower() for group in groups for p in group];extras=ALTERNATES.get((name,cid,did),())
        relevant=[any(p in q for p in (*allphrases,*extras)) for q in quotes]
        # Group recall uses individual spans, never phrase matches assembled across citations.
        found=[any(any(p.lower() in q for p in group) for q in quotes) for group in groups]
        same=f.get('status')==status; flags=f.get('review_flags',[])
        rows.append({'dimension_id':did,'expected_status':status,'actual_status':f.get('status'),'status_match':same,'required_groups':groups,'group_hits':sum(found),'group_total':len(groups),'selected_count':len(quotes),'relevant_count':sum(relevant),'irrelevant_citations':[c for c,ok in zip(cites,relevant) if not ok],'citations':cites,'match':same and all(found) and (bool(groups) or not quotes),'strict_match':same and all(found) and all(relevant) and (bool(groups) or not quotes),'review_flags':flags})
    return {'rows':rows,'semantic_qualification':False,'grade':None}


def summarize(records):
    rows=[x for r in records for x in r['audit']['rows']];chosen=sum(r['selected_count'] for r in rows);relevant=sum(r['relevant_count'] for r in rows);groups=sum(r['group_total'] for r in rows);hits=sum(r['group_hits'] for r in rows)
    neg=[r for r in rows if r['expected_status']!='PRESENT'];pos=[r for r in rows if r['expected_status']=='PRESENT'];critical={'POSITIVE_CITES_ONLY_EXPLICIT_GAP','EXPLICIT_GAP_NOT_RECONCILED','REPORT_SCOPE_NOT_PROJECT_SCOPE','RUNTIME_NOT_INDEPENDENTLY_OBSERVED','POSSIBLE_COMPETING_POSITIVE_EVIDENCE','CROSS_DIMENSION_CUE_NOT_RECONCILED','GAP_REQUIRES_SEMANTIC_REVIEW','POSSIBLE_RELEVANT_EVIDENCE_NOT_SELECTED'}
    return {'jobs':len(records),'valid':sum(r.get('result',{}).get('status')=='FACTS_STRUCTURALLY_VALID_REVIEW_REQUIRED' for r in records),'matched':sum(r['match'] for r in rows),'strict_matched':sum(r['strict_match'] for r in rows),'total':len(rows),'status_matched':sum(r['status_match'] for r in rows),'citation_precision':relevant/chosen if chosen else None,'citation_recall':hits/groups if groups else None,'selected_citations':chosen,'relevant_citations':relevant,'required_groups':groups,'matched_groups':hits,'positive_matched':sum(r['strict_match'] for r in pos),'positive_total':len(pos),'negative_matched':sum(r['strict_match'] for r in neg),'negative_total':len(neg),'critical_flags':sum(sum(f in critical for f in r['review_flags']) for r in rows)}


def qualifies(s,jobs,total):
    import math
    # Strict agreement, not just recall; abstentions stay in denominator.
    return (s['jobs']==s['valid']==jobs and s['total']==total and s['strict_matched']>=math.ceil(total*.85) and s['citation_precision'] is not None and s['citation_precision']>=.90 and s['citation_recall'] is not None and s['citation_recall']>=.85 and s['positive_matched']>=math.ceil(s['positive_total']*.80) and s['negative_matched']>=math.ceil(s['negative_total']*.80) and s['critical_flags']==0)


def availability(name,cid,packet,h):
    """Private audit of missing reference groups, not model input or selection."""
    from projectiq_core.judge_v2_j1_4.evidence import inventory
    sources,_=inventory(packet);rows=[]
    for i,(_,groups) in enumerate(REF[name,cid],1):
        did=f'D{i}';ids=h['request']['questions'][did]['candidate_spans']
        for group in groups:
            pool=[sid for sid,s in sources.items() if any(p.lower() in s['text'].lower() for p in group)]
            selectable=[sid for sid in pool if sid in ids]
            rows.append({'dimension_id':did,'reference_group':group,'in_packet':pool,'selectable':selectable,'status':'AVAILABLE' if selectable else 'CANDIDATE_POOL_OMISSION' if pool else 'UPSTREAM_PACKET_OMISSION'})
    return {'required_groups':len(rows),'available_groups':sum(r['status']=='AVAILABLE' for r in rows),'rows':rows}


def interpretation_summary(records,coverage):
    """Secondary diagnostic only. Keep full end-to-end stats separately.
    A dimension with missing reference evidence is not a model-only test.
    """
    blocked={(x['case_id'],x['criterion_id'],r['dimension_id']) for x in coverage for r in x['rows'] if r['status']!='AVAILABLE'}
    filtered=[]
    for row in records:
        k=(row['case_id'],row['criterion_id']);filtered.append({**row,'audit':{'rows':[r for r in row['audit']['rows'] if (*k,r['dimension_id']) not in blocked]}})
    return {'stats':summarize(filtered),'excluded_dimensions':[list(k) for k in sorted(blocked)],'qualification':False}
