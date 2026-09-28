# 变量级数字溯源（第一步）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让模型的结论**不写阿拉伯数字**，改写 `{{变量名}}`，由程序从沙箱变量取值代入 —— 使结论里的每个数字都是代码产生的。

**Architecture:** 新增 `backend/placeholders.py`（纯函数模块，与 `audit.py` 对称）负责"剥代码块 → 查裸数字 → 求值代入 → 拼回"。`agent.py` 的统一结论出口 `_answer_event()` 调用它，并把结果写进 `AnswerEvent` 的新字段。**老核验的作用域收窄到只查裸数字**（代入来的数字定义上就有出处，不查）。本步**不加重试** —— 不合格就退回老核验条。

**Tech Stack:** Python 3.11 · Pydantic v2 · pytest · React 19 + TypeScript · Node 内置测试运行器

**Spec:** `docs/superpowers/specs/2026-09-28-variable-provenance-design.md`

> ⚠️ **本计划只覆盖 spec 的第一步。** 第二步（重试循环）的判据要等本步的实测数据，届时另写计划。

## Global Constraints

以下每一条都是**逐字**要求，所有任务隐含遵守：

| # | 约束 |
|---|---|
| 1 | **占位符语法**：`\{\{([^}:]+)(?::([^}]+))?\}\}` —— 名字、可选冒号 + 格式说明符 |
| 2 | **严格规则**：结论里**凡阿拉伯数字**都必须走占位符（月份写成"九月"、年份走 `{{year}}`）|
| 3 | **代码块必须原样**：` ```...``` ` 和 `` `...` `` 先摘出、处理完拼回，一个字符不改 |
| 4 | **代入失败处正文显示** `（取值失败）`（全角括号）—— 绝不能让 `{{xxx}}` 漏给用户 |
| 5 | **绿条文案逐字**：`结论正文中 N 个数字均由代码变量代入（模型未直接书写数字）` |
| 6 | **禁止措辞**：不得出现「正确」「可信」「验证通过」「安全」 |
| 7 | **盾牌图标必须拿掉**（`ShieldCheck`）—— 它暗示"认证通过"，是过度承诺 |
| 8 | **老核验只查裸数字**：`audit_detailed(" ".join(bare_numbers), corpus)` |
| 9 | **本步不做重试**：不合格 → 走降级态，退回老核验条 |
| 10 | **`eval` 用 `ctx.tool_ctx.sandbox.globals`** —— 不新造命名空间、不新造 builtins |
| 11 | 注释、文案、提交信息**用中文**（与现有代码库一致）|
| 12 | 后端命令一律 `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe ...` |
| 13 | 现有 **123 个测试**（后端 93 + 前端 30）必须保持全绿 |

## Review Focus

spec 暗示、但**没有哪个任务的测试天然覆盖**的五类输入 —— 按最可能咬人的顺序：

| # | 输入 / 条件 | 一个合理的人会期望的行为 | 由哪个任务钉住 |
|---|---|---|---|
| **1** ★ | **代入进去的值本身含数字**（`{{ratio:.2%}}` → `10.11%`）| 不该被算成"模型自己写的数字"。**若裸数字检查写在代入之后，正常结论会被判违规** | Task 1 Step 4 |
| **2** ★ | **占位符的格式说明符含数字**（`.1f`、`.2%`、`,.0f`）| 同上。**若裸数字检查写在代入之前，格式说明符里的数字会被误判** | Task 1 Step 4 |
| **3** | 代码块里恰好有 `{{变量}}`，且**该变量真实存在** | 代码块必须原样 —— 不能因为"变量恰好存在"就代入进去 | Task 1 Step 6 |
| **4** | 结论里有**不成对的 `{`**、`{{ }}`（空名）、或裸的 `}}` | 不匹配就原样保留，**不能崩**，也不能误报违规 | Task 1 Step 8 |
| **5** | 代入结果**不是数字**（`format(True)` → `"True"`、值是字符串或 None）| 照常代入，不该崩；不该被当成裸数字 | Task 1 Step 7 |

> **第 1、2 条是写这份计划时才发现的对偶陷阱** —— 顺序反过来会静默误判正常结论。
> 唯一正确做法：**把所有占位符清空之后再查裸数字**（两种顺序的坑都绕开）。

---

## 文件结构

| 文件 | 动作 | 职责 |
|---|---|---|
| `backend/placeholders.py` | **新建** | 剥代码块 · 查裸数字 · 求值代入 · 拼回 |
| `backend/tests/test_placeholders.py` | **新建** | 上者的纯函数单测（零 API）|
| `backend/audit.py` | 改 2 行 | `_NUMBER_RE` → 公开 `NUMBER_RE`（两模块共用一份正则，避免漂移）|
| `backend/events.py` | 改 | `AnswerEvent` 加 4 个字段 |
| `backend/tests/test_events.py` | 改 | 新字段的默认值 + 序列化 |
| `backend/agent.py` | 改 | 提示词加规矩 · `FORCE_ANSWER_PROMPT` 补句 · `_answer_event` 接线 |
| `backend/tests/test_agent.py` | 改 | 接线测试（含"两条路径都代入"）★ |
| `backend/cli.py` | 改 | 三种状态的打印 |
| `frontend/src/lib/turns.ts` | **新建** | 从 `useAnalysis.ts` 抽出的**纯函数**（`AgentEvent`/`Turn`/`deriveTurns`）—— 抽出来才能测 |
| `frontend/src/lib/turns.test.mjs` | **新建** | 上者的测试 |
| `frontend/src/hooks/useAnalysis.ts` | 改 | 改为从 `turns.ts` import，自己只管 React 状态 |
| `frontend/src/components/ChatPanel.tsx` | 改 | 三态显示 + 新文案 |
| `frontend/scripts/style-guards.test.mjs` | 改 | 加一条"三态接线"守卫 |
| `evals/demo_provenance.py` | 改 | 加第二幕（变量级溯源）|

---

### Task 1: `placeholders.py` —— 剥代码块 / 查裸数字 / 求值代入

**Files:**
- Create: `backend/placeholders.py`
- Create: `backend/tests/test_placeholders.py`
- Modify: `backend/audit.py:31`（`_NUMBER_RE` 改名 `NUMBER_RE`）

**Interfaces:**
- Consumes: `backend.audit.NUMBER_RE`（本任务把它公开）
- Produces:
  - `FillResult`（dataclass）：`text: str` · `filled: int` · `variables: list[str]` · `expressions: list[str]` · `errors: list[str]` · `bare_numbers: list[str]` · `compliant: bool`（property）
  - `fill(answer: str, namespace: dict) -> FillResult`
  - 常量 `FAILED_NOTICE = "（取值失败）"`

