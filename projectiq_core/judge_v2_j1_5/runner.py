"""J1.5: replay, independent NLI, opt-in stronger model, conditional expansion.
Only frozen synthetic fixtures, no student inputs, marks or production writes.
"""
from __future__ import annotations
import argparse,hashlib,json,subprocess,zipfile,os
from pathlib import Path
from time import monotonic
from .pins import PARENTS,OLD_ZIP_SHA256
from .reference import REF,FOCUS_JOBS,EXPANSION,all_fresh,audit,summarize,qualifies,availability,interpretation_summary
from .evidence import rule_resolve,nli_candidate,THRESHOLD,MARGIN
from .models import LocalNLI,download_nli,sanity,score_packet,api_infer,API_MODEL,file_hash
from projectiq_core.judge_v2_j1_2.runner import verify_freeze,production_prepare,write,BASELINE,LOCK
from projectiq_core.judge_v2_j1_2.evidence import verify_packet
from projectiq_core.judge_v2_j1_4.evidence import prepare,validate,digest,embedding_inputs,SYSTEM,VALID
from projectiq_core.judge_v2_j1_4.runner import embed,infer,RELEASE_OK,validate_vectors
from projectiq_core.judge_v2_j1_3.runner import pin,require_idle,hash_file


def check_source(lock):
    root=Path(subprocess.check_output(['git','rev-parse','--show-toplevel'],text=True).strip()).resolve()
    subprocess.run(['git','merge-base','--is-ancestor',BASELINE,'HEAD'],cwd=root,check=True)
    subprocess.run(['git','diff','--quiet',BASELINE,'--','projectiq_core','projectiq_summarizer','projectiq_documents',*[f':(exclude)projectiq_core/{x}' for x in ('judge_v2_j1','judge_v2_j1_2','judge_v2_j1_3','judge_v2_j1_4','judge_v2_j1_5')]],cwd=root,check=True)
    for rel,sha in {**PARENTS,**lock['source']['benchmark_files']}.items():
        if hash_file(root/rel)!=sha:raise ValueError('SOURCE_CHANGED: '+rel)
    return subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()


def case_map(corpus):
    cases={x['id']:x for x in corpus['cases']};cases.update(all_fresh(cases['clinic-weak']));return cases


def bind(packet,case,cid):
    c=next(x for x in case['rubric']['criteria'] if x['id']==cid)
    verify_packet(packet,case['bundle'],c)
    if packet['criterion_id']!=cid or case['mode']!='qualitative' or case['split']!='development':raise ValueError('UNEXPECTED_CASE_OR_CRITERION')
    # All remote-eligible sources are known synthetic report excerpts, never
    # native repository data or actual student evidence. Exact corpus pin is
    # checked before this function; the per-case source binding is additional.
    if not all(e['kind']=='REPORT_EXCERPT' for e in case['bundle']['items']):raise ValueError('SYNTHETIC_REPORT_ONLY_REQUIRED')


def read_old(path,cases,lock):
    if file_hash(path)!=OLD_ZIP_SHA256:raise ValueError('J14_ARCHIVE_IDENTITY_MISMATCH_USE_ORIGINAL_UPLOADED_ZIP')
    previews={};live={}
    with zipfile.ZipFile(path) as z:
        entries={}
        for info in z.infolist():
            name=info.filename.replace('\\','/')
            if name in entries or info.file_size>4_000_000:raise ValueError('ARCHIVE_ENTRY_INVALID')
            entries[name]=info
        def load(n):return json.loads(z.read(entries[n]).decode('utf-8-sig'))
        m=load('campaign/manifest.json')
        if m['freeze_sha256']!=LOCK or m['chat_digest']!=lock['j0a_model_digest'] or m['system_sha256']!=digest(SYSTEM):raise ValueError('ARCHIVE_MANIFEST_MISMATCH')
        for n,h in m['source_sha256'].items():
            if PARENTS.get('projectiq_core/judge_v2_j1_4/'+n)!=h:raise ValueError('ARCHIVE_SOURCE_MISMATCH')
        for n in entries:
            if not n.startswith('campaign/') or not ('/preview__' in n or '/focus__' in n) or not n.endswith('.json'):continue
            r=load(n);sha=r.pop('record_sha256')
            if digest(r)!=sha:raise ValueError('ARCHIVE_RECORD_CHANGED')
            r['record_sha256']=sha;name,cid=r['case_id'],r['criterion_id'];k=(name,cid)
            if r['case_sha256']!=digest(cases[name]):raise ValueError('ARCHIVE_CASE_CHANGED')
            bind(r['packet'],cases[name],cid);p=r['packet']
            if '/focus__' in n:
                er=r['embedding'];vectors=er['vectors'];keys=[k for k,_ in embedding_inputs(p)];validate_vectors(keys,[vectors[k] for k in keys])
                if set(vectors)!=set(keys) or er['input_sha256']!=digest(embedding_inputs(p)) or er['model_digest']!=m['embedding_digest'] or er['release_status'] not in RELEASE_OK:raise ValueError('ARCHIVE_EMBEDDING_MISMATCH')
                verified=validate(p,r['hybrid'],r['result']['raw_response'],vectors=vectors)
                if verified['findings']!=r['result']['findings'] or r['result']['model_digest']!=m['chat_digest'] or r['result']['release_status'] not in RELEASE_OK:raise ValueError('ARCHIVE_RESULT_MISMATCH')
                if k in live:raise ValueError('DUPLICATE_LIVE_RECORD')
                live[k]=r
            else:
                if prepare(p)!=r['hybrid'] or k in previews:raise ValueError('ARCHIVE_PREVIEW_MISMATCH')
                previews[k]=r
    if len(previews)!=31 or set(live)!=set(FOCUS_JOBS) or any(live[k]['packet']!=previews[k]['packet'] for k in live):raise ValueError('ARCHIVE_COVERAGE_MISMATCH')
    return m,previews,live


