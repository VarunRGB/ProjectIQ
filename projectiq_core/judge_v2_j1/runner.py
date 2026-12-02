"""Opt-in J1 candidate runner; no agents, VM, decisions or production writes."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from time import monotonic
from urllib.parse import urlsplit
from .evidence import VERSION, SYSTEM, canonical, digest, prepare_packet, validate_findings, verify_packet_source

BASELINE = '8fdc715ffa887c4c69bd6377311d029af2ec9c9f'
LOCK = '65bc2c6324ba79d7a0ed64d7d63133cd4e89ec314ab7fcc45cecfabcdf0ff953'
FOCUS = ('clinic-weak','clinic-adequate','clinic-strong','clinic-plain','clinic-reordered','lab-strong')


def load(path):
    if path.stat().st_size>32_000_000:raise ValueError('INPUT_TOO_LARGE')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path,v):
    with path.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(v,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')


def verify_freeze(freeze):
    lock=load(freeze/'lock.json');corpus=load(freeze/'corpus.json')
    if digest(lock)!=LOCK or lock['source']['baseline_commit']!=BASELINE or digest(corpus)!=lock['corpus_sha256']:
        raise ValueError('FROZEN_J0_IDENTITY_MISMATCH')
    if len({x['id'] for x in corpus['cases']})!=len(corpus['cases']):raise ValueError('DUPLICATE_CASE')
    return lock,corpus


def verify_source(lock):
    root=Path(subprocess.check_output(['git','rev-parse','--show-toplevel'],text=True).strip()).resolve()
    # A comparison against the frozen core, not a claim about all dependencies.
    subprocess.run(['git','merge-base','--is-ancestor',BASELINE,'HEAD'],cwd=root,check=True)
    subprocess.run(['git','diff','--quiet',BASELINE,'--','projectiq_core','projectiq_summarizer','projectiq_documents',':(exclude)projectiq_core/judge_v2_j1'],cwd=root,check=True)
    for rel,expected in lock['source']['benchmark_files'].items():
        if hashlib.sha256((root/rel).read_bytes()).hexdigest()!=expected:raise ValueError('BENCHMARK_FILE_CHANGED: '+rel)
    return subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()


def production_prepare(case,cid,*,max_chars):
    # The production seam remains the sole authority on prechecks, applicability,
    # prior decisions and candidate eligibility. No replacement eligibility policy.
    from projectiq_core.phase2.contracts import EvidenceBundle,Rubric,DecisionSet
    from projectiq_core.phase2.scoring import empty_decisions
    from projectiq_core.phase2.suggest import prepare
    from projectiq_core.phase2.intelligence import select_candidates
    from projectiq_core.phase2.research_policy import required_kinds
    bundle=EvidenceBundle.model_validate(case['bundle']);rubric=Rubric.model_validate(case['rubric'])
    base=empty_decisions(bundle,rubric)
    if case['decisions']:
        base=DecisionSet.model_validate({**base.model_dump(mode='json'),'decisions':case['decisions']})
    _,_,selected,deferred,aliases,prompt,diagnostics=prepare(bundle,rubric,criterion_ids=[cid],existing=base,max_chars=max_chars)
    if cid not in selected:
        return {'status':'V1_PRECHECK_NO_INFERENCE','criterion_id':cid,'diagnostic':diagnostics.get(cid),
                'deferral':deferred[cid].model_dump(mode='json') if cid in deferred else None,'grade':None}
    c=next(x for x in rubric.criteria if x.id==cid)
    allowed,best=select_candidates(bundle,c)
    old=json.loads(prompt)['criteria'][0]
    # Retain production scopes and inventory, but not generic heuristic signals
    # or prompt instructions from unrelated criteria. The baseline grade remains unused.
    context={k:old[k] for k in ('runtime_inventory','research_inventory','deterministic_disclosure') if k in old}
    packet=prepare_packet(bundle.model_dump(mode='json'),c.model_dump(mode='json'),[e.id for e in allowed],selected[cid],
                          limits=required_kinds(c),context=context,max_chars=max_chars)
    # Preserve V1 slot/alias provenance privately for a future decision adapter.
    packet['v1_precheck']={'diagnostic':diagnostics[cid],'slot_evidence_ids':{k:[aliases[a] for a in v] for k,v in old['evidence_slots'].items()}}
    verify_packet_source(packet,bundle.model_dump(mode='json'),c.model_dump(mode='json'))
    return {'status':'PREPARED','packet':packet,'grade':None}


def response_schema(packet):
    from typing import Literal
    from pydantic import BaseModel, ConfigDict, Field, create_model
    class Strict(BaseModel):model_config=ConfigDict(extra='forbid',strict=True)
    aliases=tuple(packet['request']['evidence']);dims=tuple(d['id'] for d in packet['request']['criterion']['dimensions'])
    Citation=create_model('Citation',__base__=Strict,alias=(Literal[aliases],...),quote=(str,Field(min_length=3,max_length=500)))
    Finding=create_model('Finding',__base__=Strict,dimension_id=(Literal[dims],...),
        status=(Literal['SUPPORTED','PARTIALLY_SUPPORTED','NOT_FOUND','CONTRADICTED','UNASSESSABLE','NOT_APPLICABLE'],...),
        claim=(str,Field(min_length=1,max_length=600)),citations=(list[Citation],Field(max_length=4)))
    return create_model('Response',__base__=Strict,findings=(list[Finding],Field(min_length=len(dims),max_length=len(dims))))


def model_digest(client):
    r=client.http.get(client.base+'/api/tags',timeout=10,allow_redirects=False)
    r.raise_for_status()
    matches=[m for m in r.json()['models'] if m.get('name')==client.s.model or m.get('model')==client.s.model]
    if len(matches)!=1:raise ValueError('MODEL_IDENTITY_UNAVAILABLE')
    return matches[0]['digest'].removeprefix('sha256:')


def infer(packet,lock):
    from projectiq_summarizer.config import Settings
    from projectiq_summarizer.llm import OllamaClient
    from projectiq_core.resources import release_ollama_model
    s=lock['settings'];u=urlsplit(s['ollama_url'])
    if u.scheme!='http' or u.hostname not in {'localhost','127.0.0.1','::1'} or u.username or u.password or u.path or u.query or u.fragment:raise ValueError('LOCAL_MODEL_REQUIRED')
    settings=Settings(ollama_url=s['ollama_url'],model=s['model'],num_ctx=s['num_ctx'],timeout_s=s['timeout_s'],judge_samples=1,seed=s['seed'])
    client=OllamaClient(settings)
    expected=lock['j0a_model_digest'];started=monotonic();raw=None;attempted=False
    result={}
    try:
        client.check()
        if model_digest(client)!=expected:raise ValueError('MODEL_DIGEST_CHANGED')
        attempted=True
        wire=client.chat_json(SYSTEM,canonical(packet['request']).decode('utf-8'),response_schema(packet),temperature=0.0,seed=s['seed'])
        raw=wire.model_dump(mode='json')
        if model_digest(client)!=expected:raise ValueError('MODEL_DIGEST_CHANGED_DURING_RUN')
        result=validate_findings(packet,raw)
    except Exception as exc:
        result={'status':'REJECTED_OR_MODEL_ERROR','error_type':type(exc).__name__,'error_code':str(exc)[:200] if isinstance(exc,ValueError) else None,'grade':None}
    finally:
        result['release_status']=release_ollama_model(client) if attempted else 'NOT_REQUESTED'
        result['elapsed_seconds']=round(monotonic()-started,3)
        result['model_digest']=expected;result['temperature']=0.0;result['raw_response']=raw
        result['model_metrics']=client.call_metrics
        client.http.close()
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description='J1 candidate: evidence findings only; no grades, agents or VM.')
    p.add_argument('--freeze',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--mode',choices=['preview','live'],default='preview');p.add_argument('--case',nargs='+',default=list(FOCUS))
    p.add_argument('--criterion',nargs='+');p.add_argument('--max-chars',type=int,default=14000)
    args=p.parse_args(argv)
    lock,corpus=verify_freeze(args.freeze);commit=verify_source(lock)
    cases={c['id']:c for c in corpus['cases']}
    if len(set(args.case))!=len(args.case) or not set(args.case)<=set(cases):p.error('unknown/duplicate case')
    if args.criterion and len(set(args.criterion))!=len(args.criterion):p.error('duplicate criterion')
    jobs=[]
    for name in args.case:
        case=cases[name]
        if case['split']!='development' or case['mode']!='qualitative':p.error('only development qualitative cases permitted')
        ids=[c['id'] for c in case['rubric']['criteria'] if c['method']=='JUDGMENT']
        if args.criterion and not set(args.criterion)<=set(ids):p.error('unknown or nonjudgment criterion')
        jobs.extend((name,cid) for cid in (args.criterion or ids))
    if args.mode=='live' and (not args.criterion or len(jobs)>6):p.error('live requires explicit criteria and at most six case-criterion jobs')
    if not 2000<=args.max_chars<=min(14000,lock['settings']['max_chars']):p.error('context budget outside J1 bounds')
    out=args.out.resolve();freeze=args.freeze.resolve()
    if out==freeze or freeze in out.parents:raise ValueError('OUTPUT_MUST_NOT_BE_INSIDE_FREEZE')
    out.mkdir(parents=True,exist_ok=False)
    manifest={'version':VERSION,'status':'EXPERIMENTAL_EVIDENCE_ONLY','mode':args.mode,'freeze_sha256':LOCK,'baseline_commit':BASELINE,'working_commit':commit,'jobs':jobs,'max_chars':args.max_chars,'temperature':0.0,'seed':lock['settings']['seed'],'model_digest_expected':lock['j0a_model_digest'],'system_sha256':digest(SYSTEM),'candidate_source_sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(Path(__file__).parent.glob('*.py'))},'grade':None}
    write(out/'manifest.json',manifest);counts={};rows=[]
    for i,(name,cid) in enumerate(jobs,1):
        print(f'[{i}/{len(jobs)}] {name} / {cid}',flush=True)
        try:
            record=production_prepare(cases[name],cid,max_chars=args.max_chars)
            if args.mode=='live' and record['status']=='PREPARED':record['result']=infer(record['packet'],lock);record['status']=record['result']['status']
        except Exception as exc:
            record={'status':'ERROR','error_type':type(exc).__name__,'error_code':str(exc)[:300],'grade':None}
        record.update(case_id=name,criterion_id=cid,case_sha256=digest(cases[name]))
        record['record_sha256']=digest(record);write(out/f'{name}__{cid}.json',record)
        status=record['status'];counts[status]=counts.get(status,0)+1;rows.append({'case_id':name,'criterion_id':cid,'status':status})
        print('  '+status,flush=True)
    write(out/'summary.json',{'mode':args.mode,'planned':len(jobs),'recorded':len(rows),'counts':counts,'rows':rows,'grade':None,'qualification':'NOT_QUALIFIED_SEMANTIC_REVIEW_REQUIRED'})
    return 0 if not any(k in counts for k in ('ERROR','REJECTED_OR_MODEL_ERROR')) else 2
