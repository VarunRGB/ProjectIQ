"""J1.4 development-only hybrid campaign. Local embedding and chat models run sequentially."""
from __future__ import annotations
import argparse,json,hashlib,subprocess,math
from pathlib import Path
from time import monotonic
from .evidence import VERSION,VALID,SYSTEM,digest,canonical,prepare,response_schema,validate,embedding_inputs
from .reference import FOCUS,EXPANSION,REF,audit,fresh_cases
from .pins import PARENTS
from projectiq_core.judge_v2_j1_2.runner import verify_freeze,production_prepare,write,BASELINE,LOCK,model_digest
from projectiq_core.judge_v2_j1_3.runner import local_client,pin,require_idle,hash_file

RELEASE_OK={'ALREADY_UNLOADED','UNLOAD_VERIFIED'}
CRITICAL={'POSITIVE_CITES_ONLY_EXPLICIT_GAP','EXPLICIT_GAP_NOT_RECONCILED','REPORT_SCOPE_NOT_PROJECT_SCOPE','RUNTIME_NOT_INDEPENDENTLY_OBSERVED'}

def check_source(lock):
    root=Path(subprocess.check_output(['git','rev-parse','--show-toplevel'],text=True).strip()).resolve()
    subprocess.run(['git','merge-base','--is-ancestor',BASELINE,'HEAD'],cwd=root,check=True)
    subprocess.run(['git','diff','--quiet',BASELINE,'--','projectiq_core','projectiq_summarizer','projectiq_documents',*[f':(exclude)projectiq_core/{x}' for x in ('judge_v2_j1','judge_v2_j1_2','judge_v2_j1_3','judge_v2_j1_4')]],cwd=root,check=True)
    for rel,sha in {**PARENTS,**lock['source']['benchmark_files']}.items():
        if hash_file(root/rel)!=sha:raise ValueError('SOURCE_CHANGED: '+rel)
    return subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()

def validate_vectors(keys,data):
    if not isinstance(data,list) or len(data)!=len(keys):raise ValueError('EMBEDDING_RESPONSE_COUNT_MISMATCH')
    width=len(data[0]) if isinstance(data[0],list) else 0
    if not 1<=width<=8192:raise ValueError('EMBEDDING_DIMENSION_INVALID')
    for v in data:
        if not isinstance(v,list) or len(v)!=width or any(type(x) not in (int,float) or not math.isfinite(x) for x in v) or not any(v):raise ValueError('EMBEDDING_RESPONSE_INVALID')
    return dict(zip(keys,data))

def embed(packet,lock,model,expected):
    from projectiq_core.resources import release_ollama_model
    c=local_client(lock,model);attempted=False;result={};t=monotonic()
    try:
        require_idle(lock,model);c.check()
        if model_digest(c)!=expected:raise ValueError('EMBEDDING_MODEL_CHANGED')
        rows=embedding_inputs(packet);keys=[k for k,_ in rows];vectors=[]
        if len(rows)>160:raise ValueError('EMBEDDING_INPUT_LIMIT')
        # bounded batches; truncate=False to make loss of source text explicit.
        for i in range(0,len(rows),32):
            attempted=True
            r=c.http.post(c.base+'/api/embed',json={'model':model,'input':[v for _,v in rows[i:i+32]],'truncate':False,'keep_alive':'2m'},timeout=lock['settings']['timeout_s'],allow_redirects=False);r.raise_for_status()
            part=r.json()['embeddings'];validate_vectors(keys[i:i+32],part);vectors.extend(part)
        if model_digest(c)!=expected:raise ValueError('EMBEDDING_MODEL_CHANGED_DURING_RUN')
        result={'vectors':validate_vectors(keys,vectors),'input_sha256':digest(rows),'model':model,'model_digest':expected,'status':'EMBEDDED'}
    except Exception as exc:result={'status':'EMBEDDING_ERROR','error':type(exc).__name__+': '+str(exc)[:250]}
    finally:
        result.update(release_status=release_ollama_model(c) if attempted else 'NOT_REQUESTED',elapsed_seconds=round(monotonic()-t,3));c.http.close()
    return result

def infer(packet,prepared,vectors,lock,model,expected):
    from projectiq_core.resources import release_ollama_model
    c=local_client(lock,model);attempted=False;result={};raw=None;t=monotonic()
    try:
        require_idle(lock,model);c.check()
        if model_digest(c)!=expected:raise ValueError('CHAT_MODEL_CHANGED')
        schema=response_schema(prepared);attempted=True
        raw=c.chat_json(SYSTEM,canonical(prepared['request']).decode(),schema,temperature=0.0,seed=lock['settings']['seed']).model_dump(mode='json')
        if model_digest(c)!=expected:raise ValueError('CHAT_MODEL_CHANGED_DURING_RUN')
        result=validate(packet,prepared,raw,vectors=vectors)
    except Exception as exc:result={'status':'REJECTED_OR_MODEL_ERROR','error':type(exc).__name__+': '+str(exc)[:250],'grade':None}
    finally:
        result.update(raw_response=raw,release_status=release_ollama_model(c) if attempted else 'NOT_REQUESTED',elapsed_seconds=round(monotonic()-t,3),model=model,model_digest=expected,model_metrics=c.call_metrics);c.http.close()
    return result

def summarize(rows):
    return {'cases':len(rows),'valid':sum(r.get('result',{}).get('status')==VALID for r in rows),'matched':sum(r['audit']['matched'] for r in rows),'total':sum(r['audit']['total'] for r in rows),'critical_flags':sum(sum(f in CRITICAL for f in a['review_flags']) for r in rows for a in r['audit']['rows']),'review_flags':sum(len(a['review_flags']) for r in rows for a in r['audit']['rows']),'resource_ok':all(r.get('embedding',{}).get('release_status') in RELEASE_OK and r.get('result',{}).get('release_status') in RELEASE_OK for r in rows)}

