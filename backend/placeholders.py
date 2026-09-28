"""占位符求值 —— 把结论里的 {{变量}} 换成代码算出的值。

**为什么需要这个模块？**

现行的 backend/audit.py 是**数值级**核验：把结论里的数字抠出来，
去语料库查"这个值出现过没有"。它答不了「这个数是哪个变量的值」。

后果（实测复现）：语料里有 3 月占比 9.7%、9 月占比真值 10.11%，
模型把 9 月写成 9.7% —— 核验器查到 9.7 存在，亮绿条「全部可溯源」。
**虚假的安全感，比没有信号更糟。**

事后从散文里恢复不出"这个数从哪来"—— 那句话里根本没这个信息。
所以唯一的出路是让模型**在写的时候就声明**：不写数字，写 {{变量名}}。

详见 docs/superpowers/specs/2026-09-28-variable-provenance-design.md
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.audit import NUMBER_RE

# 占位符：{{名字}} 或 {{名字:格式}}
PLACEHOLDER = re.compile(r"\{\{([^}:]+)(?::([^}]+))?\}\}")

# 合法的变量名（用于区分"变量名"和"表达式"）
IDENTIFIER = re.compile(r"^[A-Za-z_]\w*$")

# 代入失败的正文占位。**绝不能把 {{xxx}} 原样漏给用户。**
FAILED_NOTICE = "（取值失败）"


@dataclass
class FillResult:
    """代入结果。"""

    text: str                              # 给用户看的文本
    filled: int = 0                        # 成功代入几个
    variables: list[str] = field(default_factory=list)    # 变量名（有语义标签）
    expressions: list[str] = field(default_factory=list)  # 表达式（降级项）
    errors: list[str] = field(default_factory=list)       # 求值失败
    bare_numbers: list[str] = field(default_factory=list) # 模型自己写的数字

    @property
    def compliant(self) -> bool:
        """没有任何违规：没裸数字、没求值失败。"""
        return not self.bare_numbers and not self.errors


def fill(answer: str, namespace: dict) -> FillResult:
    """把结论里的占位符求值代入。

    namespace 传 ctx.tool_ctx.sandbox.globals —— 沙箱自己的命名空间，
    里面已带过滤过的 __builtins__。**不新造命名空间**。
    """
    result = FillResult(text="")

    def sub(m: re.Match) -> str:
        name, spec = m.group(1).strip(), m.group(2)
        try:
            val = eval(name, namespace)  # noqa: S307 —— 命名空间就是沙箱那个
            rendered = format(val, spec) if spec else str(val)
        except Exception as exc:
            result.errors.append(f"{m.group(0)} → {type(exc).__name__}: {exc}")
            return FAILED_NOTICE
        result.filled += 1
        (result.variables if IDENTIFIER.match(name) else result.expressions).append(name)
        return rendered

    result.text = PLACEHOLDER.sub(sub, answer)
    return result
