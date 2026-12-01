from types import SimpleNamespace as NS
from projectiq_core.c3_hybrid import conflict_notice,blanket_verification_claim
from projectiq_core.c2_profile import enabled,marker_bytes,read_upgrade


def rec(i,data,eligible=True):return NS(id=i,agent='research',kind='RESEARCH_RECORD',eligible_for_review=eligible,data=data)
def bundle():
    return NS(agent_checks={'research':'MATCHED'},items=[rec('a',{'record_type':'research_assessment','verification':{'status_counts':{'metadata_mismatch':3}}}),*[rec(str(i),{'record_type':'reference','reference_number':i,'verification_status':'metadata_mismatch'}) for i in (1,7,10)]],observations={'assessment_upgrade':'C3A'})

def test_all_conflicts_even_if_not_cited():
    b=bundle();s=conflict_notice(b);assert '3 reference(s)' in s and '1, 7, 10' in s
    b.items.pop();assert 'partial list' in conflict_notice(b)
    b.agent_checks['research']='RECEIPT_OR_CONTRACT_MISMATCH';assert conflict_notice(b) is None

def test_contradictory_claim_and_profile(tmp_path):
    assert blanket_verification_claim('All references were verified.')
    assert blanket_verification_claim('No DOI conflicts were found.')
    assert not blanket_verification_claim('Five verified references and three conflicts.')
    b=bundle();assert enabled(b,'C2D') and enabled(b,'C3A') and not enabled(b,'C3B')
    b.observations['assessment_upgrade']='C2D';assert not enabled(b,'C3A')
    (tmp_path/'assessment_upgrade.json').write_bytes(marker_bytes('C3A'));assert read_upgrade(tmp_path)=='C3A'
