"""J0-A: freeze the production Judge baseline and run its original calibration pilot.
No production grading changes. Synthetic cases are not faculty reference grades.
Run from repo root: python -m scripts.judge_v2_j0 --help
"""
from __future__ import annotations
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from urllib.parse import urlparse

BASE = '8fdc715ffa887c4c69bd6377311d029af2ec9c9f'
TREE = '2cede7c80088cb09dbb413a354b02b363aa760cd'
ADDITIONS = ('scripts/judge_v2_j0.py', 'tests/test_judge_v2_j0.py', 'docs/JUDGE_V2_J0A.md')
SCOPES = ('projectiq_core/', 'projectiq_summarizer/', 'projectiq_research/', 'projectiq_documents/', 'projectiq_integrity/', 'projectiq_executioner/', 'projectiq_ieee/', 'scripts/', 'tests/', 'frontend/bridge/')
SCHEMA = 'judge-v2-j0a/1'


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_new(path, value):
    path = Path(path)
    data = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2).encode('utf-8') + b'\n'
    with path.open('xb') as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            path.unlink(missing_ok=True)
            raise


def git(root, *args, allowed=(0,)):
    result = subprocess.run(['git', '-C', str(root), *args], capture_output=True, check=False)
    if result.returncode not in allowed:
        raise RuntimeError('GIT_COMMAND_FAILED: ' + ' '.join(args[:2]))
    return result


def source_guard(root):
    root = Path(root).resolve()
    if Path(os.fsdecode(git(root, 'rev-parse', '--show-toplevel').stdout).strip()).resolve() != root:
        raise RuntimeError('RUN_FROM_REPOSITORY_ROOT')
    tree = git(root, 'rev-parse', BASE + '^{tree}').stdout.decode().strip()
    if tree != TREE:
        raise RuntimeError('BASELINE_TREE_MISMATCH')
    if git(root, 'merge-base', '--is-ancestor', BASE, 'HEAD', allowed=(0, 1)).returncode:
        raise RuntimeError('HEAD_NOT_DESCENDED_FROM_BASELINE')
    # All tracked content, including staged changes, must match the baseline,
    # except these explicitly additive J0 files. No grading changes allowed.
    exclude = [':(exclude)' + p for p in ADDITIONS]
    if (git(root, 'diff', '--quiet', BASE, '--', '.', *exclude, allowed=(0, 1)).returncode or
            git(root, 'diff', '--cached', '--quiet', BASE, '--', '.', *exclude, allowed=(0, 1)).returncode):
        raise RuntimeError('BASELINE_TRACKED_CONTENT_CHANGED')
    raw = git(root, 'ls-files', '--others', '--exclude-standard', '-z').stdout
    untracked = [os.fsdecode(p) for p in raw.split(b'\0') if p]
    unexpected = sorted(p for p in untracked if p not in ADDITIONS and (p.startswith(SCOPES) or '/' not in p and p.endswith(('.py', '.json', '.toml'))))
    if unexpected:
        raise RuntimeError('UNTRACKED_SOURCE: ' + ', '.join(unexpected[:8]))
    # Explicitly reject assume-unchanged and skip-worktree on baseline paths:
    # those flags could mask changes from git diff.
    marked = git(root, 'ls-files', '-v', '-z').stdout.split(b'\0')
    if any(x and (x[:1].islower() or x[:1] == b'S') and os.fsdecode(x[2:]) not in ADDITIONS for x in marked):
        raise RuntimeError('INDEX_FLAGS_CAN_HIDE_BASELINE_CHANGES')
    entries = git(root, 'ls-tree', '-r', '-z', BASE).stdout
    head = git(root, 'rev-parse', 'HEAD').stdout.decode().strip()
    return {'baseline_commit': BASE, 'baseline_tree': TREE, 'observed_head': head,
            'git_tree_listing_sha256': hashlib.sha256(entries).hexdigest(),
            'tracked_entries': len([x for x in entries.split(b'\0') if x])}


def settings_snapshot():
    from projectiq_summarizer.config import Settings
    s = Settings(judge_samples=1)
    return s, {**asdict(s), 'max_chars': min(18000, max(2000, (s.num_ctx - 2500)*3)),
               'execution_path': 'phase2.calibration.run_calibration'}


def environment():
    packages = sorted((d.metadata.get('Name', '').lower(), d.version) for d in metadata.distributions())
    return {'python': sys.version, 'implementation': platform.python_implementation(),
            'platform': platform.platform(), 'machine': platform.machine(),
            'processor': platform.processor(), 'logical_cpu_count': os.cpu_count(),
            'packages': packages}


def environment_key(env):
    # Normalize tuple/list round-trips through canonical JSON.
    return digest(env)


