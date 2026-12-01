import sys
from pathlib import Path
from types import SimpleNamespace as NS
import pytest
from projectiq_core.def_bridge import finish_agent,workflow_status,resolve_public_commit
from projectiq_core.def_telemetry import measured_ms


def test_terminal_progress_and_monotonic_freeze():
    row={'state':'waiting'};started=finish_agent(row,None,10,'running');assert started==10
    finish_agent(row,started,14,'done');assert row['elapsed_ms']==4000
    finish_agent(row,started,50,'running');assert row['state']=='done'
    finish_agent(row,started,80,'partial');assert row['elapsed_ms']==4000 and row['state']=='partial'
    assert measured_ms({'seconds':1.234})==1234 and measured_ms({'seconds':float('nan')}) is None


def test_saved_partial_status_not_hidden():
    r={'workflow_status':'COMPLETE','assessment':{'unresolved_criterion_ids':['design']}}
    assert workflow_status(r,0,{'format':'done'})=='INCOMPLETE_ASSESSMENT'
    assert workflow_status(r,2,{'format':'done'})=='PARTIAL_ERROR'
    assert workflow_status(r,0,{'format':'failed'})=='PARTIAL_ERROR'
    r['workflow_status']='CANCELLED';assert workflow_status(r,130,{'format':'failed'})=='CANCELLED'


def test_resolution_is_metadata_only_and_pinned():
    seen=[]
    def resolve(url,ref):seen.append((url,ref));return NS(url=url,commit_sha='a'*40,resolved_ref=ref or 'main')
    url='https://github.com/example/repo.git'
    assert resolve_public_commit(url,resolver=resolve)['commit_sha']=='a'*40
    assert seen==[('https://github.com/example/repo',None)]
    with pytest.raises(ValueError,match='INVALID_PUBLIC_GITHUB_REPOSITORY'):resolve_public_commit('https://localhost/example/repo',resolver=resolve)
    with pytest.raises(ValueError,match='RESOLVED_COMMIT_MISMATCH'):resolve_public_commit(url,'b'*40,resolver=resolve)
    with pytest.raises(ValueError,match='INVALID_REPOSITORY_REF'):resolve_public_commit(url,'main/../bad',resolver=resolve)
    with pytest.raises(ValueError,match='INVALID_RESOLVED_SOURCE'):resolve_public_commit(url,resolver=lambda *a:NS(url='https://github.com/other/repo',commit_sha='a'*40,resolved_ref='main'))


def test_existing_admission_preserved(tmp_path):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'frontend'/'bridge'))
    from local_policy import request_mode
    cfg=tmp_path/'vm.json';cfg.write_text('{}')
    req={'repository_url':'https://github.com/example/repo','executioner':{'mode':'TRUSTED_DEMO','trust_demo_source':True}}
    with pytest.raises(ValueError,match='PINNED_40_CHARACTER_SHA_REQUIRED'):request_mode(req,{},vm_config=cfg,demo_enabled=True)
    req['ref']='a'*40;req['executioner']['trust_demo_source']=False
    with pytest.raises(ValueError,match='EXPLICIT_DEMO_TRUST_REQUIRED'):request_mode(req,{},vm_config=cfg,demo_enabled=True)
    req['executioner']['trust_demo_source']=True
    assert request_mode(req,{},vm_config=cfg,demo_enabled=True)==('TRUSTED_DEMO',False)


def test_actual_job_timer(monkeypatch):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'frontend'/'bridge'))
    import server
    clock=[100.0];monkeypatch.setattr(server.time,'monotonic',lambda:clock[0]);j=server.Job('r','test','e')
    j.agent('integrity','running');clock[0]=104;j.agent('integrity','done');clock[0]=150;j.agent('integrity','partial','Final saved result')
    assert j.status()['agents']['integrity']['elapsed_ms']==4000
    assert j.status()['agents']['integrity']['state']=='partial'


def test_authenticated_resolution_route_never_starts_job(monkeypatch):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'frontend'/'bridge'))
    import server
    seen=[]
    def lookup(url,ref):
        seen.append((url,ref));return {'repository_url':url,'commit_sha':'a'*40,'resolved_ref':'main'}
    monkeypatch.setattr(server,'resolve_public_commit',lookup)
    monkeypatch.setattr(server,'start',lambda *a:pytest.fail('Metadata route started evaluation'))
    class Request:
        allowed=True;payload={'repository_url':'https://github.com/example/repo'}
        def permitted(self):return self.allowed
        def parts(self):return ['api','resolve-repository']
        def body(self):return self.payload
        def send_json(self,code,body):self.response=(code,body);return self.response
    q=Request();server.Handler.do_POST(q);assert q.response[0]==200 and len(seen)==1
    q.payload={'repository_url':'https://github.com/example/repo','trust_demo_source':True};server.Handler.do_POST(q);assert q.response[0]==422 and len(seen)==1
    q.allowed=False;server.Handler.do_POST(q);assert len(seen)==1
