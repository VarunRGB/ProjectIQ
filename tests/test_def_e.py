from types import SimpleNamespace as NS
import pytest
from projectiq_integrity.def_text import mask_quoted_sentences,unique_source_id


def test_balanced_quotes_across_sentences_and_sections():
    rows=[(0,'Body','Own words before “copied first sentence.'),(1,'Body','Copied second sentence.” Own words after.'),(2,'Body','Unmatched " quotation starts here.'),(3,'References','Source text is not a body quote closing " here.')]
    result=mask_quoted_sentences(rows)
    assert result[0]==('Own words before',True) and result[1]==('Own words after.',True)
    assert result[2][0]==rows[2][2] and result[2][1] is False
    assert result[3][1] is False
    assert unique_source_id('x',{'x':1,'x (2)':2})=='x (3)'


def test_straight_quotes_and_empty_quoted_sentence():
    assert mask_quoted_sentences([(0,'a','"first sentence.'),(1,'a','Second sentence.'),(2,'a','Last sentence."')])=={0:('',True),1:('',True),2:('',True)}


def test_reference_loader_and_line_heading(tmp_path):
    from projectiq_integrity.documents import load_document,load_folder
    (tmp_path/'same.txt').write_text('The student writes a substantive sentence.\nReferences\nThis is a bibliography record.',encoding='utf-8')
    (tmp_path/'same.md').write_text('This is another substantive reference sentence.',encoding='utf-8')
    (tmp_path/'blank.txt').write_text('',encoding='utf-8')
    d=load_document(tmp_path/'same.txt');assert not any('bibliography record' in s.text for s in d.body_sentences())
    audit=[];refs=load_folder(tmp_path,audit=audit)
    assert len(refs)==2 and audit==['NO_COMPARABLE_TEXT']


def test_verbatim_numeric_and_inserted_words():
    from projectiq_integrity.document_check import copy_overlap
    a='The application consistently stores the measured sensor reading using a local database with an indexed timestamp and a unique identifier for each device.'
    b=a.replace('measured sensor','measured new sensor')
    assert copy_overlap(a,a,3)[1] and not copy_overlap(a,b,3)[1]
    assert not copy_overlap('The model trained on 100000 images in the experiment.','The model trained on 100001 images in the experiment.',3)[1]


def test_nli_bad_cardinality_and_range(monkeypatch):
    from projectiq_integrity import document_check as dc
    from projectiq_integrity.ria import models
    for bad in ([],[{'entailment':float('nan')}],[{'entailment':1.1}]):
        model=NS(is_neural=True,backend='transformers-nli',predict=lambda *a:bad)
        monkeypatch.setattr(models,'get_nli',lambda *a:model)
        verdict,backend=dc._confirm_paraphrases([('a','b')],dc.RIA_DEFAULTS)
        assert verdict==[None] and 'unavailable' in backend


def test_lexical_and_pdf_controls():
    from scripts.def_integrity import control_suite
    rows,errors=control_suite(False)
    assert not errors, (errors,rows)


@pytest.mark.parametrize('backends', [None, {}, {'reference_coverage':'COMPLETE'}, {'embeddings':'legacy'}])
def test_legacy_integrity_metadata_optional(backends):
    from projectiq_core.adapters import normalize
    from projectiq_core.contracts import Receipt
    raw={'references':['source'],'words_checked':100,'overall_percent':0.0,
         'percent_in_chunks':0.0,'ai_detection':{'status':'COMPLETED','estimated_percent':0,'interpretation':'Advisory estimate for checked words.'}}
    receipt=Receipt(path='native/integrity.json',sha256='a'*64,origin='LIVE')
    baseline=normalize('integrity',raw,receipt)
    assert baseline.status=='COMPLETED'
    raw['backends']=backends
    result=normalize('integrity',raw,receipt)
    assert result.status==baseline.status and result.limitations==baseline.limitations
    assert next(m.value for m in result.metrics if m.id=='reference_overlap')==0


def test_partial_reference_coverage_retains_overlap():
    from projectiq_core.adapters import normalize
    from projectiq_core.contracts import Receipt
    raw={'references':['readable'],'words_checked':100,'overall_percent':12.5,
         'percent_in_chunks':0.0,'ai_detection':{'status':'COMPLETED','estimated_percent':0,'interpretation':'Advisory estimate for checked words.'},
         'backends':{'reference_coverage':'PARTIAL'}}
    result=normalize('integrity',raw,Receipt(path='native/integrity.json',sha256='a'*64,origin='LIVE'))
    assert result.status=='PARTIAL'
    assert next(m.value for m in result.metrics if m.id=='reference_overlap')==12.5
    assert any('unreadable' in note for note in result.limitations)