def pilot_inputs():
    from projectiq_core.phase2.calibration import CASES, BANDS, IDS, calibration_rubric, calibration_bundle
    return {'label_origin': 'EXISTING_AUTHORED_SYNTHETIC_BANDS_NOT_FACULTY_LABELS',
            'criterion_ids': list(IDS), 'bands': BANDS, 'reports': CASES,
            'rubric': calibration_rubric().model_dump(mode='json'),
            'bundles': {k: calibration_bundle(k).model_dump(mode='json') for k in CASES}}


def validate_local_url(url):
    u = urlparse(url)
    if (u.scheme != 'http' or u.hostname not in ('127.0.0.1', 'localhost', '::1') or
            u.username or u.password or u.path not in ('', '/') or u.query or u.fragment):
        raise ValueError('J0_REQUIRES_LOCAL_HTTP_OLLAMA')
    return url.rstrip('/')


def model_identity(settings, *, require_idle=True):
    import requests
    base = validate_local_url(settings.ollama_url)
    with requests.Session() as http:
        http.trust_env = False
        def get(endpoint):
            r = http.get(base + endpoint, timeout=10, allow_redirects=False)
            if r.status_code != 200:
                raise RuntimeError('OLLAMA_PREFLIGHT_HTTP_' + str(r.status_code))
            return r.json()
        tags = get('/api/tags')['models']
        version = get('/api/version')['version']
        loaded = get('/api/ps')['models']
    if not isinstance(loaded, list):
        raise RuntimeError('OLLAMA_PS_INVALID')
    if require_idle and loaded:
        raise RuntimeError('OLLAMA_NOT_IDLE: stop your loaded models before a cold pilot')
    name = settings.model if ':' in settings.model.rsplit('/', 1)[-1] else settings.model + ':latest'
    matches = [x for x in tags if x.get('name') == name or x.get('model') == name]
    if len(matches) != 1:
        raise RuntimeError('MODEL_NOT_UNIQUELY_INSTALLED')
    row = matches[0]
    model_digest = row.get('digest', '')
    if not re.fullmatch(r'(?:sha256:)?[0-9a-f]{64}', model_digest):
        raise RuntimeError('MODEL_DIGEST_MISSING')
    return {'name': name, 'digest': model_digest, 'ollama_version': version,
            'size_bytes': row.get('size'), 'details': row.get('details', {}), 'url': base}


def freeze(root, out):
    guard = source_guard(root)
    _, config = settings_snapshot()
    inputs = pilot_inputs()
    env = environment()
    out.mkdir(parents=True, exist_ok=False)
    write_new(out/'pilot_inputs.json', inputs)
    lock = {'schema': SCHEMA, 'created_utc': now(), 'source': guard, 'settings': config,
            'environment': env, 'environment_sha256': environment_key(env),
            'pilot_inputs_sha256': digest(inputs), 'status': 'SOURCE_AND_PILOT_FROZEN',
            'scope': 'Existing 3-report synthetic calibration pilot only; not the J0 full corpus.'}
    write_new(out/'freeze.json', lock)
    return lock


def check_freeze(root, folder):
    lock = read_json(folder/'freeze.json')
    inputs = read_json(folder/'pilot_inputs.json')
    if lock.get('schema') != SCHEMA or lock.get('status') != 'SOURCE_AND_PILOT_FROZEN':
        raise ValueError('INVALID_FREEZE')
    source = source_guard(root)
    for k in ('baseline_commit', 'baseline_tree', 'git_tree_listing_sha256', 'tracked_entries'):
        if source[k] != lock['source'][k]:
            raise ValueError('SOURCE_LOCK_MISMATCH')
    s, config = settings_snapshot()
    if digest(config) != digest(lock['settings']):
        raise ValueError('SETTINGS_CHANGED_SINCE_FREEZE')
    if environment_key(environment()) != lock['environment_sha256'] or environment_key(lock['environment']) != lock['environment_sha256']:
        raise ValueError('ENVIRONMENT_CHANGED_SINCE_FREEZE')
    if digest(inputs) != lock['pilot_inputs_sha256'] or digest(pilot_inputs()) != lock['pilot_inputs_sha256']:
        raise ValueError('PILOT_INPUTS_CHANGED_SINCE_FREEZE')
    return lock, s, config


