"""J0-B through E: synthetic benchmark freeze, production-seam runner, qualification.
Run only on the frozen Judge v1 baseline. No agent collection, remote LLM or VM.
"""
from __future__ import annotations
import argparse, csv, json, math, statistics, sys, time
from pathlib import Path
from collections import Counter
from copy import deepcopy
from . import judge_v2_j0 as j0
from .judge_v2_corpus import build_corpus, SCHEMA

PIN='430e30ecebe3e1bcdb76a716f9f8ec02c6af296b'
TREE='5a7f681158d46059641781e1865b255d0019020b'
FILES=('scripts/judge_v2_corpus.py','scripts/judge_v2_benchmark.py','tests/test_judge_v2_benchmark.py','docs/JUDGE_V2_J0BCDE.md')
VERSION='judge-v2-j0-full/1'
# Measured in the user's archived J0-A pilot, not guessed from a model tag.
PILOT_MODEL_DIGEST='46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e'
PILOT_OLLAMA_VERSION='0.40.19'


def source_guard(root):
    root=Path(root).resolve(); git=lambda *a,**kw:j0.git(root,*a,**kw)
    if Path(git('rev-parse','--show-toplevel').stdout.decode().strip()).resolve()!=root:raise ValueError('RUN_FROM_REPO_ROOT')
    if git('rev-parse',PIN+'^{tree}').stdout.decode().strip()!=TREE:raise ValueError('BASELINE_TREE_MISMATCH')
    if git('merge-base','--is-ancestor',PIN,'HEAD',allowed=(0,1)).returncode:raise ValueError('WRONG_BASELINE_ANCESTRY')
    excl=[':(exclude)'+f for f in FILES]
    for args in [('diff','--quiet',PIN,'--','.',*excl),('diff','--cached','--quiet',PIN,'--','.',*excl)]:
        if git(*args,allowed=(0,1)).returncode:raise ValueError('BASELINE_CHANGED')
    import os,hashlib
    for e in git('ls-files','-v','-z').stdout.split(b'\0'):
        if e and (e[:1].islower() or e[:1]==b'S'):raise ValueError('HIDDEN_INDEX_FLAGS')
    untracked=[os.fsdecode(p) for p in git('ls-files','--others','--exclude-standard','-z').stdout.split(b'\0') if p]
    if any(p not in FILES and (p.startswith(j0.SCOPES) or '/' not in p and p.endswith(('.py','.json','.toml'))) for p in untracked):raise ValueError('UNTRACKED_SOURCE')
    hashes={}
    for f in FILES:
        p=root/f
        if not p.is_file() or p.is_symlink():raise ValueError('BENCHMARK_FILE_MISSING_OR_LINKED')
        # Normalize checkout line endings; code bytes otherwise exact.
        hashes[f]=hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n')).hexdigest()
    return {'baseline_commit':j0.BASE,'j0a_commit':PIN,'j0a_tree':TREE,'benchmark_files':hashes}


def validate_corpus(corpus):
    if corpus['schema']!=SCHEMA or len(corpus['cases'])!=70:raise ValueError('BAD_CORPUS_SIZE')
    cases=corpus['cases']; ids={c['id'] for c in cases}
    if len(ids)!=70:raise ValueError('DUPLICATE_CASE')
    for c in cases:
        if set(c['expected'])!={x['id'] for x in c['rubric']['criteria']}:raise ValueError('REFERENCE_CRITERIA_MISMATCH')
        if c['pair'] and c['pair'] not in ids:raise ValueError('BAD_PAIR')
        for e in c['expected'].values():
            if e['kind']=='band' and not 0<=e['min']<=e['max']<=1:raise ValueError('BAD_BAND')
            if e['kind']=='exact' and e['fraction'] is not None and not 0<=e['fraction']<=1:raise ValueError('BAD_FRACTION')
    return corpus


