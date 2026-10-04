"""数字来源核验的测试。

这里每个用例都对应一个**实际踩过的坑**，不是凭空构造的。
"""
from legacy.provenance.audit import audit


def test_numbers_from_output_are_verified():
    """数字能在执行输出里找到 → 不该被标出来。"""
    obs = ["月份 金额\n1 3200\n2 2800\n3 5600", "全年总额 23476.5"]
    major, minor = audit("3 月销售额最高，5600 元。全年总额 23476.5 元。", obs)
    assert major == []
    assert minor == []


def test_fabricated_large_number_is_flagged():
    """凭空冒出来的大数字 → 标为 major。

    对应实测：代码算出 23476.5，模型写「约 24,477 元」。
    """
    obs = ["1月 3200 | 2月 2800 | 3月 5600"]
    major, _ = audit("第二季度表现最好，总额约 18000 元。", obs)
    assert "18000" in major


def test_fabricated_percentage_is_flagged():
    """凭空算出来的百分比 → 标为 major。

    对应实测：代码算出占比 10.1%，模型写「约 10.6%」。
    """
    obs = ["9月 2374.5", "全年 23476.5"]
    major, _ = audit("9 月占全年总额约 10.6%。", obs)
    assert "10.6" in major


def test_rounding_is_not_flagged():
    """四舍五入**不算**编造 —— 否则误报太多。

    输出 3866.666…，结论写 3866.67，这是正常的表述。
    """
    major, minor = audit("平均金额约为 3866.67 元。", ["3866.666666666667"])
    assert major == [] and minor == []


def test_thousands_separator_is_not_flagged():
    """千分位只是写法不同，不是不同的数。"""
    major, _ = audit("总额为 1,160,000 元。", ["1160000"])
    assert major == []


def test_slight_rounding_is_not_flagged():
    """输出 5599.87，结论写「约 5600」—— 是取整不是编造。"""
    major, _ = audit("约为 5600 元。", ["5599.87"])
    assert major == []


def test_small_integers_go_to_minor():
    """小整数可能是计数，不该混进 major 淹没真正的信号。"""
    _, minor = audit("商品共 9 种。", ["可乐 可乐 薯片"])
    assert "9" in minor
    major, _ = audit("商品共 9 种。", ["可乐 可乐 薯片"])
    assert major == []


def test_corpus_can_include_schema():
    """拼进提示词的 schema 也算"已知信息"。

    不把它算进去的话，"共 1000 行"每次都会被误报 ——
    因为行数是**我们自己告诉模型的**，不是它编的。
    """
    schema = "行数：1000，列数：8"
    major, minor = audit("这份数据共 1000 行、8 列。", [schema])
    assert major == [] and minor == []


def test_multiple_sources_are_all_searched():
    """语料是多个片段拼起来的，任意一段里找到都算。"""
    obs = ["第一段：什么都没说", "第二段：答案是 42.5"]
    major, _ = audit("结果是 42.5。", obs)
    assert major == []


def test_empty_answer():
    major, minor = audit("", ["123"])
    assert major == [] and minor == []


def test_no_numbers_in_answer():
    major, minor = audit("数据看起来很干净。", ["123"])
    assert major == [] and minor == []


def test_returns_readable_strings_not_raw_floats():
    """返回值要能直接显示给用户看（不能是 18000.0 这种）。"""
    major, _ = audit("约 18000 元。", ["1"])
    assert major == ["18000"]
    assert all(isinstance(s, str) for s in major)