> **本任务不实现 `violation_report()`** —— 那是第二步（重试）用的，现在写了就是没人调的死代码。

---

- [ ] **Step 1: 把 `_NUMBER_RE` 改成公开的 `NUMBER_RE`**

`backend/audit.py` 第 31 行：

```python
# 匹配数字：可带千分位逗号、可带小数部分
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
```

同时把文件里**唯一**一处引用改掉：`_extract()` 里的 `for m in _NUMBER_RE.finditer(text):` → `for m in NUMBER_RE.finditer(text):`。

> **为什么要公开**：`placeholders.py` 要用同一个正则找裸数字。两份各写一份，
> 早晚会漂移成一个匹配千分位、一个不匹配 —— 而这正是本项目反复强调的那类静默不一致。

- [ ] **Step 2: 跑一遍审计测试，确认改名没改坏**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_audit.py -q`

Expected: 全部通过（数量与本步之前一致）

- [ ] **Step 3: 写失败的测试 —— 代入与格式化**

创建 `backend/tests/test_placeholders.py`：

```python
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
```

- [ ] **Step 4: 跑测试确认失败，然后写最小的 `placeholders.py` 让它们过**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_placeholders.py -q`

Expected: FAIL —— `ModuleNotFoundError: No module named 'backend.placeholders'`

创建 `backend/placeholders.py`：

```python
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
    text = answer

    # ⚠️ 顺序是错的陷阱所在，见下面 ① 的注释

    def sub(m: re.Match) -> str:
        name, spec = m.group(1).strip(), m.group(2)
        try:
            val = eval(name, namespace)  # noqa: S307 —— 命名空间就是沙箱那个
            return format(val, spec) if spec else str(val)
        except Exception as exc:
            result.errors.append(f"{m.group(0)} → {type(exc).__name__}: {exc}")
            return FAILED_NOTICE

    text = PLACEHOLDER.sub(sub, text)
    result.text = text
    return result
```

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_placeholders.py -q`

Expected: 3 passed

- [ ] **Step 5: 提交**

```bash
git add backend/audit.py backend/placeholders.py backend/tests/test_placeholders.py
git commit -m "feat(backend): placeholders 模块骨架 —— 占位符求值代入"
```

---

- [ ] **Step 6: 写失败的测试 —— 代码块必须原样（Review Focus 3）**

追加到 `backend/tests/test_placeholders.py`：

```python
def test_code_block_untouched():
    """代码块里的 {{...}} 不能被代入 —— 显示出来的代码必须是原样。"""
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
```

- [ ] **Step 7: 跑测试确认失败**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_placeholders.py -q`

Expected: FAIL —— 两个测试都报 `assert '{{n}}' in '...'`，因为代码块里的占位符被代入了

- [ ] **Step 8: 实现代码块剥离 + 裸数字检查**

在 `backend/placeholders.py` 里加入（放在 `fill` 上方）：

```python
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
       当成"模型自己写的数字"（本项目实测踩过这类坑）。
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
```

然后把 `fill()` 改成：

```python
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
    result.bare_numbers = NUMBER_RE.findall(PLACEHOLDER.sub("", text))

    # ── ② 再代入 ──────────────────────────────────────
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

    text = PLACEHOLDER.sub(sub, text)

    # ── ③ 代码块原样拼回 ───────────────────────────────
    result.text = _restore_code(text, blocks)
    return result
```

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_placeholders.py -q`

Expected: 5 passed

- [ ] **Step 9: 提交**

```bash
git add backend/placeholders.py backend/tests/test_placeholders.py
git commit -m "feat(backend): 代码块剥离 —— 防误改 + 防假重试死循环"
```

---

- [ ] **Step 10: 写失败的测试 —— 裸数字、失败占位、边界（Review Focus 1/2/4/5）**

追加到 `backend/tests/test_placeholders.py`：

```python
def test_substituted_value_is_not_a_bare_number():
    """★ Review Focus 1：代进去的值含数字，不能被当成裸数字。"""
    ns = {"ratio": 0.101058, "total": 23476.5}
    r = fill("占比 {{ratio:.2%}}，总额 {{total:,.1f}}", ns)
    assert r.filled == 2
    assert r.bare_numbers == []          # ← 顺序写反的话这里会是 ['10.11', '23,476.5']


def test_format_spec_digits_are_not_bare_numbers():
    """★ Review Focus 2：格式说明符里的数字不能算裸数字。"""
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
    """★ Review Focus 5：值不是数字也要能代，不该崩。"""
    r = fill("结果 {{flag}} 和 {{name}}", {"flag": True, "name": "九月"})
    assert r.text == "结果 True 和 九月"
    assert r.filled == 2
    assert r.bare_numbers == []


def test_unmatched_braces_left_alone():
    """★ Review Focus 4：不成对的花括号不该崩、也不该误报。"""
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
```

- [ ] **Step 11: 跑测试确认失败**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_placeholders.py -q`

Expected: 大部分通过，**但 `test_substituted_value_is_not_a_bare_number` 会 FAIL** ——
说明 Step 8 的 `PLACEHOLDER.sub("", text)` 在"代入之前"执行这句是对的，
若实现时把它挪到了代入之后，这里就会红。

> 如果它**直接通过**了，说明顺序本来就对 —— 那就把这条测试留着当护栏，
> 并在 Step 12 里跑一次"故意调换顺序"的验证，确认这条测试真的抓得住。

- [ ] **Step 12: 验证这条护栏真的有效（调换顺序，看它变红）**

临时把 `fill()` 里那两行调换（先代入、再查裸数字），跑一次：

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_placeholders.py::test_substituted_value_is_not_a_bare_number -q`

Expected: **FAIL**（`bare_numbers` 里出现了 `['10.11', '23,476.5']`）

确认后**改回来**，再跑一次全绿。

> **这一步不能省。** 一条从没红过的测试证明不了任何事。

- [ ] **Step 13: 跑全部后端测试，确认没碰坏别的**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests -q`

Expected: 93 + 15 = **108 passed**

- [ ] **Step 14: 提交**

```bash
git add backend/placeholders.py backend/tests/test_placeholders.py
git commit -m "test(backend): placeholders 全覆盖 —— 含两个顺序陷阱的护栏

裸数字检查无论放在代入前还是代入后都会误判：
· 代入前：格式说明符 .1f/.2% 里的数字被当成裸数字
· 代入后：代进去的值本身含数字，正常结论被判违规
唯一正确做法是把所有占位符清空后再查。
Step 12 用「故意调换顺序看它变红」验证了这条护栏真的有效。"
```

---

### Task 2: `AnswerEvent` 加 4 个字段