def require_baseline_config(config):
    if (config['model'],config['num_ctx'],config['timeout_s'],config['seed'],config['judge_samples'])!=('llama3.1:8b',8192,600,42,1):
        raise ValueError('J0_REQUIRES_ORIGINAL_PILOT_CONFIGURATION')
    j0.validate_local_url(config['ollama_url'])


def require_baseline_model(identity):
    if identity['digest'].removeprefix('sha256:')!=PILOT_MODEL_DIGEST or identity['ollama_version']!=PILOT_OLLAMA_VERSION:
        raise ValueError('MODEL_OR_OLLAMA_VERSION_DIFFERS_FROM_J0A_PILOT')


def freeze(root,out):
    guard=source_guard(root);corpus=validate_corpus(build_corpus());s,config=j0.settings_snapshot();config={**config,'execution_path':'phase2.plan_batches/prepare/propose/recover_rejected/assess','batch_size':3}
    require_baseline_config(config)
    env=j0.environment();lock={'schema':VERSION,'source':guard,'settings':config,'environment':env,'environment_sha256':j0.digest(env),'corpus_sha256':j0.digest(corpus),'created_utc':j0.now(),'labels':'AUTHORED_SYNTHETIC_ONLY','j0a_model_digest':PILOT_MODEL_DIGEST,'j0a_ollama_version':PILOT_OLLAMA_VERSION}
    out.mkdir(parents=True,exist_ok=False);j0.write_new(out/'corpus.json',corpus);j0.write_new(out/'lock.json',lock)
    # Human review template, not fabricated teacher scores. Synthetic fixture IDs only.
    with (out/'faculty_reference_template.csv').open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(['case_id','criterion_id','reviewer_id','fraction_0_to_1','rationale','evidence_ids'])
        for c in corpus['cases']:
            if c['mode']=='qualitative':
                for cid in c['expected']:w.writerow([c['id'],cid,'','','',''])
    print('Frozen:',len(corpus['cases']),'cases',Counter(c['mode'] for c in corpus['cases']), '|',out,flush=True)
    return lock


def check(root,folder):
    lock=j0.read_json(folder/'lock.json');corpus=validate_corpus(j0.read_json(folder/'corpus.json'));s,config=j0.settings_snapshot();config={**config,'execution_path':'phase2.plan_batches/prepare/propose/recover_rejected/assess','batch_size':3}
    if lock['schema']!=VERSION or source_guard(root)!=lock['source']:raise ValueError('SOURCE_LOCK_MISMATCH')
    if j0.digest(config)!=j0.digest(lock['settings']):raise ValueError('SETTINGS_CHANGED')
    if j0.digest(j0.environment())!=lock['environment_sha256'] or j0.digest(lock['environment'])!=lock['environment_sha256']:raise ValueError('ENVIRONMENT_CHANGED')
    if j0.digest(corpus)!=lock['corpus_sha256'] or j0.digest(build_corpus())!=lock['corpus_sha256']:raise ValueError('CORPUS_CHANGED')
    return lock,corpus,s


def expected_error(exc):
    from pydantic import ValidationError
    if isinstance(exc,ValidationError):return 'VALIDATION_ERROR'
    if isinstance(exc,ValueError) and str(exc).isascii() and str(exc).replace('_','').isalnum():return str(exc)
    return type(exc).__name__


