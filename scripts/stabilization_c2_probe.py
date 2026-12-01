"""Private operator probe for metadata replay and summary/IEEE checks. No VM or LLM."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--baseline-research',type=Path);p.add_argument('--expect-refs',type=int)
    p.add_argument('--expect-replay-status',action='append',default=[],metavar='INDEX=STATUS')
    p.add_argument('--expect-url-count',action='append',default=[],metavar='INDEX=COUNT')
    p.add_argument('--online',action='store_true',help='Opt in to academic metadata lookups; no neural models')
    p.add_argument('--summary-format',action='store_true',help='After C2D: run summary/IEEE only')
    a=p.parse_args()
    from projectiq_research.agent import analyze_document
    from projectiq_research.metadata_repairs import arxiv_identifier
    from projectiq_research.verification import _build_result,verify_papers
    from projectiq_research.verification_models import AcademicPaperMetadata
    result=analyze_document(a.report,verify=False)
    baseline=json.loads(a.baseline_research.read_text(encoding='utf-8-sig')) if a.baseline_research else {}
    if baseline and len(baseline.get('papers',[]))!=len(result.papers):raise ValueError('BASELINE_REFERENCE_COUNT_DIFFERS')
    rows=[];fail=[];live=verify_papers(result.papers) if a.online else []
    if a.expect_refs is not None and len(result.papers)!=a.expect_refs:fail.append('REFERENCE_COUNT_MISMATCH')
    for i,paper in enumerate(result.papers):
        row={'reference':i+1,'title':paper.title,'submitted_authors':paper.authors,'submitted_year':paper.year,
             'doi':paper.doi,'arxiv_identifier':arxiv_identifier(paper.raw),'urls':paper.urls}
        if baseline:
            # Match exact raw citation, not array index alone. No fabricated metadata.
            old=baseline['papers'][i]
            if old.get('raw')!=paper.raw:
                row['replay']='SKIPPED_RAW_ENTRY_CHANGED'
            else:
                v=baseline.get('verification_results',[])
                if i<len(v):
                    v=v[i];row['previous_status']=v.get('status')
                    if v.get('verified_title'):
                        meta=AcademicPaperMetadata(v.get('provider') or 'unknown',None,v['verified_title'],v.get('verified_authors',[]),v.get('verified_year'),v.get('verified_doi'),v.get('verified_url'),v.get('verified_abstract'))
                        repaired=_build_result(paper,meta)
                        row['replay']={'status':repaired.status,'author_match':repaired.author_match,'notes':repaired.notes}
                    else:row['replay']='NO_SAVED_PROVIDER_METADATA'
        if live:
            v=live[i];row['live']={'status':v.status,'author_match':v.author_match,'verified_doi':v.verified_doi,'verified_year':v.verified_year,'abstract_available':bool(v.verified_abstract),'notes':v.notes}
        rows.append(row)
    for rule in a.expect_replay_status:
        index,expected=rule.split('=',1);i=int(index)-1
        if not 0<=i<len(rows):raise ValueError('EXPECTED_REFERENCE_INDEX_OUT_OF_RANGE')
        replay=rows[i].get('replay')
        if not isinstance(replay,dict) or replay.get('status')!=expected:fail.append(f'REPLAY_STATUS_MISMATCH_REFERENCE_{i+1}')
    for rule in a.expect_url_count:
        index,expected=rule.split('=',1);i=int(index)-1
        if not 0<=i<len(rows):raise ValueError('EXPECTED_REFERENCE_INDEX_OUT_OF_RANGE')
        if len(rows[i]['urls'])!=int(expected):fail.append(f'URL_COUNT_MISMATCH_REFERENCE_{i+1}')
    output={'status':'FAIL' if fail else 'PASS','failures':fail,'bibliography_found':result.references.found,
            'reference_count':len(rows),'citation_match_records':len(result.citation_reference_matches),'references':rows,
            'scope':'Extraction/metadata probe only. Replay uses previously saved provider data, not a new external verification. No relevance or grading model invoked.'}
    if a.summary_format:
        from projectiq_core.phase2.hardening import grounded_summary
        from projectiq_core.ieee_integration import run_ieee_check
        from projectiq_documents import extract_pdf
        layout=extract_pdf(a.report)
        output['summary']=grounded_summary(layout.text,layout_sections=True,heading_lines=layout.heading_lines,summary_upgrade=True)
        output['ieee']=run_ieee_check(a.report)
        if output['ieee'].get('status')=='FAILED':fail.append('IEEE_CHECK_FAILED')
        output['status']='FAIL' if fail else 'PASS'
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('x',encoding='utf-8') as f:json.dump(output,f,ensure_ascii=False,indent=2)
    print(json.dumps(output,ensure_ascii=False,indent=2));return int(bool(fail))

if __name__=='__main__':raise SystemExit(main())