def record(out,arm,k,packet,h,result,*,events=None,nli_scores=None,extra=None):
    name,cid=k;r={'arm':arm,'case_id':name,'criterion_id':cid,'packet_sha256':digest(packet),'request_sha256':h['request_sha256'],'result':result,'audit':audit(name,cid,result.get('findings',[])),'events':events or [],'grade':None}
    if nli_scores is not None:r['nli_scores']=[{'dimension_id':d,'span_id':s,'hypothesis':t,'scores':v} for (d,s,t),v in sorted(nli_scores.items())]
    if extra:r.update(extra)
    r['record_sha256']=digest(r);write(out/f'{arm}__{name}__{cid}.json',r)
    return r


def select(stats):
    # No labels enter model prompts. Selection uses development references only.
    eligible=[a for a in ('B','C','D') if a in stats and qualifies(stats[a],3,18)]
    if not eligible:return None
    return max(eligible,key=lambda a:(stats[a]['strict_matched'],stats[a]['negative_matched'],stats[a]['citation_precision'],stats[a]['citation_recall'],{'B':2,'C':1,'D':0}[a]))


def base_replay(out,live):
    rows={'A':[],'B':[]}
    for k in FOCUS_JOBS:
        r=live[k];p,h,v=r['packet'],r['hybrid'],r['embedding']['vectors'];raw=r['result']['raw_response']
        rows['A'].append(record(out,'A',k,p,h,r['result'],extra={'original_record_sha256':r['record_sha256']}))
        t=monotonic();b=rule_resolve(p,h,raw,vectors=v);b['result']['elapsed_seconds']=round(monotonic()-t,3)
        rows['B'].append(record(out,'B',k,p,h,b['result'],events=b['events'],extra={'original_record_sha256':r['record_sha256']}))
    return rows


def local_nli_rows(out,arm,jobs,inputs,nli_dir,lock,chat):
    require_idle(lock,chat);nli=LocalNLI(nli_dir);rows=[]
    try:
        s=sanity(nli);write(out/f'{arm}_nli_identity.json',{'identity':nli.identity,'sanity':s,'threshold':THRESHOLD,'margin':MARGIN})
        if not s['pass']:return rows,'NLI_SANITY_FAILED'
        for k in jobs:
            p,h,v,prior=inputs[k];print(f'{arm} {k}: scoring local NLI pairs',flush=True);t=monotonic();scores,elapsed=score_packet(nli,p,h);r=nli_candidate(p,h,scores,vectors=v,prior=prior);r['result']['elapsed_seconds']=round(monotonic()-t,3)
            rows.append(record(out,arm,k,p,h,r['result'],events=r['events'],nli_scores=scores,extra={'nli_seconds':elapsed,'nli_pair_count':len(scores)}));print(f'{arm} {k}: {sum(x["strict_match"] for x in rows[-1]["audit"]["rows"])}/{len(rows[-1]["audit"]["rows"])}',flush=True)
    finally:nli.close()
    return rows,'COMPLETE'


def stronger(packet,h,v,args,lock,model_pin):
    if args.api_model:return api_infer(packet,h,vectors=v,model=args.api_model,authorized=args.allow_synthetic_api)
    return infer(packet,h,v,lock,args.strong_local,model_pin)


def is_resource_ok(r,api=False):
    return r.get('release_status')=='NOT_APPLICABLE_REMOTE' if api else r.get('release_status') in RELEASE_OK


