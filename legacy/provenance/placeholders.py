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

from legacy.provenance.audit import NUMBER_RE

# 占位符：{{名字}} 或 {{名字:格式}}
#
# ⚠️ 名字必须以**非空白字符**开头（`[^\s}:]`），否则 `{{ }}` 这种空名也会匹配 ——
#    而它既不是合法语法，又会在求值时变成一句"（取值失败）"糊在正文里。
#    不成对/空的花括号**原样保留**，不报错也不误报违规。
#    （计划里给的 `[^}:]+` 会匹配空名，是计划缺陷；此处按行为要求收紧。）
PLACEHOLDER = re.compile(r"\{\{\s*([^\s}:][^}:]*)\s*(?::([^}]+))?\}\}")

# 查裸数字时用的掩蔽 —— **比 PLACEHOLDER 宽松**，故意如此。
#
# 为什么不能直接用 PLACEHOLDER 清空：像 `{{ratio:.2%}`（少一个右括号）
# 这种畸形占位符**匹配不上** PLACEHOLDER，于是它格式说明符里的 `2`
# 会被当成"模型自己写的数字"—— 一句凭空指控。
# 本项目自己立的规矩是「宁可漏不可误报」，所以扫描这边宁可多遮一点。
#
# 只用于扫描，**不影响代入**（代入仍然只认严格的 PLACEHOLDER）。
SCAN_MASK = re.compile(r"\{\{[^}\n]*\}?")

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


# Markdown 代码块：围栏式 ```...``` 和行内 `...`
# ⚠️ 围栏式必须先匹配 —— 否则行内规则会把 ``` 拆坏
FENCED_CODE = re.compile(r"```[\s\S]*?```")
INLINE_CODE = re.compile(r"`[^`\n]+`")


def _split_code(text: str) -> tuple[str, dict[str, str]]:
    """把代码块摘出来换成哨兵，返回 (剩下的文本, {哨兵: 原文})。

    **为什么必须摘掉 —— 两个后果，第二个更要命：**
      ① 误改：代码块里的 {{x}} 会被代入，显示出来的代码是错的
      ② 误判：代码里的 3、1.15 会被裸数字检查判成违规 → 触发重试
         → 模型改无可改（代码里就是要有 3）→ 假重试死循环烧钱

    ⚠️ 哨兵用私用区字符、**不含数字** —— 含数字的话会被裸数字检查
       当成"模型自己写的数字"。
    """
    blocks: dict[str, str] = {}

    def stash(m: re.Match) -> str:
        key = chr(0xE000 + len(blocks))    # 私用区，一定不含 \d
        blocks[key] = m.group(0)
        return key

    text = FENCED_CODE.sub(stash, text)
    text = INLINE_CODE.sub(stash, text)
    return text, blocks


def _restore_code(text: str, blocks: dict[str, str]) -> str:
    """把哨兵换回原始代码块。"""
    for key, raw in blocks.items():
        text = text.replace(key, raw)
    return text


def fill(answer: str, namespace: dict) -> FillResult:
    """把结论里的占位符求值代入。

    namespace 传 ctx.tool_ctx.sandbox.globals —— 沙箱自己的命名空间，
    里面已带过滤过的 __builtins__。**不新造命名空间**。
    """
    result = FillResult(text="")
    text, blocks = _split_code(answer)

    # ── ① 先查裸数字 ──────────────────────────────────
    #
    # ⚠️ 必须"把所有占位符清空之后再查"，且必须在代入之前。
    #    顺序写反会静默误判，两个方向各有一个坑：
    #
    #    放在【代入之前、但不清空占位符】：
    #        {{ratio:.2%}} 的格式说明符里有 2  → 被当成裸数字
    #        {{total:,.0f}} 里有 0            → 同上
    #
    #    放在【代入之后】：
    #        代进去的值 2374.5 本身含数字      → 被当成"模型自己写的"
    #        → 正常结论被判违规
    #
    #    只有"清空后查"两种坑都绕开。
    #    用 SCAN_MASK（比 PLACEHOLDER 宽松）而不是 PLACEHOLDER ——
    #    畸形占位符匹配不上严格正则，它格式说明符里的数字会被误判。
    result.bare_numbers = NUMBER_RE.findall(SCAN_MASK.sub("", text))

    # ── ② 再代入 ──────────────────────────────────────
    #
    # ⚠️ eval 的注入陷阱（实跑演示脚本时暴露的）：
    #    namespace 里没有 __builtins__ 时，CPython 会**往那个字典里塞全套内置函数**
    #    —— 含 open / __import__ / eval / exec，而这些本来是被沙箱白名单挡在外面的。
    #    也就是说 fill() 会**污染调用方传进来的字典**。
    #
    #    生产路径暂时安全（sandbox.globals 自带过滤过的 __builtins__，不会被覆盖），
    #    但那个契约是隐式的：传个裸 dict 就等于把全套内置函数交出去。
    #
    #    所以：复制一份再 eval，且缺 __builtins__ 时补**空**的 ——
    #    绝不让 Python 替我们注入。
    scope = dict(namespace)
    scope.setdefault("__builtins__", {})

    def sub(m: re.Match) -> str:
        name, spec = m.group(1).strip(), m.group(2)
        try:
            val = eval(name, scope)  # noqa: S307 —— 作用域是沙箱那个的副本
            rendered = format(val, spec) if spec else str(val)
        except Exception as exc:
            result.errors.append(f"{m.group(0)} → {type(exc).__name__}: {exc}")
            return FAILED_NOTICE
        result.filled += 1
        (result.variables if IDENTIFIER.match(name) else result.expressions).append(name)
        return rendered

    text = PLACEHOLDER.sub(sub, text)

    # ── ③ 代码块原样拼回 ───────────────────────────────
    result.text = _restore_code(text, blocks)

    # ── ④ 代码块里的占位符要报出来 ─────────────────────
    #
    # 代码块**不能代入**（要原样保留，否则显示出来的代码是错的），
    # 但也**不能让 {{}} 静默漏给用户** —— 那违反 Global Constraint 4。
    #
    # ⚠️ 不报的话后果更糟：正文里摊着 {{ratio:.2%}}，而 errors 是空的、
    #    bare_numbers 也是空的 → 三态判定看到两个列表都空 → **界面什么都不显示**。
    #    用户就那么看着一行插值语法，系统一句话都不说。
    for raw in blocks.values():
        for m in PLACEHOLDER.finditer(raw):
            result.errors.append(f"{m.group(0)} 在代码块里，未代入")

    return result
