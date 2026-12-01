"""F gate: metadata, static boundary and optional explicitly trusted local VM smoke.
No rubric inference. Never approves untrusted projects, creates approval registries,
or executes student code on the host. Inspect the pinned repository before opting in.
"""
from __future__ import annotations
import argparse,json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from projectiq_core.def_bridge import resolve_public_commit
from projectiq_core.def_telemetry import write_telemetry


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repo',required=True);p.add_argument('--ref',required=True);p.add_argument('--out',required=True,type=Path);p.add_argument('--trust-demo-source',action='store_true');p.add_argument('--vm-config',type=Path);a=p.parse_args()
    if bool(a.vm_config)!=a.trust_demo_source:raise SystemExit('Explicit --trust-demo-source and --vm-config must be supplied together.')
    import re
    if not re.fullmatch('[0-9a-f]{40}',a.ref):raise SystemExit('Supply an inspected, exact 40-character commit SHA.')
    if a.vm_config and not a.vm_config.is_file():raise SystemExit('VM config not found.')
    a.out.mkdir(parents=True,exist_ok=False);result={};fail=[]
    try:
        source=resolve_public_commit(a.repo,a.ref);result['resolved']=source
        from projectiq_executioner.orchestration import evaluate
        static=evaluate({'submission_id':'DEF-STATIC','repository_url':source['repository_url'],'ref':source['commit_sha'],'mode':'STATIC','max_vm_launches':0},output_dir=a.out/'static')
        result['static']={k:static.get(k) for k in ('status','effective_mode','mode','vm_attempts_scheduled','security_attestation','source')}
        if static.get('source',{}).get('commit_sha')!=a.ref or static.get('mode')!='STATIC' or static.get('effective_mode')!='STATIC' or static.get('vm_attempts_scheduled')!=0 or static.get('suites') or static.get('status') not in ('COMPLETED','COMPLETED_WITH_LIMITATIONS','NEEDS_REVIEW'):fail.append('STATIC_BOUNDARY_OR_RESULT_FAILED')
        if a.trust_demo_source and not fail:
            from projectiq_executioner.phase9b.unified import evaluate_project,DemoOptions,validate_extension
            before=hashlib.sha256(a.vm_config.read_bytes()).hexdigest()
            raw=evaluate_project(source['repository_url'],a.ref,a.out/'demo',submission_id='DEF-TRUSTED-DEMO',options=DemoOptions(vm_config=a.vm_config,trust_demo_source=True))
            d=validate_extension(raw)
            result['demo']={k:d.get(k) for k in ('status','source','selected_path','vm_start_attempts','vm_attempt_count_uncertain','temporary_approval_cleanup','original_config_unchanged','security_attestation','automatic_untrusted_execution','runtime_permission','grade_credit','smoke','functional_tests_executed')}
            if d.get('status') not in ('SMOKE_EVIDENCE_COMPLETE','FUNCTIONAL_EVIDENCE_COMPLETE'):fail.append('TRUSTED_RUNTIME_NOT_VERIFIED')
            if d.get('vm_start_attempts')!=1 or d.get('vm_attempt_count_uncertain') is not False or d.get('temporary_approval_cleanup')!='REMOVED' or d.get('original_config_unchanged') is not True or hashlib.sha256(a.vm_config.read_bytes()).hexdigest()!=before:fail.append('VM_CLEANUP_OR_CONFIG_NOT_VERIFIED')
            if d.get('grade_credit') is not None or d.get('automatic_untrusted_execution') is not False or d.get('runtime_permission') is not False or d.get('security_attestation')!='NOT_ATTESTED_FOR_UNTRUSTED_STUDENTS':fail.append('DEMO_SCOPE_VIOLATION')
    except Exception as exc:fail.append('EXECUTIONER_GATE_'+type(exc).__name__)
    out={'status':'FAIL' if fail else 'PASS','failures':fail,'trusted_vm_requested':a.trust_demo_source,'results':result,'scope':'Metadata/static gate plus optional operator-trusted one-VM run; not security attestation or unrestricted grading evidence. Runtime unrequested means pending.'}
    if not write_telemetry(a.out/'gate.json',out):return 1
    print(json.dumps(out,indent=2));return int(bool(fail))
if __name__=='__main__':raise SystemExit(main())