def summarize(report, inputs):
    rows = []
    for name in inputs['reports']:
        case = report.get('cases', {}).get(name, {})
        criteria = {c['id']: c for c in case.get('assessment', {}).get('criteria', [])}
        for cid in inputs['criterion_ids']:
            c = criteria.get(cid, {})
            f = c.get('fraction')
            lo, hi = inputs['bands'][name]
            rows.append({'case': name, 'criterion_id': cid, 'status': c.get('status', 'NOT_RUN'),
                         'fraction': f, 'reason': c.get('reason'), 'review_flags': c.get('review_flags', []),
                         'feedback_present': bool(c.get('feedback')), 'evidence_count': len(c.get('evidence_ids', [])),
                         'within_authored_band': None if f is None else lo <= f <= hi})
    resolved = [r for r in rows if r['fraction'] is not None]
    return {'planned_criteria': len(rows), 'resolved_criteria': len(resolved),
            'coverage_percent': round(100*len(resolved)/len(rows), 2) if rows else None,
            'within_band_count': sum(r['within_authored_band'] is True for r in rows),
            'faculty_accuracy': None, 'rows': rows}


def pilot(root, folder, out, *, live):
    from projectiq_core.phase2.calibration import run_calibration
    from projectiq_core.def_telemetry import Sampler, model_metrics
    lock, s, config = check_freeze(root, folder)
    inputs = read_json(folder/'pilot_inputs.json')
    identity = model_identity(s) if live else None
    out.mkdir(parents=True, exist_ok=False)
    start = {'schema': SCHEMA, 'created_utc': now(), 'mode': 'LIVE' if live else 'PREVIEW',
             'freeze_sha256': digest(lock), 'model_identity_before': identity,
             'settings': config, 'scope': 'legacy synthetic calibration path (not production batched workload)'}
    write_new(out/'run_input.json', start)
    llm = None
    release = 'NOT_REQUESTED'
    report = {}
    error = None
    metrics = []
    sample = Sampler()
    try:
        with sample:
            if live:
                from projectiq_summarizer.llm import OllamaClient
                llm = OllamaClient(s)
                llm.check()
            report = run_calibration(llm, preview=not live, max_chars=config['max_chars'], seed=s.seed,
                                     progress=lambda m: print(m, flush=True))
    except KeyboardInterrupt:
        error = 'CANCELLED'
    except Exception as exc:
        error = type(exc).__name__
    finally:
        if llm is not None:
            metrics = model_metrics(llm)
            try:
                from projectiq_core.resources import release_ollama_model
                release = release_ollama_model(llm)
            finally:
                llm.http.close()
    after = None
    try:
        check_freeze(root, folder)
        if live:
            after = model_identity(s, require_idle=False)
            if digest(identity) != digest(after):
                error = 'MODEL_IDENTITY_CHANGED'
    except Exception as exc:
        error = error or ('POST_RUN_VALIDATION_' + type(exc).__name__)
    summary = summarize(report, inputs)
    status = ('CANCELLED' if error == 'CANCELLED' else 'RUN_INVALID_OR_FAILED') if error else report.get('status', 'UNKNOWN')
    if live and release not in ('UNLOAD_VERIFIED', 'ALREADY_UNLOADED') and not error:
        status = 'RESOURCE_RELEASE_UNVERIFIED'
    result = {**start, 'finished_utc': now(), 'status': status, 'error_type': error,
              'model_identity_after': after, 'model_release': release, 'model_metrics': metrics,
              'telemetry': getattr(sample, 'result', None), 'summary': summary,
              'limitations': ['Synthetic authored bands are not teacher ground truth.',
                              'Preview does not measure accuracy or inference performance.',
                              'RSS excludes external Ollama; system available RAM includes all applications.',
                              'This original calibration path does not reproduce production batching or full project collection.']}
    write_new(out/'calibration.json', report)
    write_new(out/'pilot_result.json', result)
    print('J0 pilot:', status, '| resolved:', summary['resolved_criteria'], '/', summary['planned_criteria'], '| output:', out)
    return 0 if status in ('PREVIEW_ONLY', 'PASS') else 130 if status == 'CANCELLED' else 2


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='cmd', required=True)
    f = sub.add_parser('freeze'); f.add_argument('--out', type=Path, required=True)
    v = sub.add_parser('verify'); v.add_argument('--freeze', type=Path, required=True)
    r = sub.add_parser('pilot'); r.add_argument('--freeze', type=Path, required=True); r.add_argument('--out', type=Path, required=True)
    mode = r.add_mutually_exclusive_group(required=True); mode.add_argument('--preview', action='store_true'); mode.add_argument('--live', action='store_true')
    a = p.parse_args(argv); root = Path.cwd()
    try:
        if a.cmd == 'freeze':
            lock = freeze(root, a.out)
            print('J0 freeze:', lock['status'], '| source:', lock['source']['baseline_commit'], '| output:', a.out)
        elif a.cmd == 'verify':
            check_freeze(root, a.freeze); print('J0 freeze: VERIFIED')
        else:
            return pilot(root, a.freeze, a.out, live=a.live)
        return 0
    except (RuntimeError, ValueError, OSError, ImportError, KeyError) as e:
        print('J0 blocked:', str(e), file=sys.stderr); return 1


if __name__ == '__main__':
    raise SystemExit(main())