def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--mode',choices=('download-nli','preview','campaign'),required=True);a.add_argument('--freeze',type=Path);a.add_argument('--old-zip',type=Path);a.add_argument('--out',type=Path);a.add_argument('--nli-dir',type=Path);g=a.add_mutually_exclusive_group();g.add_argument('--api-model',choices=(API_MODEL,));g.add_argument('--strong-local');a.add_argument('--allow-synthetic-api',action='store_true');args=a.parse_args(argv)
    if args.mode=='download-nli':
        if args.nli_dir is None or args.api_model or args.strong_local or args.allow_synthetic_api:a.error('download-nli requires only --nli-dir')
        print(json.dumps(download_nli(args.nli_dir),indent=2));return 0
    if not all((args.freeze,args.old_zip,args.out)):a.error('--freeze --old-zip --out required')
    if bool(args.api_model)!=args.allow_synthetic_api:a.error('paid synthetic comparison requires both --api-model and --allow-synthetic-api')
    if args.mode=='preview' and (args.api_model or args.strong_local):a.error('preview is offline')
    if args.mode=='campaign' and not args.nli_dir:a.error('campaign requires --nli-dir')
    if args.api_model and not os.environ.get('OPENAI_API_KEY','').strip():a.error('OPENAI_API_KEY is not set')
    lock,corpus=verify_freeze(args.freeze);commit=check_source(lock);cases=case_map(corpus);m,previews,live=read_old(args.old_zip,cases,lock)
    out=args.out.resolve();freeze=args.freeze.resolve()
    if out==freeze or freeze in out.parents:raise ValueError('OUTPUT_INSIDE_FREEZE')
    out.mkdir(parents=True,exist_ok=False)
    write(out/'manifest.json',{'version':'J1.5','mode':args.mode,'freeze_sha256':LOCK,'commit':commit,'old_zip_sha256':OLD_ZIP_SHA256,'source_sha256':{p.name:hash_file(p) for p in sorted(Path(__file__).parent.glob('*.py'))},'system_sha256':digest(SYSTEM),'reference_sha256':digest([[list(k),v] for k,v in REF.items()]),'focus_jobs':FOCUS_JOBS,'expansion_jobs':EXPANSION,'stronger':args.api_model or args.strong_local,'synthetic_api_authorized':args.allow_synthetic_api,'grade':None})
    packets={};coverage=[]
    # Regenerate using the live production seam rather than trusting the archive.
    # Every remote input comes from the exact frozen corpus or code-authored fixtures.
    for k in (*FOCUS_JOBS,*EXPANSION):
        name,cid=k;case=cases[name];r=production_prepare(case,cid,max_chars=14000)
        if r['status']!='PREPARED':raise ValueError('PRODUCTION_PRECHECK_FAILED: '+name+' '+cid)
        p=r['packet'];bind(p,case,cid)
        if k in previews and p!=previews[k]['packet']:raise ValueError('PRODUCTION_PACKET_CHANGED: '+name+' '+cid)
        packets[k]=p;h=prepare(p);av=availability(name,cid,p,h);coverage.append({'case_id':name,'criterion_id':cid,**av});row={'case_id':name,'criterion_id':cid,'case_sha256':digest(case),'packet':p,'hybrid':h,'reference_availability':av,'grade':None};row['record_sha256']=digest(row);write(out/f'preview__{name}__{cid}.json',row)
    write(out/'reference_availability.json',{'jobs':coverage,'required_groups':sum(r['required_groups'] for r in coverage),'available_groups':sum(r['available_groups'] for r in coverage),'grade':None});rows=base_replay(out,live);stats={a:summarize(r) for a,r in rows.items()};summary={'status':'PREVIEW_PASS','preview_jobs':len(packets),'focus':stats,'expansion':None,'winner':None,'grade':None,'semantic_qualification':False,'stronger_status':'NOT_REQUESTED','preview_reference_groups_missing':sum(r['required_groups']-r['available_groups'] for r in coverage)}
    write(out/'preview_summary.json',summary);print(json.dumps(summary,indent=2),flush=True)
    if args.mode=='preview':return 0
    chat=lock['settings']['model'];require_idle(lock,chat);cp=pin(lock,chat)
    if cp!=lock['j0a_model_digest']:raise ValueError('FROZEN_CHAT_MODEL_CHANGED')
    ep=pin(lock,m['embedding_model'])
    if ep!=m['embedding_digest']:raise ValueError('FROZEN_EMBEDDING_MODEL_CHANGED')
    strong_pin=pin(lock,args.strong_local) if args.strong_local else None
    if strong_pin==cp:raise ValueError('STRONG_LOCAL_MUST_DIFFER_FROM_BASELINE')
    inputs={k:(r['packet'],r['hybrid'],r['embedding']['vectors'],r['result']['raw_response']) for k,r in live.items()}
    try:
        rows['C'],summary['nli_status']=local_nli_rows(out,'C',FOCUS_JOBS,inputs,args.nli_dir,lock,chat);stats['C']=summarize(rows['C'])
    except Exception as exc:
        summary['nli_status']='NLI_ERROR';summary['nli_error']=type(exc).__name__+': '+str(exc)[:200]
    if args.api_model or args.strong_local:
        rows['D']=[];summary['stronger_status']='COMPLETE'
        for k in FOCUS_JOBS:
            p,h,v,_=inputs[k];require_idle(lock,chat);r=stronger(p,h,v,args,lock,strong_pin);rows['D'].append(record(out,'D',k,p,h,r))
            if not is_resource_ok(r,api=bool(args.api_model)):
                summary['stronger_status']='STOPPED_ERROR_OR_RESOURCE_GATE';break
        stats['D']=summarize(rows['D'])
        if summary['stronger_status']!='COMPLETE':
            summary['status']='STOPPED_STRONGER_MODEL_ERROR_OR_RESOURCE_GATE';write(out/'summary.json',summary);return 2
    winner=select(stats);summary['winner']=winner
    if not winner:
        summary['status']='NO_CANDIDATE_PASSED_FOCUS';write(out/'summary.json',summary);return 2
    # Same embedding model and retrieval recipe as focus. Embed/unload each
    # expansion packet before loading NLI or chat model. No simultaneous models.
    expanded={};exp_coverage=[];summary['status']='EXPANSION_RUNNING';write(out/'focus_summary.json',summary)
    for k in EXPANSION:
        p=packets[k];er=embed(p,lock,m['embedding_model'],ep);h=None
        if er['status']=='EMBEDDED' and er['release_status'] in RELEASE_OK:h=prepare(p,er['vectors'])
        write(out/f'embedding__{k[0]}__{k[1]}.json',{'case_id':k[0],'criterion_id':k[1],'packet_sha256':digest(p),'embedding':er,'hybrid':h,'grade':None})
        if h is None:
            summary['status']='STOPPED_EXPANSION_EMBEDDING_GATE';write(out/'summary.json',summary);return 2
        expanded[k]=(p,h,er['vectors'],None);exp_coverage.append({'case_id':k[0],'criterion_id':k[1],**availability(*k,p,h)})
    write(out/'expansion_reference_availability.json',{'jobs':exp_coverage,'required_groups':sum(r['required_groups'] for r in exp_coverage),'available_groups':sum(r['available_groups'] for r in exp_coverage),'grade':None});summary['expansion_reference_groups_missing']=sum(r['required_groups']-r['available_groups'] for r in exp_coverage);exp=[]
    if winner=='C':
        try:exp,status=local_nli_rows(out,'E_C',EXPANSION,expanded,args.nli_dir,lock,chat);summary['expansion_nli_status']=status
        except Exception as exc:summary['expansion_nli_status']='NLI_ERROR';summary['expansion_error']=type(exc).__name__+': '+str(exc)[:200]
    else:
        for k in EXPANSION:
            p,h,v,_=expanded[k];r=infer(p,h,v,lock,chat,cp) if winner=='B' else stronger(p,h,v,args,lock,strong_pin)
            ok=is_resource_ok(r,api=winner=='D' and bool(args.api_model));events=[]
            if winner=='B' and r['status']==VALID:
                b=rule_resolve(p,h,r['raw_response'],vectors=v);r={**r,**b['result'],'original_raw_response':r['raw_response']};events=b['events']
            exp.append(record(out,'E_'+winner,k,p,h,r,events=events))
            if not ok:
                summary['status']='STOPPED_EXPANSION_MODEL_GATE';summary['expansion']=summarize(exp);write(out/'summary.json',summary);return 2
    summary['expansion']=summarize(exp);total=sum(len(REF[k]) for k in EXPANSION)
    diag=interpretation_summary(exp,exp_coverage);summary['expansion_interpretation_only']=diag
    passed=qualifies(summary['expansion'],len(EXPANSION),total) and summary['expansion_reference_groups_missing']==0
    conditional=bool(diag['excluded_dimensions']) and qualifies(diag['stats'],len(EXPANSION),total-len(diag['excluded_dimensions']))
    summary['status']='DEVELOPMENT_GATE_PASS_MANUAL_REVIEW_REQUIRED' if passed else 'INTERPRETATION_GATE_PASS_RETRIEVAL_REVIEW_REQUIRED' if conditional else 'EXPANSION_GATE_FAILED'
    write(out/'summary.json',summary);return 0 if passed else 2
