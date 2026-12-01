from types import SimpleNamespace
from projectiq_research.models import ParsedDocument,PaperReference
from projectiq_research.section_detector import detect_sections
from projectiq_research.document_parser import load_document
from projectiq_research.agent import analyze_document
from projectiq_research.verification import verify_papers


def test_layout_hints_retain_subsections_and_ignore_body_alias():
    lines=['I. INTRODUCTION','A paragraph containing an ordinary phrase.','state-of-the-art','II. LITERATURE REVIEW','A. First work','Prior work [1].','B. Further work','Other work [2].','III. METHODOLOGY','The pipeline uses a model.','REFERENCES','[1] A. Example, "One", 2023.','[2] B. Example, "Two", 2024.']
    doc=ParsedDocument('synthetic.pdf','\n'.join(lines),heading_lines={1,4,9,11},layout_aware=True)
    lr,refs,_=detect_sections(doc)
    assert lr.heading=='II. LITERATURE REVIEW'
    assert 'A. First work' in lr.content and 'Other work [2]' in lr.content
    assert 'III. METHODOLOGY' not in lr.content
    assert refs.found and '[2]' in refs.content


def test_real_pdf_pipeline_synthetic(tmp_path):
    import fitz
    p=tmp_path/'synthetic.pdf'
    with fitz.open() as d:
        page=d.new_page()
        for i,line in enumerate(['II. LITERATURE REVIEW','Prior work [1] and [2] addresses this topic.','III. METHODOLOGY','The study uses a trained model.','REFERENCES','[1] A. Smith, "A synthetic object detector", 2023.','[2] B. Smith, "A synthetic validation study", 2024.']):
            page.insert_text((45,50+i*23),line,fontsize=11)
        d.save(p)
    parsed=load_document(p)
    assert parsed.layout_aware
    result=analyze_document(p,verify=False)
    assert result.literature_review.found and result.references.found
    assert len(result.papers)==2


def test_technical_resource_does_not_trigger_academic_search():
    class NoLookup:
        def resolve(self,p):raise AssertionError('Technical source should not call academic lookup')
    p=PaperReference(raw='Example software',title='Example software',authors=None,year=2024,doi=None,urls=['https://github.com/example/example'],start_line=1,end_line=1)
    out=verify_papers([p],resolver=NoLookup())
    assert out[0].status=='non_academic_source'