**Files:**
- Modify: `backend/events.py:146-183`（`AnswerEvent`）
- Test: `backend/tests/test_events.py`

**Interfaces:**
- Consumes: 无
- Produces: `AnswerEvent.substituted_count: int = 0` · `AnswerEvent.placeholder_errors: list[str] = []` · `AnswerEvent.bare_numbers: list[str] = []` · `AnswerEvent.revisions: int = 0`

- [ ] **Step 1: 写失败的测试**

追加到 `backend/tests/test_events.py`：

```python
def test_answer_event_substitution_defaults():
    """老数据（数据库里存的）没有这些字段，默认值必须让它安全退化。"""
    e = AnswerEvent(seq=1, session_id="s", text="你好")
    assert e.substituted_count == 0
    assert e.placeholder_errors == []
    assert e.bare_numbers == []
    assert e.revisions == 0


def test_answer_event_substitution_roundtrip():
    e = AnswerEvent(
        seq=1,
        session_id="s",
        text="占比 10.11%",
        substituted_count=3,
        placeholder_errors=["{{june}} → NameError"],
        bare_numbers=["9.7"],
        revisions=0,
    )
    back = AnswerEvent.model_validate_json(e.model_dump_json())
    assert back.substituted_count == 3
    assert back.placeholder_errors == ["{{june}} → NameError"]
    assert back.bare_numbers == ["9.7"]
```

- [ ] **Step 2: 跑测试确认失败**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_events.py -q`

Expected: FAIL —— `TypeError: AnswerEvent.__init__() got an unexpected keyword argument 'substituted_count'`

- [ ] **Step 3: 加字段**

在 `backend/events.py` 的 `AnswerEvent` 里，`truncated` 之后追加：

```python
    # ── 变量代入（见 backend/placeholders.py）──────────────
    #
    # 为什么加字段、不加事件？
    #   因为约束是「一轮运行只产生一个终态事件」。
    #   要同时表达两件事时，加字段，不要加事件。

    # 成功由代码变量代入的数字有几个 —— 绿条的依据
    substituted_count: int = 0

    # 代入失败的占位符（变量不存在、格式说明符不合法）。
    # **不能静默吞掉** —— 正文里对应位置已显示「（取值失败）」。
    placeholder_errors: list[str] = Field(default_factory=list)

    # 模型自己直接写出来的阿拉伯数字（违反格式要求）。
    # 第一步只记录（用来量化），第二步用它触发重试。
    bare_numbers: list[str] = Field(default_factory=list)

    # 这份结论被要求重写了几次。第一步恒为 0 —— 字段先占位，
    # 免得第二步再改一次事件契约。
    revisions: int = 0
```

- [ ] **Step 4: 跑测试确认通过 + 全量回归**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests -q`

Expected: **110 passed**

- [ ] **Step 5: 提交**

```bash
git add backend/events.py backend/tests/test_events.py
git commit -m "feat(backend): AnswerEvent 加 4 个代入字段

加字段不加事件 —— 一轮运行只产生一个终态事件。
默认值让老会话（库里存量数据）安全退化成「完全没做代入」。"
```

---

### Task 3: 提示词契约

**Files:**
- Modify: `backend/agent.py:51`（`SYSTEM_PROMPT_TEMPLATE`）· `backend/agent.py:96`（`FORCE_ANSWER_PROMPT`）
- Test: `backend/tests/test_agent.py`

**Interfaces:**
- Consumes: 无
- Produces: `build_system_prompt(df)` 的返回值里**必定包含**占位符规矩（后续任务的模型行为依赖它）

- [ ] **Step 1: 写失败的测试**

追加到 `backend/tests/test_agent.py`：

```python
def test_system_prompt_requires_placeholders():
    """提示词必须带上占位符规矩 —— 否则模型会照旧直接写数字。"""
    df = pd.DataFrame({"月份": [1], "金额": [3200]})
    prompt = build_system_prompt(df)
    assert "{{变量名}}" in prompt
    assert "绝对不要自己写任何阿拉伯数字" in prompt
    assert "变量必须是你真的创建过的" in prompt


def test_force_answer_prompt_reminds_placeholders():
    """步数跑满被逼作答时也要记得用占位符，否则那条结论全是裸数字。"""
    from backend.agent import FORCE_ANSWER_PROMPT
    assert "{{" in FORCE_ANSWER_PROMPT
```

- [ ] **Step 2: 跑测试确认失败**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_agent.py -q -k placeholder`

Expected: FAIL —— `AssertionError`（提示词里没有这些字）

- [ ] **Step 3: 加提示词**

在 `backend/agent.py` 的 `SYSTEM_PROMPT_TEMPLATE` 字符串**末尾**追加（注意保留模板里已有的 `{schema}` 占位符，新增内容里的花括号要写成 `{{` `}}` 转义，或者把这段挪到 `.format()` 之后拼接 —— **推荐后者**，见 Step 4）：

在 `build_system_prompt()` 里改成拼接：

```python
PLACEHOLDER_RULES = """
【写结论时的硬性格式要求 —— 必须遵守】

1. 最终结论里绝对不要自己写任何阿拉伯数字。
   所有数字都必须写成 {{变量名}} 的形式，由程序从你算出的变量里取值填入。

   正确：九月卖得最好，销售额 {{sales_9m:.1f}} 元，占全年 {{ratio_9m:.2%}}。
   错误：九月卖得最好，销售额 2374.5 元，占全年约 9.7%。   ← 严禁

2. 所以写代码时，要先把准备引用的结果赋给有意义名字的变量。
   算完月度汇总就写 monthly = ...，不要只 print 完就丢。

3. 格式写法：{{变量名}} 或 {{变量名:格式}}，格式用 Python 语法：
       .1f → 一位小数     .2f → 两位小数
       .2% → 百分比两位    ,.0f → 千分位整数
   例：{{total:,.0f}} → 23,477

4. 占位符里可以写表达式，不只是变量名。
   例：{{len(df)}} → 1000    {{monthly.iloc[0]:.1f}} → 2374.5

5. 引用的变量必须是你真的创建过的。没创建过的变量会导致取值失败。

6. 确实不是算出来的数字（如"第一""三个"这类序数、量词），用中文写，
   不要写阿拉伯数字。
"""


def build_system_prompt(df: pd.DataFrame) -> str:
    lines = [f"行数：{len(df)}，列数：{len(df.columns)}", "", "列："]
    for col in df.columns:
        lines.append(f"  - {col} ({df[col].dtype})")
    lines += ["", "前 3 行样本：", df.head(3).to_string()]
    # 用拼接而不是塞进模板 —— 这段里有大量 {{ }}，
    # 塞进 str.format 模板会要求把每一个都转义成 {{{{ }}}}，极易写错。
    return SYSTEM_PROMPT_TEMPLATE.format(schema="\n".join(lines)) + "\n" + PLACEHOLDER_RULES
