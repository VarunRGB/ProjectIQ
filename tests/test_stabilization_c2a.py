import pytest
from projectiq_research.metadata_repairs import author_match,publication_year,arxiv_identifier,deduplicate_urls,doi_conflict

@pytest.mark.parametrize('submitted,verified,expected',[
 ('S. Liu et al.', ['Liu, Shilong','Zeng, Zhaoyang'],True),
 ('A. Kirillov et al', ['Alexander Kirillov'],True),
 ('J. Smith and A. Jones', ['Jane Smith','Alice Jones'],True),
 ('García, M.', ['Maria Garcia'],True),
 ('John Smith', ['John Doe'],False),
 ('J. Smith et al.', ['T. Li et al.'],False),
 ('et al.', ['Jane Smith'],None),
 (None,['Jane Smith'],None),
])
def test_names(submitted,verified,expected):assert author_match(submitted,verified) is expected

@pytest.mark.parametrize('raw,year',[
 ('J. Doe, "Dataset images collected since 1970s," Kaggle, 2024.Available:https://example.org/1970s',2024),
 ('A. Name, "An analysis of events in 1998," IEEE, 2021.',2021),
 ('Name, A. (2019). Analysis from 1990 to 2018.',2019),
 ('A. Name, "Paper title," Proc. 2008 IEEE conference, 2008. doi: 10.1109/CVPR.2008.4587587',2008),
 ('A. Name, "Paper title," arXiv:2303.05499, 2023.',2023),
 ('A. Name, "A history of 1970s advertising," available online.',None),
 ('A. Name, "Paper title," 2018. Accessed 2024.',2018),
])
def test_year(raw,year):assert publication_year(raw)==year

def test_identifiers_and_wrapped_links():
 assert arxiv_identifier('Paper, arXiv:2303.05499v2, 2023.')=='2303.05499'
 assert arxiv_identifier('https://arxiv.org/pdf/2303.05499v3.pdf')=='2303.05499'
 assert arxiv_identifier('arXiv:2303.05499 and arXiv:2304.12345') is None
 short='https://example.org/data/long-topi';full=short+'cals'
 assert deduplicate_urls([short,full],[full],short+'\ncals.')==[full]
 assert deduplicate_urls([short,full],[full],'Two distinct URLs: '+short+' and '+full)==[short,full]
 assert not doi_conflict('10.1/ABC','10.1/abc')
 assert doi_conflict('10.1234/a','10.1234/b')

def test_verifier_doi_conflict_and_abbreviated_author():
 from projectiq_research.models import PaperReference
 from projectiq_research.verification import _build_result
 from projectiq_research.verification_models import AcademicPaperMetadata
 p=PaperReference('A. Doe et al., "A detailed study of image classification", 2024.', 'A detailed study of image classification','A. Doe et al',2024,'10.1234/a',[],1,1)
 m=AcademicPaperMetadata('openalex','W1',p.title,['Alice Doe'],2024,'10.1234/b',abstract='Independent abstract')
 r=_build_result(p,m);assert r.status=='metadata_mismatch' and r.author_match is True and r.verified_abstract is None
 m.doi=p.doi;r=_build_result(p,m);assert r.status=='verified' and r.verified_abstract
 m.title='An entirely different work';r=_build_result(p,m);assert r.status=='metadata_mismatch'

def test_explicit_arxiv_fallback_is_not_silently_verified():
 from projectiq_research.models import PaperReference
 from projectiq_research.verification import _build_result
 from projectiq_research.verification_models import AcademicPaperMetadata
 p=PaperReference('A. Doe et al., arXiv:2401.12345, 2024.', 'A detailed study of image classification','A. Doe et al',2024,None,[],1,1)
 m=AcademicPaperMetadata('openalex','W1',p.title,['Doe, Alice'],2024,'10.48550/arxiv.2401.12345')
 assert _build_result(p,m).status=='verified'
 m.doi='10.48550/arxiv.2401.99999';assert _build_result(p,m).status=='metadata_mismatch'
 m.doi='10.1234/journal';assert _build_result(p,m).status=='needs_review'


def test_wrapped_url_uses_exact_pdf_link_annotation():
 short='https://example.org/datasets/sample-topi';full=short+'cals-since-1970s'
 raw='[1] Dataset, 2024.Available:'+short+'\ncals-since-1970s.'
 assert deduplicate_urls([short,full],[short],raw)==[full]
 assert deduplicate_urls([short,full+'-different'],[short],raw)==[short,full+'-different']
 assert deduplicate_urls([short,full],[short],raw+'\nMirror: '+short)==[short,full]
 assert deduplicate_urls([short],[short],raw)==[short]


def test_different_doi_corroborated_approximate_title():
 from projectiq_research.models import PaperReference
 from projectiq_research.verification import _build_result
 from projectiq_research.verification_models import AcademicPaperMetadata
 p=PaperReference('A. Doe et al., 2025.', 'Transformer-Enhanced Image Recognition for Small Species','A. Doe et al',2025,'10.1234/a',[],1,1)
 m=AcademicPaperMetadata('openalex','W1',p.title+' with Class Imbalance Handling',['Alice Doe'],2025,'10.1234/b',abstract='Independent abstract')
 r=_build_result(p,m)
 assert .72 <= r.title_similarity < .90
 assert r.status=='metadata_mismatch' and r.verified_abstract is None
 assert any('Submitted DOI differs' in n for n in r.notes)
 m.authors=['Other Person'];m.year=2000
 assert _build_result(p,m).status=='not_found'