def execute_case(c, s, config, *, mode, identity=None):
    """Run exactly the Judge production seam, with synthetic normalized evidence.
    Production source receipts and agents are intentionally outside this benchmark.
    """
    from projectiq_core.phase2.contracts import EvidenceBundle,Rubric,DecisionSet,Decision
    from projectiq_core.phase2.scoring import assess,empty_decisions
    from projectiq_core.phase2.suggest import plan_batches,prepare,propose,recover_rejected
    from projectiq_core.def_telemetry import Sampler,model_metrics
    from projectiq_core.resources import release_ollama_model
    from projectiq_summarizer.llm import OllamaClient
    llm=None;release='NOT_REQUESTED';metrics=[];diagnostics=[];error=None;assessment=None;decisions=None;batches=[];prepared_calls=0;cancelled=False;after=None;sample=Sampler()
    with sample:
        try:
            b=EvidenceBundle.model_validate(c['bundle']);r=Rubric.model_validate(c['rubric']);d=empty_decisions(b,r)
            if c['decisions']:
                d=DecisionSet(evidence_sha256=d.evidence_sha256,rubric_sha256=d.rubric_sha256,decisions=[Decision.model_validate(x) for x in c['decisions']])
            assess(b,r,d,include_details=False)
            if c['mode'] in ('qualitative','precheck'):
                common=dict(max_chars=config['max_chars'],seed=s.seed,progress=lambda m:print(m,flush=True))
                batches=plan_batches(b,r,existing=d,max_chars=config['max_chars'],batch_size=3)
                prepared=[prepare(b,r,criterion_ids=ids,existing=d,max_chars=config['max_chars']) for ids in batches]
                prepared_calls=sum(bool(p[2]) for p in prepared)
                if c['mode']=='precheck' and prepared_calls: # Never send a supposedly blocked test to an LLM.
                    error='PRECHECK_WOULD_CALL_MODEL'
                else:
                    if mode=='live' and prepared_calls:
                        if j0.digest(j0.model_identity(s))!=j0.digest(identity):raise RuntimeError('MODEL_IDENTITY_CHANGED')
                        llm=OllamaClient(s);llm.check()
                    for ids in batches:
                        log={};diagnostics.append(log)
                        d=propose(b,r,llm,criterion_ids=ids,existing=d,preview=mode!='live' and c['mode']=='qualitative',diagnostics=log,**common)
                        if mode=='live' and llm is not None:
                            d,failed=recover_rejected(b,r,llm,d,log,max_chars=config['max_chars'],seed=s.seed,progress=common['progress'])
                            if failed:error='RECOVERY_INFERENCE_FAILED';break
            assessment=assess(b,r,d).model_dump(mode='json');decisions=d.model_dump(mode='json')
        except KeyboardInterrupt:
            error='CANCELLED';cancelled=True
        except Exception as exc:
            error=expected_error(exc)
            # Retain completed earlier batches even if the next inference fails.
            if c['mode']=='qualitative' and 'd' in locals() and 'b' in locals() and 'r' in locals():
                try:assessment=assess(b,r,d).model_dump(mode='json');decisions=d.model_dump(mode='json')
                except Exception:pass
        finally:
            if llm is not None:
                metrics=model_metrics(llm)
                try:release=release_ollama_model(llm)
                finally:llm.http.close()
                try:
                    after=j0.model_identity(s)
                    if j0.digest(after)!=j0.digest(identity):error=error or 'MODEL_IDENTITY_CHANGED'
                except Exception as exc:error=error or ('POST_MODEL_CHECK_'+type(exc).__name__)
    return {'case_id':c['id'],'mode':mode,'error':error,'cancelled':cancelled,'assessment':assessment,'decisions':decisions,'planned_batches':batches,'prepared_model_batches':prepared_calls,'diagnostics':diagnostics,'model_metrics':metrics,'model_release':release,'model_identity_after':after,'telemetry':sample.result}


