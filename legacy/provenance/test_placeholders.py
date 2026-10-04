"""placeholder 求值的单元测试 —— 全是纯函数，零 API。

契约见 docs/superpowers/specs/2026-09-28-variable-provenance-design.md §6
"""
from legacy.provenance.placeholders import FAILED_NOTICE, fill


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


def test_code_block_untouched():
    """代码块里的 {{...}} 不能被代入 —— 显示出来的代码必须是原样。

    ⚠️ 注意 ns 里**真的有** n —— 这不是"变量不存在所以碰巧没事"，
       而是"变量存在也不能代进去"。
    """
    ns = {"n": 5}
    answer = "看这段：\n\n```python\ntop = df.nlargest({{n}}, '金额')\n```\n\n就这些。"
    r = fill(answer, ns)
    assert "{{n}}" in r.text          # 原样保留
    assert "nlargest({{n}}" in r.text
    assert r.filled == 0


def test_inline_code_untouched():
    ns = {"n": 5}
    r = fill("用 `nlargest({{n}})` 取前几名。", ns)
    assert "{{n}}" in r.text
    assert r.filled == 0


# ══════════════════════════════════════════════════════════════
# 下面两条是**顺序陷阱的护栏** —— 计划 Review Focus 第 1、2 条。
# 它们保护的是 fill() 里"先清空占位符查裸数字、再代入"这个顺序。
# Task 1 Step 12 会用「故意调换顺序看它们变红」验证护栏真的有效。
# ══════════════════════════════════════════════════════════════

def test_substituted_value_is_not_a_bare_number():
    """★ 代进去的值含数字，不能被当成裸数字。

    顺序写反（先代入再查）的话，bare_numbers 会是 ['10.11', '23,476.5']。
    """
    ns = {"ratio": 0.101058, "total": 23476.5}
    r = fill("占比 {{ratio:.2%}}，总额 {{total:,.1f}}", ns)
    assert r.filled == 2
    assert r.bare_numbers == []


def test_format_spec_digits_are_not_bare_numbers():
    """★ 格式说明符里的数字不能算裸数字（代入前不清空就会误判）。"""
    ns = {"x": 1}
    r = fill("值 {{x:.2f}} 结束", ns)
    assert r.bare_numbers == []


def test_numbers_inside_code_block_ignored():
    """★ 代码块里的数字不是数据值，不能算违规（否则假重试死循环）。"""
    ns = {"n": 5}
    r = fill("```python\ntop3 = df.nlargest(3, '金额')\nadj = total * 1.15\n```", ns)
    assert r.bare_numbers == []


def test_bare_numbers_detected():
    r = fill("九月卖得最好，销售额 2374.5 元，占全年约 9.7%。", {})
    assert r.bare_numbers == ["2374.5", "9.7"]


def test_unknown_variable_recorded_and_notice_shown():
    r = fill("占比 {{june_ratio:.2%}}", {"best": 1.0})
    assert r.text == "占比 （取值失败）"
    assert "{{june_ratio:.2%}}" in r.errors[0]
    assert "NameError" in r.errors[0]
    assert r.filled == 0


def test_bad_format_spec_recorded():
    """格式说明符不合法 —— 走和变量不存在同一条失败路径。"""
    r = fill("值 {{x:zzz}}", {"x": 1})
    assert r.text == "值 （取值失败）"
    assert len(r.errors) == 1


def test_non_numeric_value_substituted():
    """★ 值不是数字也要能代，不该崩。"""
    r = fill("结果 {{flag}} 和 {{name}}", {"flag": True, "name": "九月"})
    assert r.text == "结果 True 和 九月"
    assert r.filled == 2
    assert r.bare_numbers == []


def test_unmatched_braces_left_alone():
    """★ 不成对的花括号不该崩、也不该误报。"""
    for weird in ["用 { 表示开始", "空的 {{ }} 不算", "结尾有个 }}"]:
        r = fill(weird, {"x": 1})
        assert r.text == weird
        assert r.filled == 0
        assert r.errors == []


def test_no_numbers_is_compliant():
    r = fill("数据看起来很干净，没有异常。", {})
    assert r.bare_numbers == []
    assert r.compliant is True
    assert r.filled == 0


def test_not_compliant_when_bare_number_present():
    r = fill("总额 100 元。", {})
    assert r.compliant is False


# ══════════════════════════════════════════════════════════════
# eval 的注入陷阱 —— Task 7 实跑演示脚本时暴露的
# ══════════════════════════════════════════════════════════════

def test_fill_does_not_mutate_namespace():
    """★ eval 会往 globals 里注入全套 __builtins__，绝不能让它污染调用方的字典。

    不修的话：传进来一个裸 dict，跑完之后它**多出**一个含
    open / __import__ / eval / exec 的 __builtins__ —— 而这些
    本来是被沙箱白名单挡在外面的东西。

    生产路径目前安全（sandbox.globals 自带过滤过的 __builtins__，
    不会被覆盖），但那个契约是隐式的、没人写下来 —— 传个裸 dict
    就等于把全套内置函数交出去。
    """
    ns = {"x": 1}
    fill("值 {{x}}", ns)
    assert ns == {"x": 1}, f"命名空间被污染了：{list(ns)}"


def test_bare_namespace_has_no_builtins():
    """裸 dict 不该能用内置函数 —— 连 len 都不该有。"""
    r = fill("长度 {{len([1, 2])}}", {})
    assert r.text == "长度 （取值失败）"
    assert "NameError" in r.errors[0]


# ══════════════════════════════════════════════════════════════
# 代码块里的占位符 —— 终审 I-3
# ══════════════════════════════════════════════════════════════

def test_placeholder_inside_inline_code_is_reported():
    """★ 被反引号包住的占位符会**原样漏给用户**，而 errors 是空的。

    代码块要原样保留（不能代入）—— 但**不能让 {{}} 静默漏给用户**。
    Global Constraint 4 明确禁止；而且 errors 空的话，
    三态判定看到两个列表都空，界面**什么都不显示**，
    用户就那么看着正文里摊着 {{ratio:.2%}}。
    """
    r = fill("全年占比 `{{ratio:.2%}}`，比 3 月高。", {"ratio": 0.101058})
    assert r.filled == 0            # 代码块里的不代入（原样保留）
    assert r.errors, "漏给用户了还不报错 —— 界面会什么都不显示"
    assert "{{ratio:.2%}}" in r.errors[0]


def test_placeholder_inside_fenced_block_is_reported():
    r = fill("计算如下：\n\n```text\n{{ratio:.2%}}\n```\n以上。", {"ratio": 0.101058})
    assert r.filled == 0
    assert r.errors
    assert "{{ratio:.2%}}" in r.errors[0]


def test_malformed_placeholder_does_not_false_accuse():
    """★ 终审 I-4：少一个右括号的占位符，会把格式说明符里的数字
    **误报**成"模型自己写的数字"。

    `{{ratio:.2%}` 里那个 `2` 是格式说明符的一部分，模型从没写过它。
    而本项目自己立的规矩是「宁可漏不可误报」—— 这是反着来的，
    而且会变成用户看到的一句凭空指控。
    """
    r = fill("占比 {{ratio:.2%}", {"ratio": 0.101058})
    assert r.text == "占比 {{ratio:.2%}"          # 不匹配就原样保留（对）
    assert r.bare_numbers == [], f"凭空指控：{r.bare_numbers}"