```

`backend/agent.py:96` 的 `FORCE_ANSWER_PROMPT` 改成（**只加最后一句，前四句一字不动**）：

```python
FORCE_ANSWER_PROMPT = (
    "步数已用完。请立即用你已经掌握的信息给出结论，"
    "不要再调用工具，也不要再补充新的分析。"
    "如果信息不足以完整回答，就说明你已经确认了什么、还有什么没查。"
    "⚠️ 结论里所有数字仍必须写成 {{变量名}} 形式，不要直接写阿拉伯数字。"
)
```

- [ ] **Step 4: 跑测试确认通过**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_agent.py -q`

Expected: 全部通过

- [ ] **Step 5: 提交**

```bash
git add backend/agent.py backend/tests/test_agent.py
git commit -m "feat(backend): 提示词要求结论用 {{变量}} 写数字

用字符串拼接而不是塞进 SYSTEM_PROMPT_TEMPLATE —— 这段有大量 {{ }}，
塞进 str.format 模板要把每个都转义成 {{{{ }}}}，极易写错。"
```

---

### Task 4: `_answer_event` 接线 + 老核验作用域收窄 ★

**Files:**
- Modify: `backend/agent.py:154-179`（`_answer_event`）· `backend/agent.py:1-20`（import）
- Test: `backend/tests/test_agent.py`

**Interfaces:**
- Consumes: `placeholders.fill(answer, namespace) -> FillResult`（Task 1）· `AnswerEvent` 的 4 个新字段（Task 2）· 提示词规矩（Task 3）
- Produces: 两条给结论的路径（`agent.py:257` 正常给、`agent.py:420` 步数跑满被逼给）产出的 `AnswerEvent` 都带代入结果

- [ ] **Step 1: 写失败的测试**

追加到 `backend/tests/test_agent.py`：

```python
def test_answer_substitutes_placeholders(ctx):
    """结论里的占位符要被代成沙箱变量的值。"""
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1", name="run_python",
            args={"code": "sales = 2374.5\nratio = 0.101058"})]),
        Reply(content="九月最好，销售额 {{sales:.1f}} 元，占全年 {{ratio:.2%}}。",
              tool_calls=[]),
    ])
    events = list(run_analysis("哪个月最好", llm, ctx))
    ans = events[-1]
    assert ans.type == "answer"
    assert ans.text == "九月最好，销售额 2374.5 元，占全年 10.11%。"
    assert ans.substituted_count == 2
    assert ans.bare_numbers == []


def test_substituted_numbers_are_not_audited(ctx):
    """★ 老核验只查裸数字 —— 代入来的数字即使没 print 过，也不该被误报。

    这里 ratio 只赋值、没有 print，语料库里没有 10.11。
    假如老核验还扫全文，它就会被误报成「未溯源」。
    """
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1", name="run_python",
            args={"code": "ratio = 0.101058"})]),
        Reply(content="占全年 {{ratio:.2%}}。", tool_calls=[]),
    ])
    ans = list(run_analysis("占比", llm, ctx))[-1]
    assert ans.unverified == []
    assert ans.verified_count == 0        # 代入的不计入老核验的"已验证"


def test_bare_number_still_audited(ctx):
    """模型自己写的数字仍然走老核验。"""
    llm = FakeLLM([Reply(content="总额约 99999 元。", tool_calls=[])])
    ans = list(run_analysis("总额", llm, ctx))[-1]
    assert ans.bare_numbers == ["99999"]
    assert ans.unverified == ["99999"]


def test_forced_answer_also_substituted(ctx):
    """★ 步数跑满被逼作答那条路径也必须走代入。

    两条路径都走 _answer_event() —— 这是当初把它抽出来的理由。
    """
    ctx.max_steps = 1
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1", name="run_python", args={"code": "x = 1"})]),
        # 被 FORCE_ANSWER_PROMPT 逼出来的结论
        Reply(content="结果是 {{x}}。", tool_calls=[]),
    ])
    events = list(run_analysis("随便问问", llm, ctx))
    ans = events[-1]
    assert ans.type == "answer"
    assert ans.truncated is True
    assert ans.text == "结果是 1。"
    assert ans.substituted_count == 1
```

- [ ] **Step 2: 跑测试确认失败**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_agent.py -q -k "substitut or audited"`

Expected: FAIL —— `ans.text` 仍是 `"九月最好，销售额 {{sales:.1f}} 元…"`（没代入）

- [ ] **Step 3: 接线**

`backend/agent.py` 顶部 import 区加：

```python
from backend.placeholders import fill
```

把 `_answer_event()` 改成：

```python
def _answer_event(
    ctx: RunContext,
    answer: str,
    corpus: list[str],
    *,
    truncated: bool = False,
) -> Event:
    """构造结论事件 —— 顺便做变量代入和数字核验。

    为什么单独抽出来？因为"给结论"现在有两个出口：
      ① 模型自己决定停          （正常路径，见主循环的空白①）
      ② 步数跑满后被逼着给一个   （见 run_analysis 末尾，truncated=True）

    两个出口**都必须带代入和核验**，抽出来才不会漏掉一个。
    详见 backend/audit.py 与 backend/placeholders.py —— 这是本项目的核心主张。
    """
    # ① 变量代入：结论里的 {{变量}} → 沙箱里的真实值
    filled = fill(answer, ctx.tool_ctx.sandbox.globals)

    # ② 数字核验：**只查裸数字**（模型自己写的那些）。
    #
    #    为什么收窄？代入来的数字定义上就有出处（就是某个变量的值），
    #    再拿去语料库找是多余的 —— 而且会误报：
    #    模型算了 best = 2374.5 但没 print，语料库里就没有它，
    #    老核验会把一个正确算出来的数字报成"未溯源"。
    check = audit_detailed(" ".join(filled.bare_numbers), corpus)

    return _make_event(
        AnswerEvent,
        ctx,
        text=filled.text,
        unverified=check.unverified,
        unverified_minor=check.unverified_minor,
        verified_count=check.verified_count,
        truncated=truncated,
        substituted_count=filled.filled,
        placeholder_errors=filled.errors,
        bare_numbers=filled.bare_numbers,
    )
```

- [ ] **Step 4: 跑测试确认通过 + 全量回归**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests -q`

Expected: **114 passed**

> ⚠️ 如果其他测试开始红，多半是它们断言了 `ans.text` 的原文。
> **不要为了让测试变绿去改断言** —— 先确认那条断言测的到底是什么。
> 测"结论文本"的可以更新；测"事件顺序/字段"的不该受影响。

- [ ] **Step 5: 提交**