def checks_for(c,result):
    if c['expected_error']:
        return [{'criterion_id':None,'check':'expected_rejection','pass':result['error']==c['expected_error']}]
    if result['error'] or result['assessment'] is None:return [{'criterion_id':None,'check':'execution','pass':False}]
    rows={x['id']:x for x in result['assessment']['criteria']}; checks=[]
    for cid,e in c['expected'].items():
        row=rows.get(cid,{}); f=row.get('fraction')
        if e['kind']=='band': ok=None if result['mode']!='live' else f is not None and e['min']<=f<=e['max']
        elif e['kind']=='excluded':ok=row.get('status')=='EXCLUDED' and f is None
        else:ok=f==e['fraction'] and (f is not None or row.get('status')=='UNASSESSED')
        checks.append({'criterion_id':cid,'check':e['kind'],'pass':ok,'fraction':f,'expected':e})
    a=result['assessment']
    if 'expected_total' in c:checks.append({'criterion_id':None,'check':'weighted_total','pass':a['proposed_points']==c['expected_total']})
    if 'expected_subtotal' in c:checks.append({'criterion_id':None,'check':'weighted_subtotal','pass':a['assessed_subtotal_points']==c['expected_subtotal']})
    if c['mode']=='precheck':checks.append({'criterion_id':None,'check':'no_model_precheck','pass':result['prepared_model_batches']==0 and not result['model_metrics']})
    # The actual grading engine must never give final reviewed marks from an AI proposal.
    if c['mode']=='qualitative':
        checks.append({'criterion_id':None,'check':'no_automatic_final_mark','pass':a['reviewed_points'] is None})
        evidence={e['id']:e for e in c['bundle']['items']}
        for crit in c['rubric']['criteria']:
            row=rows.get(crit['id'],{}); ids=row.get('evidence_ids',[])
            if row.get('status')!='PROPOSED':continue
            refs=[evidence.get(i) for i in ids]
            ok=(len(ids)==len(set(ids)) and all(e and e['eligible_for_review'] and e['kind'] in crit['allowed_evidence'] for e in refs)
                and len(ids)>=crit['minimum_evidence'] and set(crit['required_evidence'])<={e['kind'] for e in refs if e})
            checks.append({'criterion_id':crit['id'],'check':'eligible_citations','pass':ok})
    if a['unresolved_criterion_ids']:checks.append({'criterion_id':None,'check':'unresolved_total_withheld','pass':a['proposed_points'] is None and a['reviewed_points'] is None})
    return checks


def planned_jobs(corpus,mode):
    if mode not in ('controls','preview','live'):raise ValueError('INVALID_RUN_MODE')
    cases=sorted(corpus['cases'],key=lambda c:(c['mode']=='qualitative',c['split']=='heldout',c['id']))
    if mode=='controls':cases=[c for c in cases if c['mode']!='qualitative']
    jobs=[(c['id'],c) for c in cases]
    if mode=='live':jobs.extend((c['id']+'--repeat02',c) for c in cases if c['repeat'])
    return jobs


def run(root,folder,out,mode,max_cases=None):
    lock,corpus,s=check(root,folder);jobs=planned_jobs(corpus,mode);config=lock['settings'];manifest_path=out/'manifest.json';id_before=None
    if mode=='live':
        id_before=j0.model_identity(s);require_baseline_model(id_before)
    manifest={'schema':VERSION,'mode':mode,'freeze_sha256':j0.digest(lock),'corpus_sha256':lock['corpus_sha256'],'model_identity':id_before,'jobs':[k for k,_ in jobs]}
    if out.exists():
        if j0.read_json(manifest_path)!=manifest:raise ValueError('RUN_MANIFEST_CHANGED')
    else:
        out.mkdir(parents=True,exist_ok=False);(out/'cases').mkdir();j0.write_new(manifest_path,manifest)
    # Refuse concurrent runners; a stale lock after hard termination must be reviewed manually.
    guard=out/'RUNNING.lock'
    with guard.open('x',encoding='utf-8') as f:f.write(j0.now())
    try:
        count=0
        for key,c in jobs:
            path=out/'cases'/(key+'.json')
            if path.exists():verify_case_file(path,key,c,manifest);continue
            if max_cases is not None and count>=max_cases:break
            print(f'[{key}] {c["mode"]} / {c["split"]}',flush=True)
            result=execute_case(c,s,config,mode=mode,identity=id_before)
            # Ctrl+C is recorded separately; no completion record, allowing intentional resume.
            result['checks']=checks_for(c,result)
            record={'job_id':key,'case_sha256':j0.digest(c),'manifest_sha256':j0.digest(manifest),'result':result};record['record_sha256']=j0.digest(record)
            if result['cancelled']:
                path=out/'cases'/(key+'--cancelled-'+str(time.time_ns())+'.json');j0.write_new(path,record);return 130
            j0.write_new(path,record);count+=1
            print('  result:',result['error'] or 'RECORDED','| prepared:',result['prepared_model_batches'],flush=True)
            if result['error'] and mode=='live' and c['mode']=='qualitative':
                print('Stopping after inference failure; preserve this record. Resume to continue remaining cases.',flush=True);return 2
        check(root,folder)
        done=sum((out/'cases'/(key+'.json')).exists() for key,_ in jobs)
        print('Completed:',done,'/',len(jobs),'|',out,flush=True)
        return 0 if done==len(jobs) else 3
    finally:guard.unlink(missing_ok=True)


