"""Phase E: lexical, semantic, PDF and labelled AI validation. No threshold changes.
Only aggregate metrics are saved; no text excerpts or student names in output.
"""
from __future__ import annotations
import argparse,csv,hashlib,json,os,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
from projectiq_core.def_telemetry import write_telemetry

COPY=('A synthetic sensor gateway sends temperature measurements to the local database. '
      'Every recorded measurement contains a timestamp and the identifier of the sensor. '
      'The scheduler rejects duplicate measurements before committing a new observation. '
      'The dashboard displays the latest valid record from each sensor.')
NEAR=('A synthetic sensor gateway sends temperature observations to the local database. '
      'Every recorded measurement contains a timestamp and the identifier of the device. '
      'The scheduler rejects duplicate readings before committing a new observation. '
      'The dashboard displays the latest valid record from each sensor.')
OTHER=('An illustrated botanical catalogue contains photographs of rare alpine flowers. '
       'Field researchers describe the shape of each petal and its characteristic colour. '
       'The specimens are stored in archival folders at a natural history museum.')


def compact(rep):
    d=rep.to_dict();ai=d.get('ai_detection') or {}
    return {**{k:d.get(k) for k in ('overall_percent','words_checked','sentences_checked','percent_by_category','percent_in_chunks','backends')},
            'references_compared':len(d.get('references') or []),'ai':{k:ai.get(k) for k in ('status','estimated_percent','confidence')}}


def control_suite(real_semantic=False):
    from projectiq_integrity.document_check import check_document
    from projectiq_integrity.ria.config import DEFAULT_SETTINGS
    rows={};fail=[]
    # Lexical controls intentionally independent of neural availability.
    lexical=DEFAULT_SETTINGS.with_overrides(use_embeddings=False)
    with tempfile.TemporaryDirectory(prefix='projectiq_def_controls_') as t:
        root=Path(t);refs=root/'refs';refs.mkdir();(refs/'source.txt').write_text(COPY,encoding='utf-8');report=root/'report.txt'
        for name,content in [('exact',COPY),('near',NEAR),('unrelated',OTHER),('quoted_multi_sentence','“'+COPY+'”'),('bibliography_single_newlines',OTHER+'\nReferences\n'+COPY)]:
            report.write_text(content,encoding='utf-8');rows[name]=compact(check_document(report,refs,ria_settings=lexical,check_ai=False))
        if rows['exact']['percent_by_category'].get('verbatim',0)<99:fail.append('EXACT_CONTROL')
        if rows['near']['percent_by_category'].get('near-verbatim',0)<=0:fail.append('NEAR_CONTROL')
        for n in ('unrelated','quoted_multi_sentence','bibliography_single_newlines'):
            if rows[n]['overall_percent']!=0:fail.append(n.upper()+'_FALSE_OVERLAP')
        empty=root/'empty';empty.mkdir();report.write_text(OTHER,encoding='utf-8');rows['no_references']=compact(check_document(report,empty,ria_settings=lexical,check_ai=False))
        if rows['no_references']['words_checked']!=0 or rows['no_references']['backends'].get('reference_coverage')!='UNAVAILABLE':fail.append('MISSING_CORPUS_DENOMINATOR')
        # Actual PDF compatibility with a planted copy and reference list.
        import fitz
        pdf=root/'control.pdf'
        with fitz.open() as doc:
            page=doc.new_page(width=595,height=842)
            page.insert_text((40,55),'I. INTRODUCTION',fontsize=11)
            page.insert_textbox(fitz.Rect(40,75,280,350),COPY,fontsize=10)
            page.insert_textbox(fitz.Rect(310,75,550,350),OTHER,fontsize=10)
            page.insert_text((40,500),'II. REFERENCES',fontsize=11)
            page.insert_textbox(fitz.Rect(40,520,550,700),COPY,fontsize=10)
            doc.save(pdf)
        original=os.environ.get('PROJECTIQ_INTEGRITY_LAYOUT')
        try:
            for layout in ('legacy','geometry-v1'):
                os.environ['PROJECTIQ_INTEGRITY_LAYOUT']=layout
                rep=check_document(pdf,refs,ria_settings=lexical,check_ai=False);rows['pdf_'+layout]=compact(rep)
                # At least one planted body sentence, no reference-section match.
                if rep.overall_percent<=0 or not any(m.category in ('verbatim','near-verbatim') for m in rep.matches):fail.append('PDF_COPY_NOT_FOUND_'+layout)
                if sum(m.category in ('verbatim','near-verbatim') for m in rep.matches)>4:fail.append('PDF_BIBLIOGRAPHY_OVERLAP_'+layout)
        finally:
            if original is None:os.environ.pop('PROJECTIQ_INTEGRITY_LAYOUT',None)
            else:os.environ['PROJECTIQ_INTEGRITY_LAYOUT']=original
        if real_semantic:
            # Existing repo fixture has independently labelled planted paraphrases,
            # plus exact/negative controls already asserted by test_document_check.py.
            fix=ROOT/'tests'/'fixtures'/'research'
            rep=check_document(fix/'S201_report.txt',fix/'references',check_ai=False)
            rows['real_semantic_fixture']=compact(rep)
            rows['real_semantic_fixture']['confirmed_paraphrase_count']=sum(m.category=='paraphrase' for m in rep.matches)
            if rep.backends.get('embeddings')!='sentence-transformers' or rep.backends.get('nli')!='transformers-nli':fail.append('REAL_SEMANTIC_MODEL_NOT_ESTABLISHED')
            # Do not use a fabricated exact neural score or force thresholds. Compare observed count
            # with fixture's expected 2, surface all misses/excess as review failures.
            expected=('recognising food automatically','dominated by western food')
            hits=[m for m in rep.matches if m.category=='paraphrase']
            found=[any(q in m.text.lower() for m in hits) for q in expected]
            rows['real_semantic_fixture']['expected_paraphrase_hits']=found
            if len(hits)!=2 or not all(found):fail.append('PLANTED_PARAPHRASE_MISMATCH')
    return rows,fail


