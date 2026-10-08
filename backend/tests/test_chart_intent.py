from backend.chart_intent import detect_chart_intent, normalize_question


def test_normalize_question_applies_nfkc_casefold_and_whitespace_rules():
    assert normalize_question("  请生成ＰＩＥ　ＣＨＡＲＴ  ") == "请生成pie chart"


def test_pie_synonyms_return_generation_intent_with_canonical_type():
    cases = [
        ("各个月份商品销售的饼图", "饼图"),
        ("各个月份商品销售的饼状图", "饼状图"),
        ("各个月份商品销售的饼形图", "饼形图"),
        ("按月份生成 pie chart", "pie chart"),
    ]
    for question, term in cases:
        intent = detect_chart_intent(question)
        assert intent.mode == "generate"
        assert intent.chart_type == "pie"
        assert intent.confidence in {"explicit", "inferred"}
        assert intent.matched_terms == (term,)


def test_donut_synonyms_return_generation_intent_as_pie():
    cases = [
        ("那你用环形图给我展示吧", "环形图"),
        ("请用圆环图展示门店占比", "圆环图"),
        ("生成甜甜圈图", "甜甜圈图"),
        ("show a donut chart", "donut chart"),
        ("create a doughnut chart", "doughnut chart"),
    ]
    for question, term in cases:
        intent = detect_chart_intent(question)
        assert intent.mode == "generate"
        assert intent.chart_type == "pie"
        assert intent.confidence in {"explicit", "inferred"}
        assert intent.matched_terms == (term,)


def test_bar_line_and_scatter_aliases_return_canonical_types():
    assert detect_chart_intent("各门店画条形图").chart_type == "bar"
    assert detect_chart_intent("展示销售趋势折线图").chart_type == "line"
    assert detect_chart_intent("生成散点图").chart_type == "scatter"
    assert detect_chart_intent("create a bar chart").chart_type == "bar"


def test_explicit_negation_disables_chart_generation():
    intent = detect_chart_intent("不要画图，只告诉我哪个月卖得最好")
    assert intent.mode == "none"
    assert intent.chart_type is None
    assert intent.confidence == "explicit"


def test_existing_chart_analysis_is_not_a_generation_request():
    assert detect_chart_intent("图表中哪个月份最高").mode == "analyze_existing"
    assert detect_chart_intent("饼图中哪个类别占比最高").mode == "analyze_existing"


def test_chart_concept_question_is_not_a_generation_request():
    assert detect_chart_intent("饼图是什么意思").mode == "none"


def test_ambiguous_display_request_requires_clarification():
    intent = detect_chart_intent("展示销售情况")
    assert intent.mode == "clarify"
    assert intent.confidence == "ambiguous"
    assert not intent.allows_generation


def test_plain_analysis_has_no_chart_intent():
    intent = detect_chart_intent("哪个月卖得最好")
    assert intent.mode == "none"
    assert intent.chart_type is None