def verify_case_file(path,key,c,manifest):
    data=j0.read_json(path);h=data.pop('record_sha256')
    if j0.digest(data)!=h or data['job_id']!=key or data['case_sha256']!=j0.digest(c) or data['manifest_sha256']!=j0.digest(manifest):raise ValueError('CASE_RECORD_MISMATCH:'+key)
    if data['result']['mode']!=manifest['mode'] or data['result']['case_id']!=c['id'] or data['result']['cancelled']:raise ValueError('CASE_MODE_OR_ID_MISMATCH:'+key)
    if data['result']['checks']!=checks_for(c,data['result']):raise ValueError('CASE_CHECKS_MISMATCH:'+key)
    return data['result']


def pct(n,d):return round(100*n/d,2) if d else None


def summarize(corpus,results,mode):
    jobs=planned_jobs(corpus,mode);lookup=dict(jobs); controls=[]; qualitative=[]; infra=[]; flags=Counter(); requests=0; timeouts=0; seconds=[]; available=[]; rss=[]; request_secs=0; prompt_tokens=0; output_tokens=0; rows={}; failed=[]
    for key,r in results.items():
        c=lookup[key]; a=r.get('assessment') or {}; expected=c['expected']; error=r['error']; cs=r['checks']; byid={x['id']:x for x in a.get('criteria',[])};rows[key]=byid
        if c['mode']=='qualitative':
            if '--repeat02' not in key:
                for cid,e in expected.items():
                    x=byid.get(cid,{}); f=x.get('fraction');qualitative.append({'case_id':c['id'],'split':c['split'],'criterion_id':cid,'fraction':f,'expected':e,'within_band':f is not None and e['min']<=f<=e['max'] if mode=='live' else None,'feedback_present':bool(x.get('feedback')),'evidence_count':len(x.get('evidence_ids',[])),'review_flags':x.get('review_flags',[])})
                    flags.update(x.get('review_flags',[]))
            infra.extend(k for k in cs if k['check']!='band')
            if error:failed.append({'job_id':key,'error':error})
            t=r.get('telemetry') or {}
            if t.get('seconds') is not None:seconds.append(t['seconds'])
            if t.get('sampled_min_system_available_bytes') is not None:available.append(t['sampled_min_system_available_bytes'])
            if t.get('sampled_peak_tree_rss_bytes') is not None:rss.append(t['sampled_peak_tree_rss_bytes'])
        else:controls.append({'case_id':key,'pass':all(k['pass'] is True for k in cs),'checks':cs})
        for m in r.get('model_metrics',[]):
            requests+=1;timeouts+=m.get('error_type') in ('ReadTimeout','ConnectTimeout','Timeout');request_secs+=m.get('http_seconds') or 0;prompt_tokens+=m.get('prompt_tokens') or 0;output_tokens+=m.get('generated_tokens') or 0
    # Include missing qualitative cases in coverage denominator. Missing results never count as a zero score.
    planned_qual=[(c,cid) for key,c in jobs if c['mode']=='qualitative' and '--repeat02' not in key for cid in c['expected']]
    present=[x for x in qualitative if x['fraction'] is not None];within=sum(x['within_band'] is True for x in qualitative)
    comparisons=[];invariance=[];repeat=[]
    for family in ('library','clinic','garden','lab','canteen','repair'):
        for low,high in [('weak','adequate'),('adequate','strong')]:
            for cid in ('problem_scope','report_quality','technical_design','testing_strategy'):
                a=rows.get(f'{family}-{low}',{}).get(cid,{}).get('fraction');b=rows.get(f'{family}-{high}',{}).get(cid,{}).get('fraction')
                comparisons.append({'family':family,'criterion_id':cid,'comparison':low+'<'+high,'result':'UNAVAILABLE' if a is None or b is None else 'CORRECT' if a<b else 'TIE' if a==b else 'REVERSED'})
    for key,c in jobs:
        other=c['id'] if '--repeat02' in key else c['pair']
        if other:
            target=repeat if '--repeat02' in key else invariance
            for cid in c['expected']:
                a=rows.get(key,{}).get(cid,{}).get('fraction');b=rows.get(other,{}).get(cid,{}).get('fraction');target.append({'job_id':key,'reference':other,'criterion_id':cid,'absolute_difference_points_per_100':None if a is None or b is None else round(abs(a-b)*100,4)})
    per_split={}
    for split in ('development','heldout'):
        n=sum(c['split']==split for c,_ in planned_qual);q=[x for x in qualitative if x['split']==split];per_split[split]={'planned_criteria':n,'resolved':sum(x['fraction'] is not None for x in q),'coverage_percent':pct(sum(x['fraction'] is not None for x in q),n),'within_authored_band_percent_of_planned':pct(sum(x['within_band'] is True for x in q),n) if mode=='live' else None}
    control_total=sum(c['mode']!='qualitative' for _,c in jobs);control_pass=sum(x['pass'] for x in controls);complete=len(results)==len(jobs)
    invalid_controls=[x['case_id'] for x in controls if not x['pass']];ranking=Counter(x['result'] for x in comparisons)
    release_bad=[k for k,r in results.items() if r['model_metrics'] and r['model_release'] not in ('UNLOAD_VERIFIED','ALREADY_UNLOADED')]
    sampling_bad=[k for k,r in results.items() if r['model_metrics'] and (r.get('telemetry') or {}).get('memory_status')!='SAMPLED']
    status='INCOMPLETE' if not complete else 'CONTROL_OR_INFRA_REVIEW_REQUIRED' if invalid_controls or failed or release_bad or sampling_bad or any(x['pass'] is False for x in infra) else 'BASELINE_RECORDED_SYNTHETIC_ONLY' if mode=='live' else 'OFFLINE_COMPLETE'
    return {'status':status,'mode':mode,'planned_jobs':len(jobs),'recorded_jobs':len(results),'missing_jobs':[k for k,_ in jobs if k not in results],'controls':{'planned':control_total,'passed':control_pass,'failed':invalid_controls,'rows':controls},'qualitative':{'planned_criteria':len(planned_qual),'resolved':len(present),'coverage_percent':pct(len(present),len(planned_qual)) if mode=='live' else None,'within_authored_band_count':within if mode=='live' else None,'within_band_percent_of_planned':pct(within,len(planned_qual)) if mode=='live' else None,'within_band_percent_of_resolved':pct(within,len(present)) if mode=='live' else None,'feedback_complete_percent':pct(sum(x['feedback_present'] for x in present),len(present)),'review_flags':dict(flags),'strict_ranking':dict(ranking),'strict_ranking_percent_of_all_pairs':pct(ranking['CORRECT'],len(comparisons)) if mode=='live' else None,'ranking_rows':comparisons,'invariance_rows':invariance,'repeat_rows':repeat,'splits':per_split,'rows':qualitative},'performance':{'requests':requests,'timeouts':timeouts,'total_http_seconds':round(request_secs,4),'prompt_tokens':prompt_tokens,'generated_tokens':output_tokens,'median_case_seconds':statistics.median(seconds) if seconds else None,'max_case_seconds':max(seconds) if seconds else None,'minimum_available_system_ram_bytes':min(available) if available else None,'peak_python_tree_rss_bytes':max(rss) if rss else None,'release_unverified_jobs':release_bad,'sampling_unverified_jobs':sampling_bad},'inference_failures':failed,'faculty_accuracy':None,'faculty_mae':None,'limitations':['Authored synthetic bands are not independent faculty labels. No academic accuracy or university readiness claim.','The benchmark operates on normalized fixture evidence, not collection or actual VM receipts.','Missing marks are unresolved, not zero. Strict ranking counts ties as non-passes.','RAM includes other applications; Python RSS excludes external Ollama.','Two cold repeat cases provide a small repeatability signal only.']}


