from types import SimpleNamespace as NS
from projectiq_core.c3_hybrid import narrative_error,repair_candidate


def test_generic_narrative_and_real_anchor():
    c=NS(id='technical_design',feedback_required=True)
    refs=[NS(kind='REPORT_EXCERPT',text=('The application authenticates requests using signed tokens and PostgreSQL transactional storage. '*20))]
    f=NS(strength='The architecture is reasonable.',limitation='More specific details are needed.',improvement='Add more concrete examples.')
    assert narrative_error(c,f,refs)=='FEEDBACK_NEEDS_GROUNDED_DETAIL'
    f.strength='The documented flow uses signed tokens and PostgreSQL storage.'
    assert narrative_error(c,f,refs) is None
    c.id='custom';assert narrative_error(c,f,refs) is None

def test_draft_is_not_accepted_decision():
    item=NS(criterion_id='technical_design',action='SCORE',level_id='adequate',feedback=None)
    assert repair_candidate(item,['E1'],'VAGUE_UNSUPPORTED_LIMITATION')['level_id']=='adequate'
    assert repair_candidate(item,['E1'],'UNKNOWN_RUBRIC_LEVEL') is None
    assert repair_candidate(item,[],'VAGUE_UNSUPPORTED_LIMITATION') is None
    item.action='DEFER';assert repair_candidate(item,['E1'],'VAGUE_UNSUPPORTED_LIMITATION') is None
