"""Bounded, local-only J1.3 comparison. No agents, VM or marks."""
from __future__ import annotations
import argparse,json,hashlib,re,subprocess
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from zipfile import ZipFile
from .evidence import VERSION,SYSTEM,VALID,digest,canonical,cleaned,call_spec,validate_calls
from .reference import FOCUS,REFERENCE,EXPANSION,audit
from projectiq_core.judge_v2_j1_2.runner import (verify_freeze,production_prepare,write,load,BASELINE,LOCK,model_digest)
from projectiq_core.judge_v2_j1_2.evidence import verify_packet,validate_findings


def hash_file(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def check_source(lock):
    from .pins import PARENTS
    root=Path(subprocess.check_output(['git','rev-parse','--show-toplevel'],text=True).strip()).resolve()
    subprocess.run(['git','merge-base','--is-ancestor',BASELINE,'HEAD'],cwd=root,check=True)
    subprocess.run(['git','diff','--quiet',BASELINE,'--','projectiq_core','projectiq_summarizer','projectiq_documents',*[f':(exclude)projectiq_core/{x}' for x in ('judge_v2_j1','judge_v2_j1_2','judge_v2_j1_3')]],cwd=root,check=True)
    for rel,sha in {**PARENTS,**lock['source']['benchmark_files']}.items():
        if hash_file(root/rel)!=sha:raise ValueError('SOURCE_CHANGED: '+rel)
    return subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()


def prior_records(zip_path,cases):
    records={};expected={(n,'problem_scope') for n in FOCUS}
    with ZipFile(zip_path) as z:
        if z.testzip():raise ValueError('BAD_ZIP')
        for info in z.infolist():
            n=info.filename.replace('\\','/')
            if not n.startswith('live_scope/') or not n.endswith('__problem_scope.json'):continue
            if info.file_size>2_000_000:raise ValueError('OVERSIZE_RECORD')
            r=json.loads(z.read(info));key=(r['case_id'],r['criterion_id'])
            if key not in expected or key in records:raise ValueError('UNEXPECTED_OR_DUPLICATE_RECORD')
            case=cases[key[0]];c=next(x for x in case['rubric']['criteria'] if x['id']==key[1])
            if r['record_sha256']!=digest({k:v for k,v in r.items() if k!='record_sha256'}) or r['case_sha256']!=digest(case):raise ValueError('OLD_RECORD_BINDING_MISMATCH')
            verify_packet(r['packet'],case['bundle'],c)
            if r['status']!=VALID:raise ValueError('OLD_RESULT_NOT_VALID')
            result=validate_findings(r['packet'],r['result']['raw_response'])
            if any(r['result'].get(k)!=v for k,v in result.items()):raise ValueError('OLD_RESULT_MISMATCH')
            records[key]=r
    if set(records)!=expected:raise ValueError('BASELINE_COVERAGE_MISMATCH')
    return records


def local_client(lock,model):
    from projectiq_summarizer.config import Settings
    from projectiq_summarizer.llm import OllamaClient
    s=lock['settings'];u=urlsplit(s['ollama_url'])
    if u.scheme!='http' or u.hostname not in {'localhost','127.0.0.1','::1'} or u.username or u.password or u.path or u.query or u.fragment:raise ValueError('LOCAL_MODEL_REQUIRED')
    client=OllamaClient(Settings(ollama_url=s['ollama_url'],model=model,num_ctx=s['num_ctx'],timeout_s=s['timeout_s'],judge_samples=1,seed=s['seed']))
    client.http.max_redirects=0
    return client


def pin(lock,model):
    c=local_client(lock,model)
    try:
        c.check();d=model_digest(c)
        if not re.fullmatch('[0-9a-f]{64}',d):raise ValueError('INVALID_MODEL_DIGEST')
        return d
    finally:c.http.close()


def require_idle(lock,model):
    c=local_client(lock,model)
    try:
        r=c.http.get(c.base+'/api/ps',timeout=5,allow_redirects=False);r.raise_for_status()
        models=r.json()['models']
        if not isinstance(models,list) or models:raise ValueError('OLLAMA_NOT_IDLE_STOP_EXISTING_MODELS_BEFORE_CAMPAIGN')
    finally:c.http.close()


def infer(packet,lock,model,expected,strategy):
    from projectiq_core.resources import release_ollama_model
    c=local_client(lock,model);started=monotonic();calls=[];result={};attempted=False
    try:
        require_idle(lock,model)
        c.check()
        if model_digest(c)!=expected:raise ValueError('MODEL_DIGEST_CHANGED')
        dims=[None] if strategy=='batch' else [d['id'] for d in packet['dimensions']]
        for d in dims:
            request,schema,removed=call_spec(packet,strategy,d)
            row={'dimension':d,'request_sha256':digest(request),'request':request,'schema':schema.model_json_schema(),'removed_spans':removed,'response':None}
            calls.append(row);attempted=True;t=monotonic()
            print(f'  {model} {strategy} {d or "all"}',flush=True)
            try:row['response']=c.chat_json(SYSTEM,canonical(request).decode('utf-8'),schema,temperature=0.0,seed=lock['settings']['seed']).model_dump(mode='json')
            finally:row['seconds']=round(monotonic()-t,3)
            if model_digest(c)!=expected:raise ValueError('MODEL_DIGEST_CHANGED_DURING_RUN')
        result=validate_calls(packet,strategy,[x['response'] for x in calls])
    except Exception as exc:
        result={'status':'REJECTED_OR_MODEL_ERROR','error_type':type(exc).__name__,'error_code':str(exc)[:300],'grade':None}
    finally:
        result.update(release_status=release_ollama_model(c) if attempted else 'NOT_REQUESTED',elapsed_seconds=round(monotonic()-started,3),model=model,model_digest=expected,strategy=strategy,calls=calls,model_metrics=c.call_metrics)
        c.http.close()
    return result


def aggregate(rows):
    return {'matched':sum(r['audit']['matched'] for r in rows),'total':sum(r['audit']['total'] for r in rows),'valid':sum(r['result']['status']==VALID for r in rows),'cases':len(rows),'seconds':round(sum(r['result']['elapsed_seconds'] for r in rows),3),'logical_calls':sum(len(r['result']['calls']) if 'calls' in r['result'] else 1 for r in rows),'release_ok':all(r['result'].get('release_status') in ('UNLOAD_VERIFIED','ALREADY_UNLOADED') for r in rows)}


def choose(stats):
    # A fixture gate, not general qualification. Do not select structurally
    # broken or resource-unverified candidates. Quality outranks speed.
    valid=[k for k,v in stats.items() if v['total']==12 and v['cases']==3 and v['valid']==3 and v['matched']>=10 and v['release_ok']]
    return min(valid,key=lambda k:(-stats[k]['matched'],stats[k]['seconds'],k)) if valid else None


def make_row(name,cid,case,packet,result):
    row={'case_id':name,'criterion_id':cid,'case_sha256':digest(case),'packet':packet,'result':result,'audit':audit(name,cid,result.get('findings',[])),'grade':None}
    row['record_sha256']=digest(row);return row


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--freeze',type=Path,required=True);p.add_argument('--old-zip',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--mode',choices=['preview','campaign'],default='preview');p.add_argument('--alternative',help='Exact installed local model tag, distinct from J0')
    a=p.parse_args(argv)
    if a.mode=='campaign' and not a.alternative:p.error('--alternative required for campaign')
    lock,corpus=verify_freeze(a.freeze);commit=check_source(lock);cases={c['id']:c for c in corpus['cases']}
    old=prior_records(a.old_zip,cases);out=a.out.resolve();freeze=a.freeze.resolve()
    if out==freeze or freeze in out.parents:raise ValueError('OUTPUT_INSIDE_FREEZE')
    base=lock['settings']['model'];base_pin=lock['j0a_model_digest'];alt_pin=None
    if a.mode=='campaign':
        require_idle(lock,base)
        if pin(lock,base)!=base_pin:raise ValueError('BASELINE_MODEL_CHANGED')
        alt_pin=pin(lock,a.alternative)
        if alt_pin==base_pin:raise ValueError('ALTERNATIVE_MUST_HAVE_DISTINCT_DIGEST')
    out.mkdir(parents=True,exist_ok=False)
    configs={'B':(base,base_pin,'batch'),'C':(base,base_pin,'single'),'D':(a.alternative,alt_pin,'batch')}
    write(out/'manifest.json',{'version':VERSION,'mode':a.mode,'freeze_sha256':LOCK,'commit':commit,'system_sha256':digest(SYSTEM),'settings':lock['settings'],'temperature':0.0,'configs':configs,'old_zip_sha256':hash_file(a.old_zip),'source_sha256':{x.name:hash_file(x) for x in sorted(Path(__file__).parent.glob('*.py'))},'grade':None})
    prepared={};removed_count=0
    for name in ('clinic-weak','clinic-adequate','clinic-strong','clinic-plain','clinic-reordered','lab-strong'):
        case=cases[name]
        if case['split']!='development' or case['mode']!='qualitative':raise ValueError('NOT_DEVELOPMENT_QUALITATIVE')
        for crit in case['rubric']['criteria']:
            cid=crit['id'];r=production_prepare(case,cid,max_chars=14000)
            if r['status']!='PREPARED':raise ValueError('PRODUCTION_PRECHECK_FAILED: '+name+' '+cid)
            packet=r['packet'];request,ids,removed=cleaned(packet)
            if (name,cid) in old and packet!=old[name,cid]['packet']:raise ValueError('BASELINE_PACKET_DRIFT')
            call_spec(packet,'batch');[call_spec(packet,'single',d['id']) for d in packet['dimensions']]
            prepared[name,cid]=packet;removed_count+=len(removed)
            write(out/f'preview__{name}__{cid}.json',{'packet':packet,'cleaned_request':request,'removed_spans':removed,'selectable_ids':ids,'grade':None})
    if len(prepared)!=24:raise ValueError('PREVIEW_COVERAGE_MISMATCH')
    baseline=[]
    for (name,cid),r in old.items():
        if r['result']['model_digest']!=base_pin:raise ValueError('OLD_MODEL_DIGEST_MISMATCH')
        baseline.append(make_row(name,cid,cases[name],r['packet'],r['result']))
    write(out/'A_baseline.json',{'stats':aggregate(baseline),'rows':baseline})
    write(out/'preview_summary.json',{'prepared':len(prepared),'removed_heading_spans':removed_count,'baseline':aggregate(baseline),'grade':None})
    print(f'PREVIEW {len(prepared)}/24; removed {removed_count} heading spans',flush=True)
    if a.mode=='preview':return 0
    stats={}
    for label,(model,expected,strategy) in configs.items():
        rows=[]
        for name in FOCUS:
            cid='problem_scope';packet=prepared[name,cid]
            result=infer(packet,lock,model,expected,strategy);row=make_row(name,cid,cases[name],packet,result);rows.append(row)
            write(out/f'{label}__{name}__{cid}.json',row)
            print(f'{label} {name}: {row["audit"]["matched"]}/4; {result["status"]}',flush=True)
            if result['release_status'] not in ('UNLOAD_VERIFIED','ALREADY_UNLOADED'):
                write(out/'summary.json',{'status':'STOPPED_RESOURCE_GATE','stage':label,'partial_stats':aggregate(rows),'grade':None});return 2
        stats[label]=aggregate(rows);write(out/f'{label}_summary.json',stats[label])
    winner=choose(stats);summary={'status':'NO_CANDIDATE_PASSED_FOCUS','baseline':aggregate(baseline),'candidates':stats,'winner':winner,'semantic_qualification':False,'grade':None}
    if winner:
        model,expected,strategy=configs[winner];rows=[]
        for name,cid in EXPANSION:
            result=infer(prepared[name,cid],lock,model,expected,strategy);row=make_row(name,cid,cases[name],prepared[name,cid],result);rows.append(row)
            write(out/f'E__{name}__{cid}.json',row)
            if result['release_status'] not in ('UNLOAD_VERIFIED','ALREADY_UNLOADED'):
                summary.update(status='STOPPED_RESOURCE_GATE',expansion=aggregate(rows));write(out/'summary.json',summary);return 2
        ex=aggregate(rows);summary['expansion']=ex
        summary['status']='DEVELOPMENT_GATE_PASS_MANUAL_REVIEW_REQUIRED' if ex['valid']==ex['cases']==5 and ex['total']==20 and ex['matched']>=17 and ex['release_ok'] else 'EXPANSION_GATE_FAILED'
    write(out/'summary.json',summary);print(json.dumps(summary,indent=2),flush=True)
    return 0 if summary['status']=='DEVELOPMENT_GATE_PASS_MANUAL_REVIEW_REQUIRED' else 2
