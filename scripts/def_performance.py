"""D gate: compare isolated/in-process neural stages on identical private inputs.
No Judge Bot calls, no model switching, no downloads, no VM.
"""
from __future__ import annotations
import argparse, hashlib, json, os, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from projectiq_core.def_telemetry import stage,write_telemetry


def signature(kind,raw):
    if kind=='integrity':
        ai=raw.get('ai_detection') or {}
        return {**{k:raw.get(k) for k in ('references','words_checked','sentences_checked','overall_percent','percent_by_category','percent_in_chunks','backends')},
                'ai':{k:ai.get(k) for k in ('status','estimated_percent')},
                'match_categories':[[m.get('index'),m.get('category'),m.get('reference')] for m in raw.get('matches',[])]}
    rr=raw.get('research_report') or {}
    p1=rr.get('phase_1') or {};p2=rr.get('phase_2') or {};p3=rr.get('phase_3') or {}
    return {'phase1':{k:p1.get(k) for k in ('references_found','literature_review_found','reference_entries','matched_reference_entries')},
            'verification':p2.get('status_counts'),'relevance':p3.get('classification_counts'),
            'references':[[r.get('reference_number'),r.get('verification_status'),r.get('relevance_classification'),r.get('citation_role')] for r in rr.get('reference_overview',[]) if isinstance(r,dict)]}


def worker(a):
    from projectiq_core.def_worker import run_neural
    os.environ.update(PROJECTIQ_ISOLATE_NEURAL=a.mode,HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    rows={};signatures={}
    for kind in ('integrity','research'):
        with stage(rows,kind):
            raw=run_neural(kind,a.report,corpus=a.references if kind=='integrity' else None,verify=a.verify_research if kind=='research' else False)
            signatures[kind]=signature(kind,raw)
        del raw
    if not write_telemetry(a.out,{'stages':rows,'signatures':signatures,'isolation':a.mode}):return 1
    return 0


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path,required=True);p.add_argument('--references',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--verify-research',action='store_true');p.add_argument('--worker',action='store_true',help=argparse.SUPPRESS);p.add_argument('--mode',choices=('0','1'),default='0',help=argparse.SUPPRESS);a=p.parse_args()
    if a.worker:return worker(a)
    if not a.report.is_file() or not a.references.is_dir():raise SystemExit('Input not found')
    a.out.mkdir(parents=True,exist_ok=False)
    inputs=lambda:{'report':digest(a.report),'refs':{str(x.relative_to(a.references)):digest(x) for x in sorted(a.references.rglob('*')) if x.is_file() and not x.is_symlink()}}
    before=inputs();runs={};failures=[]
    for mode,label in [('0','in_process'),('1','isolated')]:
        if inputs()!=before:failures.append('INPUT_CHANGED');break
        dest=a.out/(label+'.json');args=[sys.executable,str(Path(__file__).resolve()),'--worker','--mode',mode,'--report',str(a.report.resolve()),'--references',str(a.references.resolve()),'--out',str(dest.resolve())]
        if a.verify_research:args.append('--verify-research')
        env=os.environ.copy();env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
        for key in ('PROJECTIQ_BRIDGE_TOKEN','VITE_BRIDGE_TOKEN'):env.pop(key,None)
        timing={}
        with stage(timing,label):
            with (a.out/(label+'.log')).open('x',encoding='utf-8') as log:
                # Per-stage child timeout is enforced for isolation; a benchmark subprocess is
                # allowed to finish its trusted stage, not forcibly kill an unrelated VM/server.
                code=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT).returncode
        row={'exit_code':code,'process':timing[label]}
        if dest.is_file():row['result']=json.loads(dest.read_text(encoding='utf-8'))
        if code or 'result' not in row:failures.append(label+'_FAILED')
        runs[label]=row;print(label,row['exit_code'],row['process'],flush=True)
    if inputs()!=before:failures.append('INPUT_CHANGED')
    parity=None
    if all(k in runs and 'result' in runs[k] for k in ('in_process','isolated')):
        parity={k:runs['in_process']['result']['signatures'][k]==runs['isolated']['result']['signatures'][k] for k in ('integrity','research')}
        if not all(parity.values()):failures.append('SEMANTIC_SIGNATURE_DIFFERENCE')
        if any(r['process']['memory_status']=='UNAVAILABLE' or any(s['memory_status']=='UNAVAILABLE' for s in r['result']['stages'].values()) for r in runs.values()):failures.append('MEMORY_MEASUREMENT_INCOMPLETE')
    comparison=None
    if parity is not None:
        old=runs['in_process']['process'];new=runs['isolated']['process']
        a_peak=old['sampled_peak_tree_rss_bytes'];b_peak=new['sampled_peak_tree_rss_bytes']
        comparison={'isolated_minus_in_process_seconds':round(new['seconds']-old['seconds'],3),'peak_rss_reduction_bytes':a_peak-b_peak if a_peak is not None and b_peak is not None else None,'min_available_in_process_bytes':old['sampled_min_system_available_bytes'],'min_available_isolated_bytes':new['sampled_min_system_available_bytes']}
    out={'status':'FAIL' if failures else 'PASS','comparison':comparison,'failures':failures,'signature_parity':parity,'runs':runs,'scope':'Identical inputs; sequential fresh processes; external providers opt-in and may vary. Measured parity is not model accuracy. RSS sums may count shared pages; system available includes Ollama and other applications.'}
    if not write_telemetry(a.out/'benchmark.json',out):return 1
    print(json.dumps({k:v for k,v in out.items() if k!='runs'},indent=2));return int(bool(failures))
if __name__=='__main__':raise SystemExit(main())