```bash
git add backend/agent.py backend/tests/test_agent.py
git commit -m "feat(backend): _answer_event 接入变量代入，老核验收窄到只查裸数字

老核验原本扫全文。代入来的数字定义上就有出处（就是某个变量的值），
再拿去语料库找是多余的 —— 而且会误报：模型算了 best = 2374.5
但没 print，语料库里就没有它，一个正确算出来的数字会被报成「未溯源」。

收窄后：代入的不查，只查模型自己写的。两条路径都走 _answer_event，
所以正常给结论和步数跑满被逼作答都会带上代入。"
```

---

### Task 5: 命令行显示

**Files:**
- Modify: `backend/cli.py:79-102`（`AnswerEvent` 分支）

**Interfaces:**
- Consumes: `AnswerEvent` 的 4 个新字段（Task 2）
- Produces: 三种状态的终端输出，文案与前端一致

> 本任务**不加自动化测试** —— `cli.py` 目前没有任何测试（它是"事件流的第二个消费者"的演示）。
> 验证方式是**实际跑一次**（Step 2）。

- [ ] **Step 1: 改打印逻辑**

把 `backend/cli.py` 里 `elif isinstance(event, AnswerEvent):` 整个分支替换为：

```python
        elif isinstance(event, AnswerEvent):
            print(f"\n{icon} {event.text}")

            # 被步数上限截断的提示 —— 放在最前，
            # 因为"这份结论本身就不完整"比别的都更要紧。
            if event.truncated:
                print(
                    "\n   ⚠️  已达步数上限，以上是 Agent 用已掌握的信息"
                    "给出的结论，可能不完整。"
                )

            # ── 变量代入 ★ 本项目的核心主张 ──
            # 三种状态，和网页端 ChatPanel 的文案保持一致
            if event.placeholder_errors or event.bare_numbers:
                # 降级态：没完全走代入
                print("\n   ⚠️  这条结论未完全由代码代入")
                if event.bare_numbers:
                    print(
                        f"       · {len(event.bare_numbers)} 处数字由模型直接写出："
                        f"{'、'.join(event.bare_numbers)}"
                    )
                if event.placeholder_errors:
                    print(f"       · {len(event.placeholder_errors)} 个变量取值失败："
                          f"{'；'.join(event.placeholder_errors)}")
                # 老核验：只有在确有未溯源数字时才提
                if event.unverified:
                    print(f"\n       {len(event.unverified)} 个数字未经计算验证："
                          f"{'、'.join(event.unverified)}")
                    print("       这些数字没有出现在任何代码执行输出中，建议复核。")
                if event.unverified_minor:
                    print(f"       ℹ️  未溯源的小整数："
                          f"{'、'.join(event.unverified_minor)}（通常只是计数）")
            elif event.substituted_count:
                # 完全代入态
                print(
                    f"\n   ✅ 结论正文中 {event.substituted_count} 个数字"
                    f"均由代码变量代入（模型未直接书写数字）"
                )
```

- [ ] **Step 2: 实跑验证两种状态**

Run（**要花几分钱**，跑真 API）:
```
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m backend.cli data/sample_sales.csv "哪个月卖得最好？它占全年多少？"
```

Expected: 结论正文里的数字**已经是真实数值**（没有 `{{...}}` 残留），
下方打出 `✅ 结论正文中 N 个数字均由代码变量代入（模型未直接书写数字）`

> 如果打的是降级态 —— **正常**，模型偶尔会不听话。这正是第一步要量化的东西。
> 把这条输出记下来，Task 8 Step 2 要用。

- [ ] **Step 3: 提交**

```bash
git add backend/cli.py
git commit -m "feat(backend): 命令行显示变量代入的三种状态"
```

---

### Task 6: 前端显示（含 `turns.ts` 抽取）

**Files:**
- Create: `frontend/src/lib/turns.ts`（从 `useAnalysis.ts` 抽出的纯逻辑）
- Create: `frontend/src/lib/turns.test.mjs`
- Modify: `frontend/src/hooks/useAnalysis.ts`（改为 import）
- Modify: `frontend/src/components/ChatPanel.tsx:136-167`
- Modify: `frontend/scripts/style-guards.test.mjs`

**Interfaces:**
- Consumes: 后端 `AnswerEvent` 的 4 个新字段（Task 2）—— JSON 里是 `substituted_count` / `placeholder_errors` / `bare_numbers` / `revisions`
- Produces: `Turn` 上新增 `substitutedCount: number` · `placeholderErrors: string[]` · `bareNumbers: string[]`

> **为什么要抽 `turns.ts`**：`deriveTurns()` 是"事件流 → 轮次"的纯函数，
> 但现在埋在 `useAnalysis.ts` 里、且依赖 React，**测不了**。
> 字段映射（`unverified_minor` → `unverifiedMinor`）恰恰是最容易静默写错的地方。
> 抽成纯模块后 `node --test` 就能直接测，不用起浏览器。

- [ ] **Step 1: 写失败的测试**

创建 `frontend/src/lib/turns.test.mjs`：

```js
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { deriveTurns } from './turns.ts'

const answerEvent = (extra) => ({
  seq: 1, type: 'answer', text: '占比 10.11%', ...extra,
})

test('answer 事件上的代入字段映射到轮次', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: '哪个月最好' },
    answerEvent({ substituted_count: 3, bare_numbers: ['9.7'], placeholder_errors: ['{{x}} → NameError'] }),
  ])
  assert.equal(turns[0].substitutedCount, 3)
  assert.deepEqual(turns[0].bareNumbers, ['9.7'])
  assert.deepEqual(turns[0].placeholderErrors, ['{{x}} → NameError'])
})

test('老数据没有这些字段时退化成空，不崩', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: 'q' },
    answerEvent({}),
  ])
  assert.equal(turns[0].substitutedCount, 0)
  assert.deepEqual(turns[0].bareNumbers, [])
  assert.deepEqual(turns[0].placeholderErrors, [])
})
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd frontend && npm test`

Expected: FAIL —— 找不到 `./turns.ts`

- [ ] **Step 3: 抽出 `frontend/src/lib/turns.ts`**

把 `useAnalysis.ts` 里的 `AgentEvent`、`Turn`、`emptyTurn`、`TERMINAL`、`deriveTurns` **原样搬过去**（保留全部注释），并在 `AgentEvent` 里加：

```ts
  // ── 变量代入（只出现在 answer 事件上）──
  // 结论里的数字是不是由代码变量代入的。见 backend/placeholders.py
  substituted_count?: number
  placeholder_errors?: string[]
  bare_numbers?: string[]
  revisions?: number
```

`Turn` 里加：

