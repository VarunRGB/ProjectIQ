from pathlib import Path
import subprocess
import importlib.util
import pytest
from scripts import judge_v2_j0 as j


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], stderr=subprocess.STDOUT).decode().strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'config', 'user.email', 'j0@example.invalid')
    git(tmp_path, 'config', 'user.name', 'J0 fixture')
    (tmp_path/'projectiq_core').mkdir()
    (tmp_path/'projectiq_core/judge.py').write_text('BASELINE = True\n')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'baseline')
    monkeypatch.setattr(j, 'BASE', git(tmp_path, 'rev-parse', 'HEAD'))
    monkeypatch.setattr(j, 'TREE', git(tmp_path, 'rev-parse', 'HEAD^{tree}'))
    return tmp_path


def test_clean_and_additive_commit(repo):
    assert j.source_guard(repo)['tracked_entries'] == 1
    p = repo/j.ADDITIONS[0]; p.parent.mkdir(); p.write_text('# additive')
    git(repo, 'add', j.ADDITIONS[0]); git(repo, 'commit', '-qm', 'J0 only')
    assert j.source_guard(repo)['observed_head'] != j.BASE


def test_unstaged_change_blocked(repo):
    (repo/'projectiq_core/judge.py').write_text('BASELINE = False')
    with pytest.raises(RuntimeError, match='TRACKED_CONTENT_CHANGED'):
        j.source_guard(repo)


def test_staged_change_even_if_working_file_restored(repo):
    p = repo/'projectiq_core/judge.py'; original = p.read_bytes()
    p.write_text('BASELINE = False'); git(repo, 'add', 'projectiq_core/judge.py'); p.write_bytes(original)
    with pytest.raises(RuntimeError, match='TRACKED_CONTENT_CHANGED'):
        j.source_guard(repo)


def test_untracked_source_blocked(repo):
    (repo/'projectiq_core/injected.py').write_text('x = 1')
    with pytest.raises(RuntimeError, match='UNTRACKED_SOURCE'):
        j.source_guard(repo)


def test_hidden_index_flag_blocked(repo):
    git(repo, 'update-index', '--assume-unchanged', 'projectiq_core/judge.py')
    with pytest.raises(RuntimeError, match='INDEX_FLAGS'):
        j.source_guard(repo)


def test_mismatched_tree_blocked(repo, monkeypatch):
    monkeypatch.setattr(j, 'TREE', '0'*40)
    with pytest.raises(RuntimeError, match='TREE_MISMATCH'):
        j.source_guard(repo)


def test_exclusive_artifacts(tmp_path):
    p = tmp_path/'lock.json'; j.write_new(p, {'value': 1})
    with pytest.raises(FileExistsError): j.write_new(p, {'value': 2})
    assert j.read_json(p) == {'value': 1}


def test_canonical_hash_round_trip():
    assert j.digest({'b': (1, 2), 'a': 'é'}) == j.digest({'a': 'é', 'b': [1, 2]})


@pytest.mark.parametrize('url', ['https://localhost:11434', 'http://example.com', 'http://localhost:11434/other', 'http://user@localhost:11434', 'http://localhost:11434?x=1'])
def test_reject_nonlocal_or_ambiguous_endpoints(url):
    with pytest.raises(ValueError): j.validate_local_url(url)


def test_valid_loopback():
    assert j.validate_local_url('http://127.0.0.1:11434/') == 'http://127.0.0.1:11434'


def test_summary_keeps_missing_separate_from_zero():
    inputs = {'reports': {'weak': '', 'strong': ''}, 'criterion_ids': ['c1', 'c2'], 'bands': {'weak': [0,.5], 'strong': [.5,1]}}
    report = {'cases': {'weak': {'assessment': {'criteria': [{'id':'c1','fraction':0,'status':'PROPOSED'}]}}}}
    s = j.summarize(report, inputs)
    assert s['planned_criteria'] == 4 and s['resolved_criteria'] == 1 and s['coverage_percent'] == 25
    assert s['rows'][0]['fraction'] == 0 and s['rows'][0]['within_authored_band'] is True
    assert s['rows'][1]['fraction'] is None and s['rows'][1]['within_authored_band'] is None
    assert s['faculty_accuracy'] is None


def test_freeze_and_drift(repo, monkeypatch):
    config = {'model': 'test'}; env = {'python': 'test'}; inputs = {'reports': {'a': 'text'}}
    monkeypatch.setattr(j, 'settings_snapshot', lambda: (None, config))
    monkeypatch.setattr(j, 'environment', lambda: env)
    monkeypatch.setattr(j, 'pilot_inputs', lambda: inputs)
    out = repo/'outputs/freeze'; j.freeze(repo, out); j.check_freeze(repo, out)
    config['model'] = 'changed'
    with pytest.raises(ValueError, match='SETTINGS_CHANGED'): j.check_freeze(repo, out)
    config['model'] = 'test'; env['python'] = 'changed'
    with pytest.raises(ValueError, match='ENVIRONMENT_CHANGED'): j.check_freeze(repo, out)
    env['python'] = 'test'; inputs['reports']['a'] = 'changed'
    with pytest.raises(ValueError, match='PILOT_INPUTS_CHANGED'): j.check_freeze(repo, out)


@pytest.mark.skipif(importlib.util.find_spec('projectiq_core') is None, reason='production repository not present')
def test_production_pilot_preview_no_model(monkeypatch):
    from projectiq_core.phase2.calibration import run_calibration
    from projectiq_summarizer.llm import OllamaClient
    def forbidden(*args, **kwargs): raise AssertionError('Preview attempted inference')
    monkeypatch.setattr(OllamaClient, '__init__', forbidden)
    inputs = j.pilot_inputs()
    report = run_calibration(preview=True)
    assert report['status'] == 'PREVIEW_ONLY'
    assert len(inputs['reports']) == 3 and len(inputs['criterion_ids']) == 3
    assert j.summarize(report, inputs)['resolved_criteria'] == 0
