"""placeholder 求值的单元测试 —— 全是纯函数，零 API。

契约见 docs/superpowers/specs/2026-09-28-variable-provenance-design.md §6
"""
from backend.placeholders import FAILED_NOTICE, fill


def test_substitutes_variable():
    ns = {"sales": 2374.5}
    r = fill("销售额 {{sales}} 元", ns)
    assert r.text == "销售额 2374.5 元"
    assert r.filled == 1
    assert r.variables == ["sales"]


def test_applies_format_spec():
    ns = {"ratio": 0.101058}
    r = fill("占比 {{ratio:.2%}}", ns)
    assert r.text == "占比 10.11%"
    assert r.variables == ["ratio"]


def test_records_expression_separately():
    """表达式能代入，但要单独记账 —— 它没有语义标签。"""
    ns = {"monthly": [2374.5, 2255.5]}
    r = fill("最高 {{monthly[0]:.1f}}", ns)
    assert r.text == "最高 2374.5"
    assert r.expressions == ["monthly[0]"]
    assert r.variables == []