```ts
  /** 由代码变量代入的数字有几个 —— 全部合格时显示绿条 */
  substitutedCount: number
  /** 代入失败的占位符 */
  placeholderErrors: string[]
  /** 模型自己直接写出来的阿拉伯数字 */
  bareNumbers: string[]
```

`emptyTurn()` 里加三个空默认值，`deriveTurns()` 的 `answer` 分支里加：

```ts
      cur.substitutedCount = e.substituted_count ?? 0
      cur.placeholderErrors = e.placeholder_errors ?? []
      cur.bareNumbers = e.bare_numbers ?? []
```

`turns.ts` 顶部**不加任何 React import** —— 这是它可测的前提。

- [ ] **Step 4: 改 `useAnalysis.ts` 用 import**

删掉搬走的那几段，改为：

```ts
import { deriveTurns, emptyTurn, TERMINAL, EVENT_TYPES } from '../lib/turns'
import type { AgentEvent, Turn } from '../lib/turns'

export type { AgentEvent, Turn }
```

（`EVENT_TYPES` 也要一起搬或留在原处 —— 它只被 `useAnalysis` 用，**留在原处即可**，别把它搬走。）

Run: `cd frontend && npm test`

Expected: 32 passed（原 30 + 2）

- [ ] **Step 5: 改 `ChatPanel.tsx` 的三态显示**

把 `frontend/src/components/ChatPanel.tsx` 第 136-167 行那段（从注释 `{/* ── 数字核验结果` 到 `) : null}`）整体替换为：

```tsx
            {/* ── 变量代入 ★ 本项目的核心主张 ──
                结论里的数字由代码变量代入，而不是模型自己写。
                见 backend/placeholders.py */}

            {/* 完全代入态 */}
            {turn.placeholderErrors.length === 0 &&
            turn.bareNumbers.length === 0 &&
            turn.substitutedCount > 0 ? (
              <div className="mt-3 flex items-center gap-1.5 border-t border-ok-line pt-2 text-xs text-ok">
                {/* ⚠️ 这里原本是 ShieldCheck（盾牌）—— 拿掉了。
                    盾牌暗示"认证通过"，而这条只断言"数字由代码变量代入"。 */}
                <Calculator size={13} aria-hidden />
                结论正文中 {turn.substitutedCount} 个数字均由代码变量代入（模型未直接书写数字）
              </div>
            ) : turn.placeholderErrors.length > 0 || turn.bareNumbers.length > 0 ? (
              /* 降级态：没完全走代入 */
              <div className="mt-3 border-t border-warn-line pt-2.5 text-xs">
                <div className="flex items-start gap-2">
                  <TriangleAlert size={14} className="mt-0.5 shrink-0 text-warn" aria-hidden />
                  <div className="min-w-0 text-warn-strong">
                    <p className="font-medium">这条结论未完全由代码代入</p>
                    {turn.bareNumbers.length > 0 && (
                      <p className="mt-0.5 leading-relaxed">
                        · {turn.bareNumbers.length} 处数字由模型直接写出：
                        <span className="font-mono">{turn.bareNumbers.join('、')}</span>
                      </p>
                    )}
                    {turn.placeholderErrors.length > 0 && (
                      <p className="mt-0.5 leading-relaxed">
                        · {turn.placeholderErrors.length} 个变量取值失败（见正文标注）
                      </p>
                    )}
                  </div>
                </div>

                {/* 老核验：⚠️ 只在确有未溯源数字时才出现。
                    否则会变成「⚠️ 未完全代入」+「✅ 都可溯源」自相矛盾。 */}
                {turn.unverified.length > 0 && (
                  <div className="mt-2 flex items-start gap-2 border-t border-warn-line pt-2">
                    <TriangleAlert size={14} className="mt-0.5 shrink-0 text-warn" aria-hidden />
                    <div className="min-w-0 text-warn-strong">
                      <p className="font-medium">
                        {turn.unverified.length} 个数字未经计算验证：
                        <span className="font-mono">{turn.unverified.join('、')}</span>
                      </p>
                      <p className="mt-0.5 leading-relaxed">
                        这些数字没有出现在任何代码执行输出中，可能由模型推算得出，建议复核。
                      </p>
                    </div>
                  </div>
                )}
              </div>
            ) : null}
```

把文件顶部的图标 import 改成：

```tsx
import { Calculator, TriangleAlert } from 'lucide-react'
```

（`ShieldCheck` 拿掉 —— 全文件搜一遍确认没有别处还在用。）

- [ ] **Step 6: 加前端守卫**

在 `frontend/scripts/style-guards.test.mjs` 末尾追加：

```js
test('ChatPanel 必须实现三种状态，且不能再用盾牌图标', () => {
  // ⚠️ 说实话：这测的是"接线还在不在"，不是"显示对不对"。
  //    实际显示只能靠眼睛看（ChatPanel 是 .tsx，node --test 跑不了 JSX）。
  //    写它是为了防"有人重构时把降级态删了，用户再也看不到警告"这种静默退化。
  const src = readFileSync(join(SRC, 'components/ChatPanel.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')

  assert.match(src, /substitutedCount > 0/, '完全代入态没了')
  assert.match(src, /placeholderErrors\.length > 0 \|\| turn\.bareNumbers\.length > 0/,
    '降级态没了')
  assert.match(src, /turn\.unverified\.length > 0/, '老核验条没了')
  // 盾牌图标暗示"认证通过"，是过度承诺 —— 必须不在
  assert.ok(!/ShieldCheck/.test(src), 'ShieldCheck 盾牌图标不能再用（那是过度承诺）')
})
```

- [ ] **Step 7: 跑前端全部检查**

Run:
```bash
cd frontend && npm test && npm run build && npm run check:colors
```

Expected: 全部通过（tests 33 passed）

- [ ] **Step 8: 提交**

```bash
git add frontend/src/lib/turns.ts frontend/src/lib/turns.test.mjs \
        frontend/src/hooks/useAnalysis.ts frontend/src/components/ChatPanel.tsx \
        frontend/scripts/style-guards.test.mjs
git commit -m "feat(frontend): 结论显示变量代入的三种状态

把 deriveTurns 从 useAnalysis.ts 抽到 lib/turns.ts —— 它是纯函数，
但原来埋在 React 里测不了，而字段映射（unverified_minor → unverifiedMinor
这类）恰恰最容易静默写错。抽出来 node --test 直接就能测。

盾牌图标（ShieldCheck）拿掉：它暗示「认证通过」，而这条只断言
「数字由代码变量代入」。改成计算器图标。

老核验条只在降级态、且确有未溯源数字时出现 —— 否则会变成
「⚠️ 未完全代入」+「✅ 都可溯源」自相矛盾。"
```

---

