"""Local extraction profile: preserve the exact legacy evidence reconstruction path.

A marker selects an algorithm, not an attestation. Old collections have no marker.
New collections use the same immutable profile during evidence rebuild/reassessment.
"""
from pathlib import Path
import re
from .layout import VERSION, major_name

MARKER = 'document_extraction_profile.json'
MARKER_BYTES = b'{"profile":"geometry-v1"}\n'


def modern_collection(root: Path) -> bool:
    p = Path(root) / MARKER
    if p.is_symlink() or getattr(p, 'is_junction', lambda: False)():
        raise ValueError('LINKED_EXTRACTION_PROFILE')
    if not p.exists():
        return False
    with p.open('rb') as f:
        if f.read(len(MARKER_BYTES)+1) != MARKER_BYTES:
            raise ValueError('UNKNOWN_EXTRACTION_PROFILE')
    return True


def modern_bundle(bundle) -> bool:
    return bundle.observations.get('document_extraction_profile') == VERSION


def section_chunks(text: str, *, heading_lines=None):
    """Yield exact slices of the normalized text; no invented page offsets.

    Use geometric heading hints for PDFs; for other formats accept conservative
    standalone Markdown/numbered/known headings. Split at actual boundaries.
    """
    bounds=[(0,'Front matter')];pos=0
    for i,raw in enumerate(text.splitlines(keepends=True),1):
        s=raw.strip(); stripped=re.sub(r'^#{1,6}\s+','',s)
        h = (i in heading_lines) if heading_lines is not None else bool(major_name(stripped) or re.match(r'^#{1,6}\s+\S',s) or re.match(r'^\d{1,2}(?:\.\d{1,2})*[.)]\s+[A-Z][^.!?]{2,85}$',s))
        inline_abstract=bool(re.match(r'^abstract\s*[:\u2013\u2014-]',s,re.I))
        if (h or inline_abstract) and s:
            label='Abstract' if inline_abstract else s[:120]
            if pos==0:bounds[0]=(0,label)
            else:bounds.append((pos,label))
        pos+=len(raw)
    for i,(start,heading) in enumerate(bounds):
        stop=bounds[i+1][0] if i+1<len(bounds) else len(text)
        while start<stop:
            end=min(start+1600,stop)
            if end<stop:
                for sep in ('\n\n','\n','. ',' '):
                    cut=text.rfind(sep,start+650,end)
                    if cut>=0:
                        end=cut+len(sep);break
            excerpt=text[start:end]
            if excerpt.strip():yield start,end,excerpt,heading
            start=end


def page_metadata(spans, start: int, end: int) -> dict:
    pages=[p for a,b,p in spans if start<b and end>a]
    return {'page_start':min(pages),'page_end':max(pages)} if pages else {}
