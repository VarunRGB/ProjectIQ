"""Optional trusted neural-agent process isolation, not a student-code sandbox."""
from __future__ import annotations
import argparse,json,os,subprocess,sys,tempfile,time
from pathlib import Path
MAX_RESULT=64*1024*1024


def execute(kind, report, corpus=None, verify=False):
    if kind=='integrity':
        if corpus is None:raise ValueError('INTEGRITY_CORPUS_REQUIRED')
        from projectiq_integrity.document_check import check_document
        return check_document(report,corpus).to_dict()
    if kind=='research':
        from projectiq_research.agent import analyze_research_document
        return analyze_research_document(report,verify=verify).to_dict()
    raise ValueError('INVALID_NEURAL_WORKER_KIND')


def _kill(proc):
    # Only this worker's own descendants, never arbitrary Ollama/VM processes.
    try:
        import psutil
        children=psutil.Process(proc.pid).children(recursive=True)
    except Exception:children=[]
    for child in reversed(children):
        try:child.kill()
        except Exception:pass
    if proc.poll() is None:proc.kill()
    proc.wait()


def run_neural(kind,report,*,corpus=None,verify=False):
    if kind not in ('integrity','research'):raise ValueError('INVALID_NEURAL_WORKER_KIND')
    policy=os.getenv('PROJECTIQ_ISOLATE_NEURAL','0')
    if policy not in ('0','1'):raise ValueError('INVALID_NEURAL_ISOLATION_POLICY')
    if policy=='0':return execute(kind,report,corpus,verify)
    try:timeout=int(os.getenv('PROJECTIQ_NEURAL_TIMEOUT','1200'))
    except ValueError:raise ValueError('INVALID_NEURAL_TIMEOUT') from None
    if not 10<=timeout<=7200:raise ValueError('INVALID_NEURAL_TIMEOUT')
    with tempfile.TemporaryDirectory(prefix='projectiq_neural_') as t:
        output=Path(t)/'result.json'
        args=[sys.executable,'-m','projectiq_core.def_worker',kind,'--report',str(Path(report).resolve()),'--out',str(output)]
        if corpus is not None:args+=['--corpus',str(Path(corpus).resolve())]
        if verify:args+=['--verify']
        env=os.environ.copy();env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
        for key in ('PROJECTIQ_BRIDGE_TOKEN','VITE_BRIDGE_TOKEN','GITHUB_TOKEN'):env.pop(key,None)
        # Inherit progress stream; no unbounded pipe or temp log. Collector validates native output.
        proc=subprocess.Popen(args,env=env)
        try:
            try:code=proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:raise RuntimeError('NEURAL_WORKER_TIMEOUT') from None
        finally:
            if proc.poll() is None:_kill(proc)
        if code!=0 or not output.is_file():raise RuntimeError('NEURAL_WORKER_FAILED')
        with output.open('rb') as f:data=f.read(MAX_RESULT+1)
        if len(data)>MAX_RESULT:raise ValueError('NEURAL_WORKER_OUTPUT_LIMIT')
        raw=json.loads(data.decode('utf-8'))
        if not isinstance(raw,dict):raise ValueError('INVALID_NEURAL_WORKER_RESULT')
        print(f'{kind}: isolated worker exited; model process memory released',flush=True)
        return raw


def main():
    p=argparse.ArgumentParser();p.add_argument('kind',choices=('integrity','research'));p.add_argument('--report',type=Path,required=True);p.add_argument('--corpus',type=Path);p.add_argument('--verify',action='store_true');p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    raw=execute(a.kind,a.report,a.corpus,a.verify);data=json.dumps(raw,ensure_ascii=False,allow_nan=False).encode('utf-8')
    if len(data)>MAX_RESULT:raise ValueError('NEURAL_WORKER_OUTPUT_LIMIT')
    with a.out.open('xb') as f:f.write(data)
if __name__=='__main__':main()
