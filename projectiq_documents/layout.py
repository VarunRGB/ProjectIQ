"""Layout-aware text, headings and page spans; no OCR or external services.

Conservative two-column heuristic, not a universal PDF reading-order solver.
Do not use this normalized text to assess the visual formatting of the PDF.
"""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable

VERSION = 'geometry-v1'
MAX_PAGES = 500
MAX_CHARS = 2_000_000
MAX_LINES = 100_000
_INVISIBLE = str.maketrans('', '', '\u200b\u200c\u200d\ufeff\u00ad')
_MAJOR = {
    'abstract', 'introduction', 'literature review', 'review of literature',
    'literature survey', 'related work', 'related works', 'related studies',
    'background and related work', 'background', 'previous studies', 'prior work',
    'state of the art', 'state of art', 'research objectives', 'problem statement',
    'objectives', 'scope', 'requirements', 'methodology', 'proposed methodology',
    'methods', 'materials and methods', 'system design', 'architecture',
    'technical design', 'design', 'implementation', 'experiments', 'experimental work',
    'experimental results', 'experimental evaluation', 'testing', 'testing strategy',
    'validation', 'evaluation', 'results', 'results and discussion', 'discussion',
    'limitations', 'conclusion', 'conclusions', 'future work', 'references',
    'bibliography', 'works cited', 'reference list', 'list of references',
    'acknowledgments', 'acknowledgements', 'appendix', 'appendices',
    'supplementary material', 'author biographies', 'author contributions',
    'conflict of interest', 'declarations', 'related literature', 'prior studies',
    'existing work', 'review of related literature', 'review of related work',
}
_COMPACT = {re.sub(r'[^a-z0-9]', '', v): v for v in _MAJOR}
_PREFIX = re.compile(r'^(?:[IVXLCDM]+\.|\d{1,2}[.)])\s*$', re.I)
_NUMBERED = re.compile(r'^(?:[IVXLCDM]+\.|\d{1,2}[.)])\s+(.+)$')
_SUB = re.compile(r'^(?:[A-Z][.)]|\d{1,2}(?:\.\d{1,2})+[.)]?)\s+\S')
_REF = re.compile(r'^\[\d{1,4}\](?:\s|$)')
_SPECIAL = re.compile(r'^(?:\[\d{1,4}\]|[\u2022\u25cf\u25aa]|\d+[.)]\s|Figure\s+\d+[:.]|Fig\.\s*\d+[:.]|Table\s+[\dIVX]+[:.]|Algorithm\s+\d+[:.]|Keywords\s*[:\u2013\u2014-])', re.I)


def clean(value: str) -> str:
    return re.sub(r'\s+', ' ', value.translate(_INVISIBLE)).strip()


def major_name(value: str) -> str | None:
    value = clean(value)
    m = _NUMBERED.match(value)
    if m:
        value = m.group(1)
    value = value.strip(' :\u2013\u2014-')
    return _COMPACT.get(re.sub(r'[^a-z0-9]', '', value.casefold()))


@dataclass(frozen=True)
class Line:
    text: str
    page: int
    box: tuple[float, float, float, float]
    heading: bool = False


@dataclass(frozen=True)
class Link:
    url: str
    line: int
    page: int


@dataclass(frozen=True)
class LayoutDocument:
    text: str
    lines: tuple[Line, ...]
    links: tuple[Link, ...]
    page_count: int
    warnings: tuple[str, ...]
    @property
    def heading_lines(self) -> set[int]:
        return {i for i, row in enumerate(self.lines, 1) if row.heading}

    def page_spans(self) -> list[tuple[int, int, int]]:
        spans = []
        start = 0
        for row in self.lines:
            end = start + len(row.text)
            if spans and spans[-1][2] == row.page:
                spans[-1] = (spans[-1][0], end, row.page)
            else:
                spans.append((start, end, row.page))
            start = end + 1
        return spans


@dataclass(frozen=True)
class _Piece:
    text: str
    box: tuple[float, float, float, float]
    block: int
    size: float
    bold: bool