### Task 7: 演示脚本加第二幕

**Files:**
- Modify: `evals/demo_provenance.py`

**Interfaces:**
- Consumes: `placeholders.fill`（Task 1）
- Produces: 可演示的"第二幕"——答辩时证明新机制

> **为什么这是交付项而不是可选项**：**答辩时演示的东西必须是你主张的东西。**
> 演示旧机制、嘴上讲新机制，老师追问一句就穿帮。详见 spec §12.1。

- [ ] **Step 1: 加第二幕的场景与渲染**

在 `evals/demo_provenance.py` 里，`CASES` 之后追加：

```python
# ══════════════════════════════════════════════════════════════
# 第二幕：变量级溯源
#
# 第一幕证明"问题真实存在"（模型会编数字）。
# 第二幕证明"我们怎么根治"（数字由代码变量代入）。
# 先问题、后解法 —— 这个叙事比单演任何一幕都强。
# ══════════════════════════════════════════════════════════════

# (标题, 说明, 沙箱命名空间, 模型写的结论)
SUB_CASES: list[tuple[str, str, dict, str]] = [
    (
        "场景 5 · 数字由代码变量代入 ★",
        "模型不写数字，写 {{变量}}；代入后的数字全部来自代码",
        {"best_sales": 2374.5, "total": 23476.5, "best_ratio": 0.101058},
        "九月卖得最好，销售额 {{best_sales:.1f}} 元，"
        "占全年（{{total:,.1f}} 元）的 {{best_ratio:.2%}}。",
    ),
    (
        "场景 6 · 引用了不存在的变量（失效关闭）",
        "模型引用了没创建过的变量 —— 当场失败，而不是静默给出可疑数字",
        {"best_sales": 2374.5},
        "九月卖得最好，销售额 {{best_sales:.1f}} 元，占全年约 {{june_ratio:.2%}}。",
    ),
    (
        "场景 7 · 模型不听话，自己写了数字",
        "裸数字会被检出 —— 这是降级态，说明这条结论没走代入",
        {"best_sales": 2374.5},
        "九月卖得最好，销售额 2374.5 元，占全年约 9.7%。",
    ),
]


def render_substitution(title: str, desc: str, ns: dict, answer: str) -> None:
    """跑一个第二幕场景。格式和网页上那条状态条一致。"""
    result = fill(answer, ns)

    print("=" * 70)
    print(f"▸ {title}")
    print(f"  {desc}")
    print("-" * 70)
    print("  沙箱里的变量（模型代码算出来的）：")
    for k, v in ns.items():
        print(f"      {k} = {v!r}")
    print("  模型写的结论（注意：它一个数字都没写）：")
    for line in answer.splitlines():
        print(f"      {line}" if line.strip() else "")
    print("-" * 70)
    print("  代入后的结论：")
    for line in result.text.splitlines():
        print(f"      {line}" if line.strip() else "")
    print("-" * 70)

    # ↓↓↓ 这一段是产品里真实显示的三种状态 ↓↓↓
    # ⚠️ 这里用的是 FillResult 的字段名（`.errors` / `.filled`），
    #    不是 AnswerEvent 的（`.placeholder_errors` / `.substituted_count`）
    #    —— 两者名字不同。照抄 AnswerEvent 的字段名会 AttributeError。
    if result.errors or result.bare_numbers:
        print("  ⚠️  这条结论未完全由代码代入")
        if result.bare_numbers:
            print(f"       · {len(result.bare_numbers)} 处数字由模型直接写出："
                  f"{'、'.join(result.bare_numbers)}")
        if result.errors:
            print(f"       · {len(result.errors)} 个变量取值失败："
                  f"{'；'.join(result.errors)}")
    elif result.filled:
        print(f"  ✅ 结论正文中 {result.filled} 个数字"
              f"均由代码变量代入（模型未直接书写数字）")

    print()
```

- [ ] **Step 2: 接进 `main()` 并更新结语**

`main()` 里在第一个循环之后加：

```python
    print()
    print("━" * 70)
    print("第二幕：变量级溯源 —— 让模型根本不写数字")
    print("━" * 70)
    print()

    for title, desc, ns, answer in SUB_CASES:
        render_substitution(title, desc, ns, answer)
```

把原来的结语段替换为：

```python
    print("=" * 70)
    print("看懂了什么：")
    print()
    print("  第一幕（数值级核验 —— 事后查找）")
    print("    场景 1 —— 抓到了模型编的数字（24,477 和 9.7% 都不在输出里）")
    print("    场景 2 —— 真算过的数字一个都没误报（12 个全部匹配上）")
    print("    场景 3 —— 四舍五入和千分位不算编造（否则会天天误报）")
    print("    场景 4 —— 小整数单独放，不淹没真正有价值的信号")
    print()
    print("  第二幕（变量级溯源 —— 构造上杜绝）")
    print("    场景 5 —— 模型不写数字，代入的值全部由代码产生")
    print("    场景 6 —— 引用了不存在的变量当场报错（失效关闭）")
    print("    场景 7 —— 模型不听话写了数字，会被检出（降级态）")
    print()
    print("  ★ 两幕的关系：第一幕说明问题真实存在，第二幕说明怎么根治。")
    print("  ★ 场景 2 和场景 1 一样重要 —— 一个动不动就报警的核验器，")
    print("    用户三天就学会无视它了。")
    print("=" * 70)
```

顶部 `from backend.audit import audit_detailed` 下面加一行：

```python
from backend.placeholders import fill
```

- [ ] **Step 3: 实跑**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m evals.demo_provenance`

Expected:
- 场景 5 打印 `✅ 结论正文中 3 个数字均由代码变量代入（模型未直接书写数字）`，且正文是 `2374.5` / `23,476.5` / `10.11%`
- 场景 6 打印降级态，且正文里是 `（取值失败）` 而**不是** `{{june_ratio:.2%}}`
- 场景 7 打印降级态，列出 `2374.5、9.7`

- [ ] **Step 4: 提交**

```bash
git add evals/demo_provenance.py
git commit -m "feat(evals): 演示脚本加第二幕 —— 变量级溯源

第一幕证明问题真实存在（模型会编数字），第二幕证明怎么根治
（数字由代码变量代入）。先问题后解法，叙事比单演任何一幕都强。