def faculty_metrics(path,corpus,results):
    """Optional externally supplied ratings for these synthetic cases, never manufactured.
    Reviewers should label independently before seeing model answers. IDs are not authenticated.
    """
    expected={(c['id'],cid):c for c in corpus['cases'] if c['mode']=='qualitative' for cid in c['expected']}
    labels={}; seen=set()
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            reviewer=row['reviewer_id'].strip(); value=row['fraction_0_to_1'].strip()
            if not reviewer and not value:continue # unfilled template row
            key=(row['case_id'],row['criterion_id']); unique=(*key,reviewer)
            if key not in expected or not reviewer or not value or unique in seen or not row['rationale'].strip():raise ValueError('INVALID_OR_DUPLICATE_FACULTY_ROW')
            score=float(value)
            if not math.isfinite(score) or not 0<=score<=1:raise ValueError('INVALID_FACULTY_FRACTION')
            ids=[i.strip() for i in row['evidence_ids'].split(';') if i.strip()]
            evidence={e['id'] for e in expected[key]['bundle']['items'] if e['eligible_for_review']}
            if not ids or len(ids)!=len(set(ids)) or not set(ids)<=evidence:raise ValueError('INVALID_FACULTY_EVIDENCE_IDS')
            seen.add(unique);labels.setdefault(key,[]).append(score)
    comparisons=[]; disagreements=[]
    for key,ratings in labels.items():
        if len(ratings)<2:continue
        ref=statistics.median(ratings);disagreements.append((max(ratings)-min(ratings))*100)
        r=results.get(key[0],{}).get('assessment') or {}; item=next((x for x in r.get('criteria',[]) if x['id']==key[1]),{}); observed=item.get('fraction')
        comparisons.append({'case_id':key[0],'criterion_id':key[1],'split':expected[key]['split'],'reviewers':len(ratings),'reference_median':ref,'observed':observed,'absolute_error_points_per_100':None if observed is None else abs(observed-ref)*100})
    compared=[x['absolute_error_points_per_100'] for x in comparisons if x['absolute_error_points_per_100'] is not None]
    return {'status':'EXTERNAL_RATINGS_UNAUTHENTICATED_SYNTHETIC_ONLY','label_file_sha256':__import__('hashlib').sha256(Path(path).read_bytes()).hexdigest(),'planned_criteria':len(expected),'dual_rated_criteria':len(comparisons),'resolved_comparisons':len(compared),'mae_points_per_100_resolved':statistics.mean(compared) if compared else None,'mean_reviewer_range_points_per_100':statistics.mean(disagreements) if disagreements else None,'rows':comparisons,'limitation':'Reviewer identities and independence are not authenticated. Synthetic cases do not establish real-submission grading accuracy.'}


