"""Private, detached replay of a saved C2 diagnostics ZIP. No production writes.

By default no Ollama, external lookups, Integrity or executioner. --live runs
only a fresh rubric proposal against the detached evidence; not a faculty grade.
"""
from __future__ import annotations
import argparse,hashlib,json,os,sys,time,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from projectiq_core.phase2.contracts import EvidenceBundle,Rubric,Decision,DecisionSet
from projectiq_core.phase2.scoring import assess,empty_decisions
from projectiq_core.c3_hybrid import conflict_notice,repair_candidate,NARRATIVE_CODES
from projectiq_core.c3_recovery import repair_request


def load_archive(path):
    wanted={'rubric/evidence.json','rubric/rubric.json','rubric/decisions.json','rubric/assessment.json','rubric/proposal_diagnostics.json','collection/native/research.json'}
    out={}
    with zipfile.ZipFile(path) as z:
        for item in z.infolist():
            name=item.filename.replace('\\','/')
            if name not in wanted:continue
            if name in out or item.file_size>16*1024*1024:raise ValueError('DUPLICATE_OR_OVERSIZED_ARCHIVE_MEMBER')
            out[name]=json.loads(z.read(item))
    if set(out)!=wanted:raise ValueError('REPLAY_ARCHIVE_INCOMPLETE')
    return out


def trial(bundle,rubric,raw,aliases):
    try:
        d=Decision(source='MODEL',**(raw|{'evidence_ids':[aliases.get(i,i) for i in raw['evidence_ids']]}))
        base=empty_decisions(bundle,rubric)
        trial=DecisionSet(evidence_sha256=base.evidence_sha256,rubric_sha256=base.rubric_sha256,decisions=[d])
        a=assess(bundle,rubric,trial,include_details=False)
        row=next(c for c in a.criteria if c.id==d.criterion_id)
        return {'code':'PROPOSAL_ACCEPTED' if row.status=='PROPOSED' else 'MODEL_DEFERRED','level':row.level_id,'review_flags':row.review_flags}
    except ValueError as exc:return {'code':str(exc)[:500]}


