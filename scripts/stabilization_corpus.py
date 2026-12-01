"""Private PDF corpus gate. No network, model inference or raw text export by default."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from projectiq_documents import extract_pdf
from projectiq_documents.layout import major_name


def analyze(path, research=False):
    start=time.perf_counter();doc=extract_pdf(path);elapsed=time.perf_counter()-start
    lines=[x.text for x in doc.lines]
    heads=[(i,x.page,major_name(x.text) or x.text[:80]) for i,x in enumerate(doc.lines,1) if x.heading]
    refs_start=next((i for i,_,h in heads if h in ('references','bibliography','works cited','reference list','list of references')),None)
    refs_end=next((i for i,_,h in heads if refs_start and i>refs_start),len(lines)+1)
    ref_labels=[int(m.group(1)) for line in lines[refs_start:refs_end-1] if (m:=re.match(r'^\[(\d+)\]',line))] if refs_start else []
    row={'name':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'pages':doc.page_count,'characters':len(doc.text),'words':len(doc.text.split()),'lines':len(lines),'heading_count':len(heads),'heading_names':[h for _,_,h in heads], 'numbered_bibliography_labels':ref_labels,'warnings':list(doc.warnings),'seconds':round(elapsed,4)}
    try:
        from pypdf import PdfReader
        old='\n'.join(p.extract_text() or '' for p in PdfReader(str(path)).pages)
        def fragmented(t):
            lines=[s.strip() for s in t.splitlines() if s.strip()]
            return round(sum(len(s.split())==1 for s in lines)/max(1,len(lines)),4)
        row['legacy_single_word_line_fraction']=fragmented(old);row['geometry_single_word_line_fraction']=fragmented(doc.text)
    except Exception as exc:row['legacy_status']=type(exc).__name__
    if research:
        from projectiq_research.agent import analyze_document
        r=analyze_document(path,verify=False)
        row['research']={'literature_review_found':r.literature_review.found,'literature_heading':r.literature_review.heading,'bibliography_found':r.references.found,'references':len(r.papers),'literature_citations':len(r.literature_citations),'document_citations':len(r.document_citations),'citation_match_records':len(r.citation_reference_matches),'doi_count':sum(bool(p.doi) for p in r.papers)}
    return row


def main():
    p=argparse.ArgumentParser();p.add_argument('--report',type=Path,required=True);p.add_argument('--references',type=Path);p.add_argument('--out',type=Path,required=True);p.add_argument('--expected-references',type=int);p.add_argument('--research',action='store_true');p.add_argument('--require-paper-sections',action='store_true');a=p.parse_args()
    files=[a.report]
    if a.references:files += sorted(a.references.glob('*.pdf'))
    if not all(f.is_file() for f in files):raise SystemExit('A selected PDF does not exist.')
    if a.out.exists():raise SystemExit('Use a new output path.')
    rows=[analyze(f,a.research and i==0) for i,f in enumerate(files)]
    main=rows[0];failures=[]
    for r in rows:
        if not r['characters'] or any(w.endswith('_NO_TEXT_LAYER') for w in r['warnings']):failures.append('READABILITY_REVIEW_REQUIRED:'+r['name'])
    if a.expected_references is not None:
        expected=list(range(1,a.expected_references+1))
        if main['numbered_bibliography_labels']!=expected:failures.append('NUMBERED_BIBLIOGRAPHY_LABELS_MISMATCH')
        if a.research and main['research']['references']!=a.expected_references:failures.append('RESEARCH_REFERENCE_COUNT_MISMATCH')
    if a.require_paper_sections:
        needed={'introduction','literature review','methodology','results','conclusion','references'}
        if not needed<=set(main['heading_names']):failures.append('REQUIRED_PAPER_SECTIONS_MISSING')
        if a.research and not (main['research']['literature_review_found'] and main['research']['literature_citations']>0):failures.append('LITERATURE_REVIEW_CITATIONS_MISSING')
    payload={'status':'FAIL' if failures else 'PASS','failures':failures,'files':rows,'limitations':['Geometric and structural checks, not semantic extraction proof. Inspect actual PDF reading order and tables. No academic metadata lookup performed.']}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('x',encoding='utf-8') as f:json.dump(payload,f,indent=2,ensure_ascii=False)
    print(json.dumps(payload,indent=2,ensure_ascii=False));return 1 if failures else 0
if __name__=='__main__':raise SystemExit(main())