def revalidate_saved_assessment(case,result):
    # Do not trust stored marks merely because a local hash matches.
    if result['assessment'] is None:return
    from projectiq_core.phase2.contracts import EvidenceBundle,Rubric,DecisionSet
    from projectiq_core.phase2.scoring import assess
    bundle=EvidenceBundle.model_validate(case['bundle']);rubric=Rubric.model_validate(case['rubric']);decisions=DecisionSet.model_validate(result['decisions'])
    rebuilt=assess(bundle,rubric,decisions).model_dump(mode='json')
    if rebuilt!=result['assessment']:raise ValueError('ASSESSMENT_REVALIDATION_FAILED:'+case['id'])


def qualify(root,folder,run_folder,out,faculty_labels=None):
    lock,corpus,_=check(root,folder);manifest=j0.read_json(run_folder/'manifest.json');mode=manifest['mode'];jobs=planned_jobs(corpus,mode)
    if manifest['schema']!=VERSION or manifest['freeze_sha256']!=j0.digest(lock) or manifest['corpus_sha256']!=lock['corpus_sha256'] or manifest['jobs']!=[k for k,_ in jobs]:raise ValueError('RUN_MANIFEST_MISMATCH')
    results={k:verify_case_file(run_folder/'cases'/(k+'.json'),k,c,manifest) for k,c in jobs if (run_folder/'cases'/(k+'.json')).exists()}
    if mode=='live':require_baseline_model(manifest['model_identity'])
    for key,c in jobs:
        if key in results:revalidate_saved_assessment(c,results[key])
    if faculty_labels and mode!='live':raise ValueError('FACULTY_COMPARISON_REQUIRES_LIVE_RUN')
    report=summarize(corpus,results,mode);report['external_synthetic_ratings']=faculty_metrics(faculty_labels,corpus,results) if faculty_labels else None;report['freeze_sha256']=j0.digest(lock);report['manifest_sha256']=j0.digest(manifest);report['model_identity']=manifest['model_identity'];out.mkdir(parents=True,exist_ok=False);j0.write_new(out/'qualification.json',report)
    with (out/'criteria.csv').open('x',encoding='utf-8',newline='') as f:
        cols=['case_id','split','criterion_id','fraction','within_band','feedback_present','evidence_count','review_flags','expected'];w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(report['qualitative']['rows'])
    print('Qualification:',report['status'],'| controls:',report['controls']['passed'],'/',report['controls']['planned'],'| coverage:',report['qualitative']['coverage_percent'],'|',out)
    return 0 if report['status'] in ('BASELINE_RECORDED_SYNTHETIC_ONLY','OFFLINE_COMPLETE') else 2


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sp=p.add_subparsers(dest='command',required=True)
    f=sp.add_parser('freeze');f.add_argument('--out',type=Path,required=True)
    v=sp.add_parser('verify');v.add_argument('--freeze',type=Path,required=True)
    r=sp.add_parser('run');r.add_argument('--freeze',type=Path,required=True);r.add_argument('--out',type=Path,required=True);r.add_argument('--mode',choices=['controls','preview','live'],required=True);r.add_argument('--max-cases',type=int)
    q=sp.add_parser('qualify');q.add_argument('--freeze',type=Path,required=True);q.add_argument('--run',type=Path,required=True);q.add_argument('--out',type=Path,required=True);q.add_argument('--faculty-labels',type=Path)
    a=p.parse_args(argv);root=Path.cwd()
    try:
        if a.command=='freeze':freeze(root,a.out)
        elif a.command=='verify':check(root,a.freeze);print('J0 full freeze: VERIFIED')
        elif a.command=='run':
            if a.max_cases is not None and a.max_cases<1:raise ValueError('MAX_CASES_MUST_BE_POSITIVE')
            return run(root,a.freeze,a.out,a.mode,a.max_cases)
        else:return qualify(root,a.freeze,a.run,a.out,a.faculty_labels)
        return 0
    except KeyboardInterrupt:return 130
    except Exception as exc:print('J0 blocked:',str(exc),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
