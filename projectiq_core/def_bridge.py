"""Backend-only metadata resolution and finalization helpers."""
from __future__ import annotations
import re
from .def_telemetry import measured_ms


def resolve_public_commit(repository_url,ref=None,*,resolver=None):
    from projectiq_executioner.github_client import parse_github_url,GitHubClient
    if not isinstance(repository_url,str) or len(repository_url)>300 or repository_url!=repository_url.strip():raise ValueError('INVALID_PUBLIC_GITHUB_REPOSITORY')
    try:owner,repo=parse_github_url(repository_url)
    except (RuntimeError,ValueError):raise ValueError('INVALID_PUBLIC_GITHUB_REPOSITORY') from None
    if ref is not None and (not isinstance(ref,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./-]{0,150}',ref) or '..' in ref or '//' in ref or ref.endswith(('/','.'))):raise ValueError('INVALID_REPOSITORY_REF')
    if resolver is None:resolver=GitHubClient(timeout=15).resolve
    canonical=f'https://github.com/{owner}/{repo}'
    try:source=resolver(canonical,ref)
    except (RuntimeError,ValueError,OSError):raise ValueError('REPOSITORY_RESOLUTION_FAILED') from None
    sha=getattr(source,'commit_sha',None);url=getattr(source,'url',None);resolved=getattr(source,'resolved_ref',None)
    if not isinstance(sha,str) or not re.fullmatch(r'[0-9a-f]{40}',sha):raise ValueError('INVALID_RESOLVED_SHA')
    if not isinstance(url,str) or url.lower()!=canonical.lower() or not isinstance(resolved,str) or not resolved or len(resolved)>200 or any(ord(c)<32 for c in resolved):raise ValueError('INVALID_RESOLVED_SOURCE')
    if ref and re.fullmatch(r'[0-9a-fA-F]{40}',ref) and sha!=ref.lower():raise ValueError('RESOLVED_COMMIT_MISMATCH')
    return {'repository_url':canonical,'commit_sha':sha,'resolved_ref':resolved}


def workflow_status(result,exit_code,states):
    # Keep old COMPLETED bridge state for saved results; separate actual workflow status.
    status=result['workflow_status']
    if status=='CANCELLED':return status
    if exit_code or status=='PARTIAL_ERROR' or any(x=='failed' for x in states.values()):return 'PARTIAL_ERROR'
    if status=='INCOMPLETE_ASSESSMENT' or result['assessment'].get('unresolved_criterion_ids'):return 'INCOMPLETE_ASSESSMENT'
    return status


def finish_agent(row,started,now,state,detail=None):
    """Pure monotonic state/timer update. A terminal lane cannot reopen on late progress."""
    previous=row.get('state','waiting')
    if previous not in ('waiting','running') and state in ('waiting','running'):return started
    if state=='running' and started is None:started=now
    row['state']=state
    if detail:row['detail']=detail
    if started is not None and previous in ('waiting','running'):
        row['elapsed_ms']=max(0,int((now-started)*1000))
    return started