def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--report',type=Path);p.add_argument('--expect-t3',action='store_true',help='Enforce exact known C2 live regression cases');p.add_argument('--live',action='store_true',help='Run local rubric ONLY on a detached copy of saved evidence');a=p.parse_args()
    if a.out.exists():raise SystemExit('Output exists. Choose a fresh private path.')
    data=load_archive(a.archive);old=EvidenceBundle.model_validate(data['rubric/evidence.json']);r=Rubric.model_validate(data['rubric/rubric.json']);saved=DecisionSet.model_validate(data['rubric/decisions.json'])
    old_assessment=assess(old,r,saved).model_dump(mode='json');historical=old_assessment==data['rubric/assessment.json']
    # Deliberate detached profile overlay for comparison. Do not persist it as
    # a production collection or edit any historical evidence/receipt/decision.
    def profile(v):return old.model_copy(deep=True,update={'observations':{**old.observations,'assessment_upgrade':v}})
    stage_a=profile('C3A');new=profile('C3D')
    notice=conflict_notice(new);rows=[];failures=[]
    if not historical:failures.append('HISTORICAL_ASSESSMENT_CHANGED')
    log=data['rubric/proposal_diagnostics.json']; batches=log['batches']
    for batch in batches:
        attempts=[('initial',batch)]+[('recovery',x['diagnostics']) for x in batch.get('recovery_attempts',[]) if x.get('diagnostics')]
        for label,attempt in attempts:
            aliases=attempt.get('candidate_alias_map',{})
            for raw in (attempt.get('decoded_response') or {}).get('decisions',[]):
                cid=raw['criterion_id'];before=trial(old,r,raw,aliases);after_a=trial(stage_a,r,raw,aliases);after=trial(new,r,raw,aliases)
                row={'criterion':cid,'attempt':label,'draft_level':raw.get('level_id'),'historical':before,'c3a':after_a,'c3d':after,'old_prompt_characters':attempt.get('prompt_characters')}
                if after['code'] in NARRATIVE_CODES:
                    from projectiq_core.phase2.suggest import Suggestion
                    item=Suggestion.model_validate(raw);mapped=[aliases.get(i,i) for i in item.evidence_ids]
                    draft=repair_candidate(item,mapped,after['code']);base=empty_decisions(new,r);deferred=Decision(criterion_id=cid,source='MODEL',action='DEFER',rationale='Private replay of a rejected draft.')
                    dec=DecisionSet(evidence_sha256=base.evidence_sha256,rubric_sha256=base.rubric_sha256,decisions=[deferred])
                    try:prompt=repair_request(new,r,dec,cid,draft);row['compact_prompt_characters']=len(prompt)
                    except ValueError as exc:row['compact_precheck_error']=str(exc)
                rows.append(row)
    if a.expect_t3:
        if old.observations.get('assessment_upgrade')!='C2D':failures.append('WRONG_T3_PROFILE')
        if not notice or '1, 7, 10' not in notice or '3 reference(s)' not in notice:failures.append('MISSING_T3_CONFLICT_DISCLOSURE')
        design=[x for x in rows if x['criterion']=='technical_design'];research=[x for x in rows if x['criterion']=='research']
        if not design or any(x['historical']['code']!='VAGUE_UNSUPPORTED_LIMITATION' or x['c3d']['code']!='VAGUE_UNSUPPORTED_LIMITATION' or not x.get('compact_prompt_characters') for x in design):failures.append('DESIGN_REPLAY_OR_REPAIR_PLAN_FAILED')
        if not research or any(x['historical']['code']!='RESEARCH_CONFLICT_DISCLOSURE_REQUIRED' or x['c3a']['code']!='PROPOSAL_ACCEPTED' for x in research):failures.append('RESEARCH_DISCLOSURE_REPLAY_FAILED')
    roles=[]
    if a.report:
        if hashlib.sha256(a.report.read_bytes()).hexdigest()!=old.report_sha256:raise ValueError('REPORT_DIGEST_MISMATCH')
        from projectiq_research.document_parser import load_document
        from projectiq_research.agent import analyze_document
        from projectiq_research.relevance_context import prepare_relevance_context
        from projectiq_research.c3_roles import refine_role
        doc=load_document(a.report);ex=analyze_document(a.report,verify=False);ctx=prepare_relevance_context(doc,ex)
        native=data['collection/native/research.json'];ver=native['verification_results'];rel=native['relevance_results'];papers=native['papers']
        if len(ex.papers)!=len(papers) or any(x.raw!=y.get('raw') for x,y in zip(ex.papers,papers)):raise ValueError('REFERENCE_REPLAY_IDENTITY_MISMATCH')
        for i,(v,row) in enumerate(zip(ver,rel)):
            result=refine_role({k:row.get(k) for k in ('citation_role','role_support','role_task_terms','reported_method_use','role_limitation')},status=v['status'],title=v.get('verified_title') or ex.papers[i].title,abstract=v.get('verified_abstract'),contexts=ctx.citation_contexts.get(i,[]),claims=ctx.citation_claims.get(i,[]),independent=ctx.independent_methodology_passages,method_sentences=ctx.method_sentences,classification=row['classification'])
            roles.append({'reference':i+1,'status':v['status'],'before_role':row.get('citation_role'),'after_role':result['citation_role'],'role_support':result['role_support'],'reported_use_count':len(result['reported_method_use'])})
        if a.expect_t3 and (len(roles)!=11 or roles[8]['reported_use_count']==0):failures.append('SAM_REPORTED_USE_NOT_RECOVERED')
    result={'status':'PASS' if not failures else 'FAIL','failures':failures,'historical_assessment_unchanged':historical,'deterministic_notice':notice,'replays':rows,'role_replay':roles,'scope':'Detached replay, not an evaluation receipt or faculty grade. Old neural semantic scores are unchanged.'}
    if a.live and not failures:
        from projectiq_summarizer.config import Settings
        from projectiq_summarizer.llm import OllamaClient
        from projectiq_core.phase2.suggest import propose,plan_batches,recover_rejected
        settings=Settings();llm=OllamaClient(settings);llm.check();decisions=empty_decisions(new,r);batch_logs=[];start=time.monotonic()
        for ids in plan_batches(new,r,existing=decisions):
            diag={};decisions=propose(new,r,llm,criterion_ids=ids,existing=decisions,diagnostics=diag,progress=lambda s:print(s,flush=True));decisions,error=recover_rejected(new,r,llm,decisions,diag,progress=lambda s:print(s,flush=True));batch_logs.append(diag)
            if error:break
        assessment=assess(new,r,decisions,include_details=False)
        result['live_rubric_only']={'seconds':round(time.monotonic()-start,3),'assessment':assessment.model_dump(mode='json'),'decisions':decisions.model_dump(mode='json'),'batches':batch_logs,'scope':'Detached saved C2 evidence; no fresh collection, no faculty grade.'}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,ensure_ascii=False)
    print(json.dumps({k:v for k,v in result.items() if k not in ('replays','live_rubric_only')},indent=2,ensure_ascii=False));print('Detailed replay:',a.out)
    return int(bool(failures))
if __name__=='__main__':raise SystemExit(main())
