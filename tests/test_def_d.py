import json,sys,subprocess
from pathlib import Path
import pytest
from projectiq_core import def_telemetry as t, def_worker as w


def test_measure_and_no_overwrite(tmp_path):
    with t.Sampler(sample=lambda:(100,200,1,0)) as s:pass
    assert s.result['sampled_peak_tree_rss_bytes']==100 and s.result['sampled_min_system_available_bytes']==200
    assert s.result['samples']>=2 and s.result['memory_status']=='SAMPLED' and s.result['seconds']>=0
    out=tmp_path/'metrics.json';assert t.write_telemetry(out,s.result)
    with pytest.warns(RuntimeWarning):assert not t.write_telemetry(out,{'bad':True})
    assert json.loads(out.read_text())==s.result


def test_sampler_unavailable_and_exception(monkeypatch):
    def fail():raise OSError('test')
    monkeypatch.setattr(t,'_sample',fail)
    records={}
    with pytest.raises(RuntimeError):
        with t.stage(records,'agent'):raise RuntimeError('test')
    assert records['agent']['memory_status']=='UNAVAILABLE' and records['agent']['exception_type']=='RuntimeError'


def test_metric_is_bounded_and_does_not_copy_text():
    row=t.ollama_metric({'message':{'content':'secret'},'total_duration':123,'eval_count':8,'prompt_eval_count':-1},1.2)
    assert row['total_ns']==123 and row['generated_tokens']==8 and row['prompt_tokens'] is None and 'message' not in row


def test_worker_disabled_and_bad_policy(monkeypatch,tmp_path):
    monkeypatch.delenv('PROJECTIQ_ISOLATE_NEURAL',raising=False)
    monkeypatch.setattr(w,'execute',lambda *args:{'native':'same'})
    assert w.run_neural('research',tmp_path/'report.txt')=={'native':'same'}
    with pytest.raises(ValueError,match='INVALID_NEURAL_WORKER_KIND'):w.run_neural('student',tmp_path/'report.txt')
    monkeypatch.setenv('PROJECTIQ_ISOLATE_NEURAL','1');monkeypatch.setenv('PROJECTIQ_NEURAL_TIMEOUT','5')
    with pytest.raises(ValueError,match='INVALID_NEURAL_TIMEOUT'):w.run_neural('research',tmp_path/'report.txt')


def test_isolated_worker_contract_and_env(monkeypatch,tmp_path):
    monkeypatch.setenv('PROJECTIQ_ISOLATE_NEURAL','1');monkeypatch.setenv('PROJECTIQ_NEURAL_TIMEOUT','20');monkeypatch.setenv('PROJECTIQ_BRIDGE_TOKEN','secret');monkeypatch.setenv('GITHUB_TOKEN','secret')
    class Fake:
        def __init__(self,args,env):
            assert args[:3]==[sys.executable,'-m','projectiq_core.def_worker']
            assert 'PROJECTIQ_BRIDGE_TOKEN' not in env and 'GITHUB_TOKEN' not in env and env['HF_HUB_OFFLINE']=='1'
            Path(args[args.index('--out')+1]).write_text('{"native": true}',encoding='utf-8')
        def wait(self,timeout=None):return 0
        def poll(self):return 0
    monkeypatch.setattr(w.subprocess,'Popen',Fake)
    assert w.run_neural('integrity',tmp_path/'report.txt',corpus=tmp_path)=={'native':True}


def test_timeout_cleans_worker(monkeypatch,tmp_path):
    monkeypatch.setenv('PROJECTIQ_ISOLATE_NEURAL','1');monkeypatch.setenv('PROJECTIQ_NEURAL_TIMEOUT','10');killed=[]
    class Fake:
        def wait(self,timeout=None):raise subprocess.TimeoutExpired('fake',10)
        def poll(self):return None
    proc=Fake();monkeypatch.setattr(w.subprocess,'Popen',lambda *a,**k:proc);monkeypatch.setattr(w,'_kill',lambda p:killed.append(p))
    with pytest.raises(RuntimeError,match='NEURAL_WORKER_TIMEOUT'):w.run_neural('research',tmp_path/'report.txt')
    assert killed==[proc]


def test_legacy_model_clients_do_not_need_metrics():
    from unittest.mock import Mock
    assert t.model_metrics(Mock())==[]
    assert t.model_metrics(type('Client',(),{'call_metrics':[{'total_ns':1}]})())==[{'total_ns':1}]
