"""Immutable opt-in revision of evidence policy per newly collected run."""
from pathlib import Path
MARKER='assessment_upgrade.json'
ORDER=('C2B','C2C','C2D','C3A','C3B','C3C','C3D')

def marker_bytes(version):
    if version not in ORDER:raise ValueError('UNKNOWN_ASSESSMENT_UPGRADE')
    return ('{"profile":"'+version+'"}\n').encode('ascii')

def read_upgrade(root):
    p=Path(root)/MARKER
    if p.is_symlink() or getattr(p,'is_junction',lambda:False)():raise ValueError('LINKED_ASSESSMENT_UPGRADE')
    if not p.exists():return None
    with p.open('rb') as f:data=f.read(100)
    for v in ORDER:
        if data==marker_bytes(v):return v
    raise ValueError('UNKNOWN_ASSESSMENT_UPGRADE')

def enabled(bundle,version):
    v=bundle.observations.get('assessment_upgrade')
    return v in ORDER and ORDER.index(v)>=ORDER.index(version)