def qualifies(stats,cases,total,min_matches):
    return stats['cases']==stats['valid']==cases and stats['total']==total and stats['matched']>=min_matches and stats['critical_flags']==0 and stats['resource_ok']

def campaign(prepared,case_map,lock,chat,chat_pin,embedding,embed_pin,out):
    summary={'status':'RUNNING','semantic_qualification':False,'grade':None,'focus':None,'expansion':None}
    for stage,jobs,min_matches in [('focus',tuple((n,'problem_scope') for n in FOCUS),16),('expansion',EXPANSION,38)]:
        rows=[]
        for name,cid in jobs:
            print(f'{stage}: {name}/{cid} — embed, unload, extract',flush=True)
            packet=prepared[name,cid];er=embed(packet,lock,embedding,embed_pin);r={};hp=None
            if er['status']=='EMBEDDED' and er['release_status'] in RELEASE_OK:
                try:
                    hp=prepare(packet,er['vectors']);r=infer(packet,hp,er['vectors'],lock,chat,chat_pin)
                except Exception as exc:r={'status':'ERROR','error':type(exc).__name__+': '+str(exc)[:250],'grade':None}
            row={'case_id':name,'criterion_id':cid,'case_sha256':digest(case_map[name]),'packet':packet,'embedding':er,'hybrid':hp,'result':r,'audit':audit(name,cid,r.get('findings',[])),'grade':None};row['record_sha256']=digest(row)
            write(out/f'{stage}__{name}__{cid}.json',row);rows.append(row);summary[stage]=summarize(rows)
            print(f'  {row["audit"]["matched"]}/{row["audit"]["total"]}, {r.get("status",er["status"])}',flush=True)
            if not summary[stage]['resource_ok']:
                summary['status']='STOPPED_RESOURCE_OR_MODEL_GATE';write(out/'summary.json',summary);return 2
        total=sum(len(REF[j]) for j in jobs)
        if not qualifies(summary[stage],len(jobs),total,min_matches):
            summary['status']=stage.upper()+'_GATE_FAILED';write(out/'summary.json',summary);return 2
    summary['status']='DEVELOPMENT_GATE_PASS_MANUAL_REVIEW_REQUIRED';write(out/'summary.json',summary);return 0

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--freeze',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--mode',choices=('preview','campaign'),default='preview');p.add_argument('--embedding-model',default='nomic-embed-text:latest');p.add_argument('--chat-model',help='Optional installed local chat tag; default frozen Llama');a=p.parse_args(argv)
    lock,corpus=verify_freeze(a.freeze);commit=check_source(lock);cases={x['id']:x for x in corpus['cases']};cases.update(fresh_cases(cases['clinic-weak']))
    # All existing 24 previews, plus 4 garden criteria and 3 fresh scope jobs.
    names=('clinic-weak','clinic-adequate','clinic-strong','clinic-plain','clinic-reordered','lab-strong','garden-adequate')
    jobs=[(n,c['id']) for n in names for c in cases[n]['rubric']['criteria'] if c['method']=='JUDGMENT']+[(n,cid) for n,cid in EXPANSION if n.startswith('j14-')]
    out=a.out.resolve();freeze=a.freeze.resolve()
    if out==freeze or freeze in out.parents:raise ValueError('OUTPUT_INSIDE_FREEZE')
    out.mkdir(parents=True,exist_ok=False);prepared={};chat=a.chat_model or lock['settings']['model'];cp=ep=None
    if a.mode=='campaign':
        require_idle(lock,chat);cp=pin(lock,chat);ep=pin(lock,a.embedding_model)
        if not a.chat_model and cp!=lock['j0a_model_digest']:raise ValueError('FROZEN_CHAT_MODEL_CHANGED')
        if cp==ep:raise ValueError('CHAT_AND_EMBEDDING_DIGEST_MUST_DIFFER')
    write(out/'manifest.json',{'version':VERSION,'mode':a.mode,'freeze_sha256':LOCK,'commit':commit,'system_sha256':digest(SYSTEM),'reference_sha256':digest([[list(k),v] for k,v in REF.items()]),'chat_model':chat,'chat_digest':cp,'embedding_model':a.embedding_model,'embedding_digest':ep,'source_sha256':{x.name:hash_file(x) for x in sorted(Path(__file__).parent.glob('*.py'))},'jobs':jobs,'grade':None})
    for name,cid in jobs:
        case=cases[name]
        if case['split']!='development' or case['mode']!='qualitative':raise ValueError('NON_DEVELOPMENT_CASE')
        r=production_prepare(case,cid,max_chars=14000)
        if r['status']!='PREPARED':raise ValueError('PRODUCTION_PRECHECK_FAILED: '+name+' '+cid)
        packet=r['packet'];h=prepare(packet);response_schema(h);prepared[name,cid]=packet
        row={'case_id':name,'criterion_id':cid,'case_sha256':digest(case),'packet':packet,'hybrid':h,'grade':None};row['record_sha256']=digest(row);write(out/f'preview__{name}__{cid}.json',row)
    if len(prepared)!=31:raise ValueError('PREVIEW_COVERAGE_MISMATCH')
    write(out/'preview_summary.json',{'prepared':len(prepared),'retrieval':'BM25_LEXICAL_ONLY','focus_facts':18,'expansion_facts':sum(len(REF[k]) for k in EXPANSION),'grade':None});print('PREVIEW 31/31',flush=True)
    return 0 if a.mode=='preview' else campaign(prepared,cases,lock,chat,cp,a.embedding_model,ep,out)