def _union(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _pieces(page) -> list[_Piece]:
    parts = []
    # Preserve text spacing/ligatures, without copying embedded image bytes.
    for bi, block in enumerate(page.get_text('dict', flags=1 | 2)['blocks']):
        if block.get('type') != 0:
            continue
        for line in block.get('lines', []):
            direction = line.get('dir', (1, 0))
            # Vertical marginal licensing text must not be interleaved with prose.
            # It remains in the original PDF; not counted as body text.
            if abs(direction[1]) > .15:
                continue
            spans = line.get('spans', [])
            s = clean(''.join(x.get('text', '') for x in spans))
            if not s:
                continue
            box = tuple(line['bbox'])
            size = max((float(x.get('size', 0)) for x in spans), default=0)
            bold = any(x.get('flags', 0) & 16 for x in spans)
            parts.append(_Piece(s, box, bi, size, bold))
    return parts


def _merge_rows(parts: Iterable[_Piece]) -> list[_Piece]:
    # Some PDF generators make a line out of every justified word. Merge only
    # spatially adjacent pieces in the same column and baseline.
    rows: list[_Piece] = []
    for p in sorted(parts, key=lambda v: ((v.box[1]+v.box[3])/2, v.box[0])):
        cy = (p.box[1]+p.box[3])/2
        match = None
        for i in range(len(rows)-1, max(-1, len(rows)-12), -1):
            q = rows[i]
            qy = (q.box[1]+q.box[3])/2
            if abs(cy-qy) <= max(1.5, min(p.size, q.size)*.20):
                gap = max(p.box[0]-q.box[2], q.box[0]-p.box[2], 0)
                if p.block == q.block or gap <= max(3, min(p.size,q.size)*.60):
                    match = i
                    break
        if match is None:
            rows.append(p)
        else:
            q = rows[match]
            left,right = sorted((p,q),key=lambda v:v.box[0])
            gap = right.box[0]-left.box[2]
            sep = '' if gap < .9 and (len(left.text)==1 or len(right.text)==1) else ' '
            rows[match] = _Piece(left.text+sep+right.text,_union(p.box,q.box),q.block,max(p.size,q.size),p.bold or q.bold)
    return sorted(rows,key=lambda p:(p.box[1],p.box[0]))


def _column_order(parts: list[_Piece], width: float, height: float) -> tuple[list[_Piece], bool]:
    mid = width/2
    left = [p for p in parts if p.box[2] < mid+width*.018 and p.box[2]-p.box[0] > width*.22]
    right = [p for p in parts if p.box[0] > mid-width*.018 and p.box[2]-p.box[0] > width*.22]
    # Need sustained text in both columns, not just author names or one table.
    two = len(left)>=5 and len(right)>=5 and (max(x.box[3] for x in left)-min(x.box[1] for x in left)>height*.13) and (max(x.box[3] for x in right)-min(x.box[1] for x in right)>height*.13)
    if not two:
        return _merge_rows(parts),False
    top = min(min(x.box[1] for x in left),min(x.box[1] for x in right)) - 13
    # A title/author band precedes sustained body columns. Full-width content
    # within the body separates column bands; do not interleave prose by y.
    front = [p for p in parts if p.box[3] < top]
    body = [p for p in parts if p.box[3] >= top]
    wide = [p for p in body if p.box[0]<mid-width*.10 and p.box[2]>mid+width*.10]
    narrow = [p for p in body if p not in wide]
    out = _merge_rows(front)
    def emit(items):
        out.extend(_merge_rows(p for p in items if (p.box[0]+p.box[2])/2 < mid))
        out.extend(_merge_rows(p for p in items if (p.box[0]+p.box[2])/2 >= mid))
    for w in sorted(wide,key=lambda p:p.box[1]):
        before = [p for p in narrow if p.box[1] < w.box[1]-2]
        emit(before)
        narrow = [p for p in narrow if p not in before]
        out.append(w)
    emit(narrow)
    return out,True


def _head(p: _Piece, previous: _Piece | None, following: _Piece | None) -> bool:
    s=p.text
    if _REF.match(s):
        return False
    name=major_name(s)
    if _SUB.match(s) and not name:
        return False
    explicit=bool(_NUMBERED.match(s))
    isolated = (previous is None or previous.block != p.block) or (following is None or following.block != p.block)
    caps=any(c.isalpha() for c in s) and all(not c.isalpha() or c.isupper() for c in s)
    if name:
        # A known alias mid-paragraph is not a section heading. Ambiguous
        # state-of-the-art requires explicit numbering or real heading styling.
        return explicit or ((caps or p.bold or isolated) and (name not in {'state of the art','state of art'} or caps or p.bold))
    return explicit and len(s)<=100 and caps and not re.search(r'\b(?:19|20)\d{2}\b',s)


def _to_lines(parts: list[_Piece], page: int, in_refs=False) -> tuple[list[Line], bool]:
    # Prefix and title can be separate rows in small-cap PDF exports.
    fixed=[];i=0
    while i<len(parts):
        p=parts[i]
        if i+1<len(parts) and _PREFIX.fullmatch(p.text):
            q=parts[i+1]
            if q.block==p.block or (0 <= q.box[1]-p.box[3] <= 5 and abs(q.box[0]-p.box[0])<70):
                if major_name(p.text+' '+q.text):
                    fixed.append(_Piece(p.text+' '+q.text,_union(p.box,q.box),q.block,max(p.size,q.size),p.bold or q.bold));i+=2;continue
        fixed.append(p);i+=1
    out=[];last=None
    for i,p in enumerate(fixed):
        prev=fixed[i-1] if i else None;nxt=fixed[i+1] if i+1<len(fixed) else None
        heading=_head(p,prev,nxt)
        if heading:
            if major_name(p.text) in {'references','bibliography','works cited','reference list','list of references'}:in_refs=True
            else:in_refs=False
        # Retain each bibliography row, list item, caption and section boundary.
        # Else join wrapped lines within an actual PDF block, not across columns.
        if (out and last and not in_refs and not heading and not out[-1].heading
                and p.block==last.block and not _SPECIAL.match(p.text) and not _SUB.match(p.text)
                and not _SPECIAL.match(out[-1].text) and not _SUB.match(out[-1].text)
                and -2 <= p.box[1]-last.box[3] <= max(6,p.size*.65)
                and abs(p.box[0]-last.box[0])<65
                and len(out[-1].text)+len(p.text)<2200):
            q=out.pop();out.append(Line(q.text+' '+p.text,page,_union(q.box,p.box),False))
        else:
            out.append(Line(p.text,page,p.box,heading))
        last=p
    return out,in_refs


def extract_pdf(path: str | Path | bytes) -> LayoutDocument:
    import fitz
    lines=[];links=[];warnings=[];total=0
    with (fitz.open(stream=bytes(path),filetype='pdf') if isinstance(path,(bytes,bytearray)) else fitz.open(str(path))) as doc:
        if doc.needs_pass:raise ValueError('PDF_PASSWORD_REQUIRED')
        if len(doc)>MAX_PAGES:raise ValueError('PDF_PAGE_LIMIT')
        count=len(doc)
        # Detect repeated exact header/footer strings; do not drop one-off data.
        pages=[];marginal=Counter()
        for page in doc:
            parts=_pieces(page);pages.append(parts)
            marginal.update(set(p.text for p in parts if (p.box[3]<page.rect.height*.065 or p.box[1]>page.rect.height*.94) and len(p.text)>8))
        repeat={s for s,n in marginal.items() if n>=3 and n>=count*.5}
        in_refs=False
        for pi,page in enumerate(doc,1):
            parts=[p for p in pages[pi-1] if not (p.text in repeat and (p.box[3]<page.rect.height*.065 or p.box[1]>page.rect.height*.94))]
            ordered,two=_column_order(parts,page.rect.width,page.rect.height)
            pg,in_refs=_to_lines(ordered,pi,in_refs)
            if not pg:warnings.append(f'PAGE_{pi}_NO_TEXT_LAYER')
            elif sum(len(x.text.split()) for x in pg)<15:warnings.append(f'PAGE_{pi}_LOW_TEXT')
            for annotation in page.get_links():
                uri=annotation.get('uri')
                if not isinstance(uri,str) or not uri.startswith(('https://','http://')) or not pg:continue
                rect=annotation.get('from')
                if rect is None:continue
                cx,cy=(rect.x0+rect.x1)/2,(rect.y0+rect.y1)/2
                def distance(row):
                    x0,y0,x1,y1=row.box
                    return max(x0-cx,0,cx-x1)**2+max(y0-cy,0,cy-y1)**2
                idx=min(range(len(pg)),key=lambda j:distance(pg[j]))
                links.append(Link(uri,len(lines)+idx+1,pi))
            total+=sum(len(r.text)+1 for r in pg)
            if total>MAX_CHARS or len(lines)+len(pg)>MAX_LINES:raise ValueError('PDF_TEXT_LIMIT')
            lines.extend(pg)
    return LayoutDocument('\n'.join(x.text for x in lines),tuple(lines),tuple(links),count,tuple(warnings))