def calibration(folder):
    from projectiq_integrity import ai_detection
    from projectiq_integrity.config import DEFAULT,ai_detector_info
    from projectiq_integrity.documents import load_document,location_label
    from projectiq_integrity.ria.overlap_analyzer import comparison_texts
    folder=Path(folder);manifest=folder/'labels.csv'
    if not manifest.is_file():raise ValueError('LABEL_MANIFEST_REQUIRED')
    with manifest.open(encoding='utf-8-sig',newline='') as f:labels=list(csv.DictReader(f))
    if not labels:raise ValueError('EMPTY_LABEL_MANIFEST')
    scorer=ai_detection.make_detector(DEFAULT)
    if not scorer.available:return {'status':'NOT_AVAILABLE','reason':'LOCAL_AI_MODEL_MISSING'},['AI_MODEL_MISSING']
    rows=[];seen=set();digests=set();counts={k:0 for k in ('tp','tn','fp','fn','inconclusive','mixed')}
    for i,row in enumerate(labels,1):
        name=row.get('file');expected=str(row.get('expected','')).strip().lower()
        if not isinstance(name,str) or Path(name).name!=name or '/' in name or '\\' in name or Path(name).suffix.lower()!='.txt' or name in seen or expected not in ('human','ai','mixed'):raise ValueError('INVALID_LABEL_ROW')
        seen.add(name);path=folder/name
        if path.is_symlink() or not path.is_file():raise ValueError('LABELLED_SAMPLE_MISSING')
        h=hashlib.sha256(path.read_bytes()).hexdigest()
        if h in digests:raise ValueError('DUPLICATE_CALIBRATION_TEXT')
        digests.add(h);doc=load_document(path);clean=comparison_texts(doc)
        det,passages=ai_detection.estimate([(s.index,location_label(doc,s),clean[s.index][0]) for s in doc.body_sentences() if clean[s.index][0]],scorer=scorer,settings=DEFAULT)
        pct=det.get('estimated_percent');valid=det.get('status')=='COMPLETED' and pct is not None
        if not valid:counts['inconclusive']+=1
        elif expected=='mixed':counts['mixed']+=1
        else:counts[('tp' if pct>=DEFAULT.ai_report_percent else 'fn') if expected=='ai' else ('fp' if pct>=DEFAULT.ai_report_percent else 'tn')]+=1
        rows.append({'sample':i,'label':expected,'status':det.get('status'),'estimated_percent':pct,'scored_passages':sum(p.score is not None for p in passages)})
    human=counts['tn']+counts['fp'];ai=counts['tp']+counts['fn'];fail=[]
    if human==0 or ai==0:fail.append('BOTH_SCORED_LABEL_CLASSES_REQUIRED')
    if counts['inconclusive']:fail.append('CALIBRATION_INCONCLUSIVE_SAMPLES')
    return {'status':'MEASURED' if not fail else 'INCOMPLETE','threshold':ai_detector_info(DEFAULT)['threshold'],'document_flag_percent':DEFAULT.ai_report_percent,'counts':counts,
            'human_false_positive_rate':counts['fp']/human if human else None,'ai_recall':counts['tp']/ai if ai else None,'rows':rows,
            'scope':'Operator labels are not independently authenticated. Small corpus is not a validated detector. No threshold automatically selected or changed.'},fail


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--report',type=Path);p.add_argument('--references',type=Path);p.add_argument('--real-semantic',action='store_true');p.add_argument('--ai-labels',type=Path);p.add_argument('--real-ai',action='store_true');a=p.parse_args()
    if bool(a.report)!=bool(a.references):raise SystemExit('Supply both report and references')
    if a.real_ai and not a.report:raise SystemExit('--real-ai requires --report and --references')
    failures=[];rows={};cal=None
    try:rows,failures=control_suite(a.real_semantic)
    except Exception as exc:failures.append('CONTROL_EXCEPTION_'+type(exc).__name__)
    if a.report:
        from projectiq_integrity.document_check import check_document
        original=os.environ.get('PROJECTIQ_INTEGRITY_LAYOUT')
        try:
            for layout in ('legacy','geometry-v1'):
                os.environ['PROJECTIQ_INTEGRITY_LAYOUT']=layout;start=time.perf_counter()
                try:
                    rows['real_'+layout]=compact(check_document(a.report,a.references,check_ai=a.real_ai));rows['real_'+layout]['seconds']=round(time.perf_counter()-start,3)
                    if a.real_ai and rows['real_'+layout]['ai']['status']!='COMPLETED':failures.append('REAL_AI_NOT_COMPLETED_'+layout)
                except Exception as exc:failures.append('REAL_CORPUS_'+layout+'_'+type(exc).__name__)
        finally:
            if original is None:os.environ.pop('PROJECTIQ_INTEGRITY_LAYOUT',None)
            else:os.environ['PROJECTIQ_INTEGRITY_LAYOUT']=original
    if a.ai_labels:
        try:cal,errors=calibration(a.ai_labels);failures.extend(errors)
        except Exception as exc:failures.append('AI_CALIBRATION_'+type(exc).__name__)
    out={'status':'FAIL' if failures else 'PASS','failures':failures,'controls':rows,'ai_calibration':cal,'real_semantic_requested':a.real_semantic,'ai_calibration_requested':bool(a.ai_labels),'scope':'PASS refers only to requested checks; unrequested real-model or labelled accuracy gates remain pending. Overlap is not misconduct; AI output is advisory.'}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    if not write_telemetry(a.out,out):return 1
    print(json.dumps(out,indent=2));return int(bool(failures))
if __name__=='__main__':raise SystemExit(main())
