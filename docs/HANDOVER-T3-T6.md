# 交接说明：T3-T6 由你实现

> 这份文档**不含答案**，只给接口契约和坑位提示。
> 完整参考实现写在 `docs/superpowers/plans/2026-09-21-data-agent.md` 里。
> **建议：先自己写，卡住或写完之后再去看，对比差异。** 对比本身就是学习。

---

## 你要实现的四个模块

| 任务 | 文件 | 测试 | 难度 |
|---|---|---|---|
| T3 | `backend/llm.py` | `backend/tests/test_llm.py`（3 个）| ⭐ |
| T4 | `backend/sandbox.py` | `backend/tests/test_sandbox.py`（11 个）| ⭐⭐⭐⭐ |
| T5 | `backend/tools.py` | `backend/tests/test_tools.py`（7 个）| ⭐⭐ |
| T6 | `backend/agent.py` | `backend/tests/test_agent.py`（8 个）| ⭐⭐⭐ |

**建议顺序：T3 → T5(先写 InspectDataTool) → T4 → T5(补 RunPythonTool) → T6**

T4 最难，别一开始就碰它。

---

## 怎么跑测试

```bash
# 只跑一个任务（推荐，一次攻一个）
.venv/Scripts/python.exe -m pytest backend/tests/test_llm.py -q

# 看某个失败测试的详细输出
.venv/Scripts/python.exe -m pytest backend/tests/test_sandbox.py::test_variables_persist_across_calls -v
```

**没变绿之前不要往下走。** 一次攻一个文件。

---

## 接口契约

### T3 · `backend/llm.py`

```python
@dataclass
class ToolCall:
    id: str
    name: str
    args: dict

@dataclass
class Reply:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)

def to_assistant_message(reply: Reply) -> dict: ...   # 转成 OpenAI 格式的 assistant 消息
def to_tool_message(tool_call_id: str, content: str) -> dict: ...

class LLM:
    def __init__(self, model=None, api_key=None, base_url=None): ...
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply: ...
    tokens_in: int
    tokens_out: int

class FakeLLM:                    # 接口与 LLM 完全一致
    def __init__(self, script: list[Reply]): ...
    def chat(self, messages, tools=None) -> Reply: ...
    calls: list[list[dict]]       # 记录每次调用时的 messages 快照
```

**提示**：
- 用 `openai.OpenAI(api_key=..., base_url="https://api.deepseek.com")`
- `chat()` 要把 SDK 的返回**归一化**成 `Reply`——这是让内核不依赖 SDK 的关键
- `FakeLLM.chat` 里要 `self.calls.append(list(messages))`，**必须是拷贝**，否则后面对 messages 的修改会污染记录

---

### T4 · `backend/sandbox.py` ★ 最难

```python
MAX_OUTPUT_CHARS = 3000

@dataclass
class Observation:
    ok: bool
    result: str
    chart_id: str | None = None

class Sandbox:
    def __init__(self, df, chart_dir): ...
    globals: dict                              # 必须含 pd / np / data / df / save_chart
    def save_chart(self) -> str: ...           # 存图并返回 chart_id
    def run(self, code: str) -> Observation: ...
```

**四个必须同时满足的需求**（这就是它难的原因）：

| 需求 | 做法提示 |
|---|---|
| 变量跨调用持久化 | 用一个**持久的 dict** 当所有 `exec` 的 globals，不要每次重建 |
| `exec` 不返回表达式值 | 用 `ast.parse` 拆开，最后一条若是 `ast.Expr` 就单独 `eval` |
| 导入白名单 | 自定义 `__import__` 塞进 `__builtins__` |
| 屏蔽 `open` | 从 `builtins` 里过滤掉再塞进 globals |

**坑位提示**：

1. `matplotlib.use("Agg")` **必须在 import pyplot 之前**调用，否则要 GUI 后端，在无界面环境会挂
2. 截断的**省略提示也要算进长度**——`text[:3000] + "..."` 会超长，测试会失败
3. numpy 标量的 `repr` 是 `np.int64(11600)` 而不是 `11600`。虽然不是测试硬要求，但转成原生类型输出更好读：`if isinstance(value, np.generic): value = value.item()`
4. 异常要用 `traceback.format_exc()` **完整**回传——Agent 靠它自我纠错
5. 注意 `redirect_stdout`，否则输出抓不到

---

### T5 · `backend/tools.py`

```python
@dataclass
class ToolContext:
    df: pd.DataFrame
    sandbox: Sandbox

class InspectDataTool:
    name = "inspect_data"
    description = "..."          # 给模型看的，认真写
    args_schema = ...            # 一个空的 pydantic BaseModel
    def run(self, args: dict, ctx: ToolContext) -> Observation: ...

class RunPythonTool:
    name = "run_python"
    description = "..."
    args_schema = ...            # 含 code: str 的 pydantic BaseModel
    def run(self, args: dict, ctx: ToolContext) -> Observation: ...

TOOLS: dict[str, Tool]           # {"inspect_data": ..., "run_python": ...}
TOOL_SCHEMAS: list[dict]         # OpenAI function calling 格式
```

**提示**：
- `TOOL_SCHEMAS` 从 `args_schema.model_json_schema()` 生成，别手写 JSON Schema
- **工具永不抛异常**——`run_python` 缺参数、沙箱报错，都返回 `Observation(ok=False, ...)`
- **`description` 认真写**。行业调研显示：工具描述质量直接决定模型决策准确率（有报告从 60% 提升到 95%）。这是这个项目里最"生产级"的一块

---

### T6 · `backend/agent.py` ★ 项目心脏

```python
@dataclass
class RunContext:
    session_id: str
    tool_ctx: ToolContext
    max_steps: int = 10
    def next_seq(self) -> int: ...        # seq 从 1 开始

def build_system_prompt(df: pd.DataFrame) -> str: ...

def run_analysis(question, llm, ctx: RunContext) -> Iterator[Event]: ...
```

**循环骨架**：

```
messages = [system, user]
重复 max_steps 次：
    reply = llm.chat(messages, tools=TOOL_SCHEMAS)
    如果 reply 没有 tool_calls  →  yield AnswerEvent，return
    如果 reply.content 非空     →  yield ThinkEvent
    messages.append(assistant 消息)
    对每个 tool_call:
        yield ToolCallEvent
        执行工具 → yield ObservationEvent
        messages.append(tool 结果消息)
最后 yield StoppedEvent(reason="max_steps")
```

**坑位提示**：

1. **消息必须成对追加**——`assistant(tool_calls)` 与每条 `tool` 结果缺一不可。漏了就 API 报错。这是最容易踩的坑，测试专门盯着它
2. `seq` 用 `ctx.next_seq()` 生成，**从 1 开始**，单调递增
3. 未知工具名不要崩，返回 error observation
4. system prompt 里要**明确要求"必须实际计算后才能下结论"**，否则模型会凭印象编数字——那就退化成一个昂贵的猜测器了

---

## 卡住了怎么办（三级）

1. **读测试**——测试文件里的 docstring 写了契约。测试就是规格说明书
2. **看计划**——`docs/superpowers/plans/2026-09-21-data-agent.md` 的对应 Task 有完整参考实现
3. **问我**——把**报错全文**和**你写的代码**贴给我，我帮你看

**第 2 步不丢人。** 但要**先自己写一版**再看，否则你只是在抄。

---

## 完成的标准

```bash
.venv/Scripts/python.exe -m pytest backend/tests -q
```

**29 个测试全绿**（3 + 11 + 7 + 8），加上已有的 4 个 = 33 个。

全绿之后告诉我，我来做 review，然后接着做 T7-T15。
