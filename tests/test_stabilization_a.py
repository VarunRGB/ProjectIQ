from pathlib import Path
import re
import pytest
from projectiq_documents import extract_pdf
from projectiq_documents.profile import MARKER, MARKER_BYTES, modern_collection, section_chunks, page_metadata


def make_pdf(path):
    import fitz
    with fitz.open() as doc:
        p=doc.new_page(width=600,height=800)
        p.insert_text((45,40),'Synthetic object detection study',fontsize=16)
        p.insert_text((45,100),'I. INTRODUCTION',fontsize=11)
        for i in range(9):
            p.insert_text((45,120+i*17),f'Left column observation number {i+1}.',fontsize=10)
        p.insert_text((315,100),'II. LITERATURE REVIEW',fontsize=11)
        for i in range(9):
            p.insert_text((315,120+i*17),f'Right column discussion number {i+1}.',fontsize=10)
        p=doc.new_page(width=600,height=800)
        p.insert_text((45,50),'III. METHODOLOGY',fontsize=11)
        p.insert_text((45,70),'The pipeline uses a baseline and an ablation study.',fontsize=10)
        p.insert_text((45,120),'REFERENCES',fontsize=11)
        p.insert_text((45,140),'[1] A. Example, "Synthetic study", 2025.',fontsize=10)
        p.insert_text((45,160),'[2] B. Example, "Another study", 2024.',fontsize=10)
        doc.save(path)
    return path


def test_geometry_columns_sections_and_refs(tmp_path):
    doc=extract_pdf(make_pdf(tmp_path/'two_columns.pdf'))
    assert doc.page_count==2
    assert doc.text.index('Left column observation number 9.') < doc.text.index('II. LITERATURE REVIEW')
    assert doc.text.index('Right column discussion number 9.') < doc.text.index('III. METHODOLOGY')
    assert re.findall(r'^\[(\d+)\]',doc.text.split('\nREFERENCES\n')[1],re.M)==['1','2']
    assert 'I. INTRODUCTION' in {r.text for r in doc.lines if r.heading}
    assert 'II. LITERATURE REVIEW' in {r.text for r in doc.lines if r.heading}
    for a,b,excerpt,heading in section_chunks(doc.text,heading_lines=doc.heading_lines):
        assert doc.text[a:b]==excerpt
        assert page_metadata(doc.page_spans(),a,b)['page_start'] in (1,2)


def test_profile_fails_closed(tmp_path):
    assert not modern_collection(tmp_path)
    p=tmp_path/MARKER;p.write_bytes(MARKER_BYTES)
    assert modern_collection(tmp_path)
    p.write_text('{"profile":"unknown"}')
    with pytest.raises(ValueError,match='UNKNOWN_EXTRACTION_PROFILE'):
        modern_collection(tmp_path)


def test_no_text_page_is_not_silently_certified(tmp_path):
    import fitz
    p=tmp_path/'partial.pdf'
    with fitz.open() as doc:
        page=doc.new_page();page.insert_text((30,60),'A readable page with a short statement.')
        doc.new_page();doc.save(p)
    result=extract_pdf(p)
    assert 'PAGE_2_NO_TEXT_LAYER' in result.warnings


def test_sections_preserve_text_and_skip_blank_slices():
    t='I. INTRODUCTION\nThis is a complete sentence.\nII. METHODOLOGY\nThe method is documented.'
    chunks=list(section_chunks(t,heading_lines={1,3}))
    assert [c[3] for c in chunks]==['I. INTRODUCTION','II. METHODOLOGY']
    assert ''.join(c[2] for c in chunks)==t
