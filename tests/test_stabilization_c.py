from types import SimpleNamespace as NS
from projectiq_core.stabilization_signals import meaningful,experimental_facts,RECOVERY_GUIDANCE


def item(id,text,section):return NS(id=id,text=text,data={'section':section})


def test_tiny_excerpt_not_meaningful():
    assert not meaningful('etc.','Abstract')
    assert not meaningful('Architecture','Architecture')
    assert meaningful('The data pipeline contains four stages for collecting and processing training images.')


def test_experimental_validation_requires_context_action_metric_result():
    rows=[item('positive','In an ablation study we evaluated the baseline and measured recall; the results showed an increase to 70%.','IV. RESULTS'),
          item('negative','We compared the baseline confusion matrix and measured zero recall for small objects. The results showed failure modes.','IV. RESULTS'),
          item('future','We will conduct an ablation experiment and report accuracy in future work.','Future work'),
          item('generic','Accuracy, recall, precision and an ablation study are common machine learning metrics.','Methodology'),
          item('unrelated','The stock market benchmark was discussed without a measured result.','Introduction')]
    facts=experimental_facts(rows)
    assert set(facts['test_scenarios'])=={'positive','negative'}
    assert facts['negative_checks']==['negative']


def test_recovery_explicit_no_hallucinated_defect():
    assert 'choose D' in RECOVERY_GUIDANCE['UNSPECIFIED_MISSING_COMPONENTS']


def test_concise_research_context_is_not_trivial():
    short='Task Systems Study [1] supports the workflow.'
    assert not meaningful(short,'8. Literature Review')
    assert meaningful(short,'8. Literature Review',research=True)
    assert meaningful('Task Systems Study [1] supports the task workflow.','8. Literature Review',research=True)
    assert not meaningful('[1] Task Systems Study, 2020.','9. References',research=True)
    assert not meaningful('etc.','Literature Review',research=True)
    assert not meaningful('A short statement with no citation.','Literature Review',research=True)
    assert not meaningful('Task Systems Study [1], volume two.','Literature Review',research=True)
    assert meaningful('Smith and Lee (2020) describe task workflows.','Related Work',research=True)
    assert meaningful('(Smith, 2020) describes task workflow architecture.','Related Work',research=True)
