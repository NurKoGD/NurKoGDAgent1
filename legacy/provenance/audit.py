"""数字来源核验 —— 判断结论里的数字，是不是真的算出来的。

**为什么需要这个模块？**

这是本项目的核心主张。大模型最本质的缺陷不是"不会写代码"，
是**"会编数字"** —— 它能写出正确的代码、代码也算对了、结果就打印在它的上下文里，
但它在总结成人话时，会**重新生成**一遍数字，而不去照抄。

实测抓到过两次（都在开发过程中）：
    · 代码算出总额 23,476.5 → 结论写「约 24,477 元」
    · 代码算出占比 10.1%    → 结论写「约 10.6%」

而且这种错误**用户几乎发现不了** —— 24,477 看起来完全合理。

**这个模块做什么？**

把结论里的每个数字抠出来，去 Agent 自己的执行记录里找出处：
    · 找得到 → 是算出来的，可复现
    · 找不到 → 是模型自己推的，建议复核

**它不判断对错，只标注来源。** 这个区分很重要：
推算出 1/1000 = 0.1% 可能正好是对的，但你无从判断；
它要做的是让你**知道哪些需要你复核**，而不是替你做判断。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# 匹配数字：可带千分位逗号、可带小数部分
#
# ⚠️ 公开（不带下划线）：placeholders.py 要用同一个正则找"模型自己写的数字"。
#    两边各写一份的话早晚会漂移成一个匹配千分位、一个不匹配 ——
#    而这正是本项目反复强调的那类静默不一致。
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")

# 相对误差容忍度。
# 为什么需要：模型可能把 5599.87 写成 "约 5600"，
# 这不是编造，是取整。不放容忍度会有大量误报。
_TOLERANCE = 0.005

# 小整数阈值。
# 为什么单独处理："商品共 9 种" 里的 9 通常是数出来的，不是算出来的；
# 全标红会淹没真正有价值的信号（比如那个 10.6%）。
_MINOR_THRESHOLD = 100


def _extract(text: str) -> list[tuple[float, int]]:
    """抠出文本里所有数字，返回 (数值, 小数位数) 列表。

    为什么要记小数位数？—— 见 `_matches` 里的对齐比较。
    """
    out: list[tuple[float, int]] = []
    for m in NUMBER_RE.finditer(text):
        raw = m.group().replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        out.append((val, decimals))
    return out


def _normalize(val: float, decimals: int) -> str:
    """归一化成可比较的字符串（去掉 5600.0 这种尾巴）。"""
    if decimals == 0 and val == int(val):
        return str(int(val))
    return f"{round(val, decimals):.{decimals}f}"


def _matches(answer_val: float, answer_dec: int, corpus: list[tuple[float, int]]) -> bool:
    """结论里的这个数字，能在语料里找到出处吗？

    两种匹配方式，任一成立就算找到：
      ① 按结论自身的小数位对齐后相等
         —— 解决 "输出 3866.666… 而结论写 3866.67" 这种四舍五入
      ② 相对误差小于 0.5%
         —— 兜住轻微取整
    """
    for corpus_val, _ in corpus:
        if _normalize(answer_val, answer_dec) == _normalize(corpus_val, answer_dec):
            return True
        if abs(answer_val - corpus_val) / max(abs(corpus_val), 1.0) < _TOLERANCE:
            return True
    return False


def _classify(num_str: str) -> str:
    """给未溯源的数字分级。

    major —— 含小数，或绝对值 > 100：通常来自具体计算，编造风险高
    minor —— 绝对值 ≤ 100 的整数：可能是计数/序号，模型从上下文即可得知
    """
    val = float(num_str)
    if "." in num_str or abs(val) > _MINOR_THRESHOLD:
        return "major"
    return "minor"


@dataclass
class AuditResult:
    """核验结果。"""

    unverified: list[str]        # 没出处的数字 —— 需要用户留意
    unverified_minor: list[str]  # 没出处的小整数 —— 通常无妨
    verified_count: int          # 找到出处的数字有几个

    @property
    def has_numbers(self) -> bool:
        """结论里到底有没有数字可核验。

        用途：一个数字都没有的结论（"数据看起来很干净"），
        不该显示"全部已核验" —— 那没有意义。
        """
        return bool(self.verified_count or self.unverified or self.unverified_minor)


def audit_detailed(answer: str, corpus_parts: list[str]) -> AuditResult:
    """核验结论里的数字（完整版）。

    参数：
        answer       —— 模型的结论
        corpus_parts —— "已知信息"的各个片段：所有代码执行输出 +
                        拼进提示词的数据集信息（行数、列名等）

    注意：这里传的是**完整输出**，不是发给模型的那份截断版。
    否则"数字真算过、只是被截断没显示"会被误判成编造 —— 这是实测踩过的坑。
    """
    corpus: list[tuple[float, int]] = []
    for part in corpus_parts:
        corpus.extend(_extract(part))

    major: list[str] = []
    minor: list[str] = []
    verified = 0

    for val, dec in _extract(answer):
        if _matches(val, dec, corpus):
            verified += 1
            continue
        s = _normalize(val, dec)
        (major if _classify(s) == "major" else minor).append(s)

    return AuditResult(unverified=major, unverified_minor=minor, verified_count=verified)


def audit(answer: str, corpus_parts: list[str]) -> tuple[list[str], list[str]]:
    """简化版：只要 (有问题的, 可忽略的) 两组数字。"""
    r = audit_detailed(answer, corpus_parts)
    return r.unverified, r.unverified_minor