答辩时演示的必须是你主张的东西 —— 演示旧机制、嘴上讲新机制，
老师追问一句就穿帮。"
```

---

### Task 8: 真 API 实测 + 文档同步

**Files:**
- Modify: `docs/答辩准备.md`（§三 优势 1 · §七 追问备答）
- Modify: `docs/开发进度.md`（§三 · §六 已知限制）
- Modify: `README.md`（"它和同类项目的区别"表）
- Modify: `docs/superpowers/specs/2026-09-28-variable-provenance-design.md`（补实测数据）

**Interfaces:**
- Consumes: 前 7 个任务的全部产出
- Produces: spec §13.1 标准 8 的实测数据 —— **第二步计划的判据依赖它**

- [ ] **Step 1: 真 API 实测（spec 验收标准 8）**

**固定问同一个问题**（换了就没法比较），跑 5 次：

```bash
for i in 1 2 3 4 5; do
  echo "═══ 第 $i 次 ═══"
  PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe \
    -m backend.cli data/sample_sales.csv "哪个月卖得最好？它占全年多少？" \
    | tail -12
done
```

每次都记录三个数：

| 记什么 | 从哪看 |
|---|---|
| 裸数字个数 | 降级态里的「N 处数字由模型直接写出」，完全代入态记 0 |
| 代入失败个数 | 降级态里的「N 个变量取值失败」 |
| 表达式占位符个数 | **暂不打印** —— 若 5 次里出现「降级态但两个列表都空」，说明是表达式之外的违规，需回头看 |

**判定（spec §13.1）**：
- **裸数字合计 = 0** → 达标。若出现 ≥1 次，**回头改提示词**（Task 3），重跑。
- **代入失败率只记不卡** —— 这个数字是下一步（重试）的基线。

- [ ] **Step 2: 把实测数据写进 spec**

在 `docs/superpowers/specs/2026-09-28-variable-provenance-design.md` 的 §3.4 之后
加一小节 `### 3.5 第一步完成后的实测`，填入 Step 1 的真实数字（**不要写"应该"**）。

- [ ] **Step 3: 同步 `docs/答辩准备.md`**

**（a）§三 优势 1 —— 标题与「诚实定位」段整体换成：**

```markdown
### ✅ 优势 1：数字由代码变量代入 —— **唯一一条真空白**

| 压力测试 | 结果 |
|---|---|
| 有人做过吗？ | **查过，没有。** DB-GPT / ChatGPT / PandasAI / AskData 都只管"生成 + 执行"，不管结论里的数字有没有出处 |

**做法**：模型写结论时**不写数字**，改写 `{{变量名}}`，由程序从沙箱变量取值代入。
所以结论里的数字**不是"事后查到有出处"，是"构造上就不可能编"**。

**诚实定位**：它是**信任功能**，不是效率功能。不让你更快，让你更**放心**。
适用场景：科研、审计、合规，以及任何"这个数我得能解释给别人听"的场合。
**这类场景真实存在，但不是大众市场。**
```

**（b）§三「已落地到产品」段的三条清单，文案换成：**

```markdown
- 命令行：`✅ 结论正文中 12 个数字均由代码变量代入（模型未直接书写数字）`，
  或降级态 `⚠️ 这条结论未完全由代码代入` + 逐条列出裸数字
- 网页：答案气泡底部一条状态条（绿=全部由代码变量代入 / 琥珀=未完全代入）
- 实现要点：**模型不产生数字**，所以 `{{ratio_9m}}` 引错变量时是
  `NameError` 当场报错（失效关闭），而不是静默给出一个可疑的数
```

**（c）§七 追问备答 —— 把本轮新增的那条整体换成：**

```markdown
<details>
<summary><b>Q：如果两个不同变量的值碰巧一样，会不会误判？★ 学生自己发现的</b></summary>

**这个洞在正常路径下已经没有了**，因为模型不再产生数字 ——
数字是程序从 `{{变量名}}` 代入的，构造上就不可能"编一个恰好撞上的值"。

**剩下的边界换了，但要主动说**：

> 判断不了**变量用没用对**。模型可以写 `{{ratio_3m}}` 却说是"9月占比" ——
> 数字 100% 由代码算出、完全可溯源，**句子仍然是错的**。
> 这是**语义**的坎，数字比对做不到。

**旧机制仍然保留作兜底**（模型不听话、自己写了数字时）：
那条路是"数值级"的事后查找，确实分不清同值不同义 ——
但它只在降级态才跑。

**所以定位的准确说法**：

> 变量级溯源买到的是「**结论里的数字不是模型编的**」，
> 买不到「**模型有没有用对那个数字**」。

**这个边界比旧的"同值不同义"好解释得多** ——
前者听起来是设计边界，后者听起来像 bug。
</details>
```

- [ ] **Step 4: 同步 `docs/开发进度.md` 与 `README.md`**

**（a）`docs/开发进度.md` §三 的差异化表加一行：**

```markdown
| **① 数字由代码变量代入** | ✅ **已在产品中** | 9-28 完成。模型不写数字，写 `{{变量名}}`，由程序代入 |
```

**（b）同文件 §六 已知限制 —— 把「核验分不清同值不同义」那一行整体换成：**

```markdown
| **变量用没用对判断不了** ★ | 模型可以写 `{{ratio_3m}}` 却说是"9月占比" —— 数字 100% 由代码算出、完全可溯源，**句子仍然是错的**。这是语义的坎，数字比对做不到。旧核验（数值级）仍在降级态兜底 |
```

**（c）`README.md`「它和同类项目的区别」表 —— 最后一行换成：**

```markdown
| **数字可信度** | 只管生成和执行 | **数字由代码代入，模型不写数字** |
```

- [ ] **Step 5: 全量回归 + 走查**

```bash
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests -q
cd frontend && npm test && npm run build && npm run check:colors
cd .. && PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m evals.demo_provenance
```

Expected: 后端 114 passed · 前端 33 passed · build / check:colors 通过 · 演示脚本两幕都正常

**再手工跑一次网页**（spec §13.1 标准 7）：起 `.\start.ps1`，问一个问题，
确认结论气泡下方显示的是新的绿字（不是旧的盾牌 + "可追溯到代码执行输出"）。

- [ ] **Step 6: 提交**

```bash
git add -A
git commit -m "docs: 同步变量级溯源的实测数据与话术

第一步完成：模型 N/5 次零裸数字，代入失败 M 次。
头号主张从「数字来源标注」升级为「数字由代码变量代入」——
旧说法是事后查找（会漏），新说法是构造上的保证。

已知限制那条也换了：从「核验分不清同值不同义」（听起来像 bug）
改成「变量用没用对判断不了」（听起来是设计边界）。"
```

---

## 完成之后

第一步做完，**不要立刻写第二步的计划**。先把 Task 8 Step 1 的实测数据拿在手上，
它决定第二步的两个参数：

| 数据 | 决定什么 |
|---|---|
| 表达式占位符占比 | 是否收紧成"只允许变量名"（spec §6.3，判据写死在那）|
| 代入失败率 | 重试上限 2 次够不够 |

**然后**才写第二步（重试循环）的计划。
