from types import SimpleNamespace as NS
import pytest
from projectiq_research.source_roles import citation_role
from projectiq_core.c2_profile import marker_bytes,read_upgrade,enabled

def role(**kw):
 args=dict(status='verified',title='Object Detection with Region Proposals',abstract=None,contexts=['Object detection uses region proposals [1].'],independent=['The pipeline uses object detection to label images.'],method_sentences=[],classification='partially_relevant');args.update(kw);return citation_role(**args)

def test_background_is_not_adoption_or_direct_relevance():
 r=role();assert r['citation_role']=='background_context' and r['role_support'] and not r['reported_method_use']
 assert not role(status='metadata_mismatch')['role_support']
 assert not role(contexts=[])['role_support']
 assert not role(independent=['A stock market strategy.'])['role_support']
 assert not role(title='A survey of object detection',contexts=['General machine learning'],independent=['Object detection'])["role_support"]

def test_reported_adoption_versions_and_negative():
 r=role(title='YOLOv7: Object Detection',method_sentences=['We used YOLOv8 for the experiment.']);assert not r['reported_method_use']
 r=role(title='YOLOv7: Object Detection',method_sentences=['We used YOLOv7 for the experiment.']);assert r['reported_method_use']
 assert not role(title='YOLOv7: Object Detection',method_sentences=['We used YOLOv7 but not in the experiment.'])['reported_method_use']
 r=role(status='non_academic_source',raw='Kaggle dataset',title='Example dataset');assert r['citation_role']=='dataset_provenance' and not r['role_support']

def test_profile_immutable_and_legacy(tmp_path):
 assert read_upgrade(tmp_path) is None
 from projectiq_core.c2_profile import MARKER
 p=tmp_path/MARKER;p.write_bytes(marker_bytes('C2B'));assert read_upgrade(tmp_path)=='C2B'
 b=NS(observations={'assessment_upgrade':'C2B'});assert enabled(b,'C2B') and not enabled(b,'C2C')
 p.write_bytes(b'bad');with_error=False
 with pytest.raises(ValueError):read_upgrade(tmp_path)

def test_enrichment_same_doi_only(monkeypatch):
 from projectiq_research.paper_resolver import AcademicPaperResolver
 from projectiq_research.verification_models import AcademicPaperMetadata
 r=AcademicPaperResolver();base=AcademicPaperMetadata('crossref','x','A study of object detection',['Alice Doe'],2024,'10.1234/a')
 item={'id':'W1','title':base.title,'doi':'https://doi.org/10.1234/a','publication_year':2024,'authorships':[{'author':{'display_name':'Doe, Alice'}}],'abstract_inverted_index':{'A':[0],'study':[1]}}
 monkeypatch.setattr(r,'_get_json',lambda *a,**kw:item)
 assert r.enrich_abstract(base)=='A study'
 item['doi']='https://doi.org/10.1234/b';assert r.enrich_abstract(base) is None
 item['doi']='https://doi.org/10.1234/a';item['title']='Unrelated';assert r.enrich_abstract(base) is None


def test_conflicts_stay_visible_and_block_unsupported_research_proposals():
 from projectiq_core.phase2 import hardening
 from projectiq_core.phase2.research_policy import PRESENT
 def rec(i,data):return NS(id=i,agent='research',kind='RESEARCH_RECORD',eligible_for_review=True,data=data,text='Academic metadata and linked citation context.')
 assessment=rec('assessment',{'record_type':'research_assessment','state':PRESENT,'phase_1':{'reference_entries':2,'matched_reference_entries':2,'literature_review_found':True}})
 positive=rec('p',{'record_type':'reference','verification_status':'verified','relevance_classification':'partially_relevant','citation_context_linked':True,'role_support':True,'citation_role':'background_context'})
 conflict=rec('m',{'record_type':'reference','verification_status':'metadata_mismatch','relevance_classification':'partially_relevant','citation_context_linked':True})
 b=NS(items=[assessment,positive,conflict],observations={'evaluation_policy':{'version':hardening.VERSION},'document_extraction_profile':'geometry-v1'},agent_checks={'research':'MATCHED'},report_extraction='COMPLETE')
 c=NS(id='research',focus='RESEARCH',method='JUDGMENT',group='research',allowed_evidence=['REPORT_EXCERPT','RESEARCH_RECORD'],description='Assess use of sources')
 assert hardening.prerequisite(b,c)=='RESEARCH_IDENTITY_RELEVANCE_OR_LINKAGE_REQUIRES_REVIEW'
 b.observations['assessment_upgrade']='C2B';assert hardening.prerequisite(b,c) is None
 assert hardening.research_facts(b)['positive_verified_ids']==['p']
 level=NS(fraction=.5)
 with pytest.raises(ValueError,match='RESEARCH_CONFLICT_CITATION_REQUIRED'):hardening.validate(b,c,level,[positive],'The source supports the report.',None)
 with pytest.raises(ValueError,match='RESEARCH_CONFLICT_DISCLOSURE_REQUIRED'):hardening.validate(b,c,level,[positive,conflict],'The source supports the report.',None)
 hardening.validate(b,c,level,[positive,conflict],'The DOI mismatch requires review; the other source has a documented background connection.',None)
 positive.data['citation_context_linked']=False
 assert hardening.prerequisite(b,c)=='RESEARCH_IDENTITY_RELEVANCE_OR_LINKAGE_REQUIRES_REVIEW'
