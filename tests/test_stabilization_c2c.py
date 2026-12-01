from types import SimpleNamespace as NS
from projectiq_core.c2_quality import coverage_groups,broaden_candidates,add_coverage_slots,coverage_ok,feedback_error

def ev(i,h,text):return NS(id=i,kind='REPORT_EXCERPT',eligible_for_review=True,artifact_sha256='a',locator=i,data={'section':h},text=text)

def samples():
 return [ev('a','Introduction','The report defines a task scheduling problem and explains the target users and their objectives.'),ev('b','Methods','The application stores requests in a database and routes them to independent services for asynchronous processing.'),ev('c','Results','The controlled experiment evaluated fifteen cases and measured a reduction in response latency relative to the baseline.')]

def test_report_quality_diversity_and_schema_slots():
 rows=samples();c=NS(id='report_quality',required_evidence=['REPORT_EXCERPT'])
 groups=coverage_groups(c,rows,{})
 assert len(groups)==2 and groups[0][0].data['section']!=groups[1][0].data['section']
 best=broaden_candidates([rows[0]],rows,groups,3);assert len(best)==3
 pairs=[('E'+str(i),e) for i,e in enumerate(best)]
 slots=add_coverage_slots({'REPORT_EXCERPT':[a for a,_ in pairs]},pairs,groups,1)
 assert set(slots)=={'REPORT_SECTION_1','REPORT_SECTION_2'}
 assert not coverage_ok([groups[0][0]],groups)
 assert coverage_ok([g[0] for g in groups],groups)
 assert not set(slots['REPORT_SECTION_1'])&set(slots['REPORT_SECTION_2'])

def test_design_and_experiment_groups_require_signals():
 c=NS(id='technical_design',required_evidence=['REPORT_EXCERPT']);rows=samples()
 assert coverage_groups(c,rows,{'design_description':['b']})==[]
 assert len(coverage_groups(c,rows,{'design_description':['a','b']}))==2
 c.id='testing_strategy';assert coverage_groups(c,rows,{})==[]

def test_generic_feedback_not_accepted_on_substantial_excerpt():
 c=NS(id='technical_design',levels=[NS(descriptor='Major unexplained design choices or missing components are present in the report.')]);rows=[ev('b','Methods','The application stores requests and routes them to workers. '*20)]
 fb=NS(strength='Architecture described.',limitation='Major unexplained design choices or missing components.',improvement='Describe the actual interfaces.')
 assert feedback_error(c,c.levels[0],fb,rows)=='VAGUE_UNSUPPORTED_LIMITATION'
 fb.limitation='The excerpt describes workers but does not establish the retry policy.'
 assert feedback_error(c,c.levels[0],fb,rows) is None
