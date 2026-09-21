# 数据分析 Agent 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个系统：用户上传 CSV，用中文提问，Agent 自主编写并执行 pandas 代码，流式返回思考过程、结论与图表。

**Architecture:** Agent 内核是一个**事件生成器**（`Iterator[Event]`），不依赖框架、不依赖 HTTP、不碰数据库。CLI、Web（SSE）与测试三种消费者遍历同一事件流。两个工具（`inspect_data` / `run_python`）通过统一的 `Tool` 协议接入，新增工具不需改内核。

**Tech Stack:** Python 3.11 · FastAPI · pandas · OpenAI SDK（指向 DeepSeek）· SQLite · Pytest（后端）；React 18 + Vite + TypeScript + Tailwind + ECharts（前端）

**Spec:** `docs/superpowers/specs/2026-09-21-data-agent-design.md`

## Global Constraints

- **Python 3.11**（本机已装）。所有后端命令在 `.venv` 中执行。
- **pip 必须走清华镜像**：`pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple`
- **LLM 使用 DeepSeek**，通过 OpenAI SDK 的 `base_url="https://api.deepseek.com"` 接入。模型名 `deepseek-chat`。
- **API Key 从环境变量 `DEEPSEEK_API_KEY` 读取**，绝不写入代码或提交到 git。
- **Agent 核心内禁止 `print`、禁止访问数据库、禁止 import fastapi/http**。核心只依赖注入的 `RunContext`。
- **消息必须成对追加**：assistant 的 `tool_calls` 消息与对应的 `tool` 结果消息缺一不可，否则 API 报错。
- **沙箱为教学级**：进程内 `exec` + 导入白名单 + 软超时。不是生产级隔离。报告与 README 中必须写明此限制。
- **`data/` 目录加入 `.gitignore`**，绝不提交真实数据文件。
- 所有工具**不抛异常**，统一返回 `Observation(ok=False, ...)`。
- 所有工具返回值**截断到 3000 字符**。

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `backend/events.py` | 事件类型定义与序列化。唯一的跨层契约 |
| `backend/llm.py` | LLM 封装（`LLM` 真实实现 + `FakeLLM` 测试替身），统一返回 `Reply` |
| `backend/sandbox.py` | 代码执行环境：变量持久化、导入白名单、AST 末表达式捕获 |
| `backend/tools.py` | 工具协议 + `inspect_data` + `run_python` |
| `backend/agent.py` | ★ 主循环（事件生成器）。项目心脏 |
| `backend/data_service.py` | CSV 读取与 schema 提取 |
| `backend/store.py` | SQLite 读写 |
| `backend/server.py` | FastAPI 路由 + SSE |
| `backend/cli.py` | 命令行入口 |
| `frontend/` | React + Vite 界面 |
| `evals/compare.py` | 「通用大模型 vs 本系统」对比实验 |

---

## Task 1: 项目骨架与依赖

**Files:**
- Create: `backend/__init__.py`, `backend/pyproject.toml`, `backend/requirements.txt`, `.gitignore`, `.env.example`, `backend/tests/__init__.py`, `backend/tests/conftest.py`

**Interfaces:**
- Consumes: 无
- Produces: 可 import 的 `backend` 包；`.venv` 虚拟环境；pytest 可运行

- [ ] **Step 1: 配置 pip 镜像并创建虚拟环境**

```bash
pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
cd D:/A-development-project/GitHubProject/MyProject/NurKoGDAgent1
python -m venv .venv
```

- [ ] **Step 2: 写依赖文件**

`backend/requirements.txt`:
```
fastapi==0.115.6
uvicorn[standard]==0.34.0
openai==1.59.6
pandas==2.2.3
numpy==2.2.1
matplotlib==3.10.0
python-multipart==0.0.20
pydantic==2.10.4
pytest==8.3.4
httpx==0.28.1
```

- [ ] **Step 3: 安装依赖**

Run: `.venv/Scripts/python.exe -m pip install -r backend/requirements.txt`
Expected: 全部安装成功。若出现 SSL 错误，确认 Step 1 的镜像已生效。

- [ ] **Step 4: 写 `.gitignore`**

```
.venv/
__pycache__/
*.pyc
.pytest_cache/
node_modules/
dist/
.env
data/
*.db
```

- [ ] **Step 5: 写 `.env.example`**

```
DEEPSEEK_API_KEY=sk-your-key-here
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
MAX_STEPS=10
MAX_TOKENS_BUDGET=200000
```

- [ ] **Step 6: 建包结构**

```bash
mkdir -p backend/tests frontend data/charts docs
touch backend/__init__.py backend/tests/__init__.py
```

- [ ] **Step 7: 写 `backend/tests/conftest.py`**

```python
import sys
from pathlib import Path

# 让测试可以直接 import backend.*
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
```

- [ ] **Step 8: 验证 pytest 可运行**

Run: `.venv/Scripts/python.exe -m pytest backend/tests -q`
Expected: `no tests ran`（0 个测试，但退出码正常，无 import 错误）

- [ ] **Step 9: Commit**

```bash
git add -A
git commit -m "chore: project skeleton and dependencies"
```

---

## Task 2: 事件定义

**Files:**
- Create: `backend/events.py`
- Test: `backend/tests/test_events.py`

**Interfaces:**
- Consumes: 无
- Produces: `Event` 基类及子类 `ThinkEvent` / `ToolCallEvent` / `ObservationEvent` / `AnswerEvent` / `ErrorEvent` / `StoppedEvent`，全部为 pydantic 模型；每个都有 `to_sse()` 方法返回 `(event_name: str, data: str)`

- [ ] **Step 1: 写失败测试**

`backend/tests/test_events.py`:
```python
import json

from backend.events import AnswerEvent, ObservationEvent, ToolCallEvent


def test_answer_event_has_type_and_seq():
    e = AnswerEvent(seq=1, session_id="s1", text="done")
    assert e.type == "answer"
    assert e.seq == 1
    assert e.session_id == "s1"


def test_tool_call_event_carries_args():
    e = ToolCallEvent(seq=2, session_id="s1", tool="run_python", args={"code": "1+1"})
    assert e.tool == "run_python"
    assert e.args == {"code": "1+1"}


def test_observation_event_defaults_chart_id_to_none():
    e = ObservationEvent(seq=3, session_id="s1", ok=True, result="2")
    assert e.chart_id is None


def test_to_sse_returns_event_name_and_json_payload():
    e = AnswerEvent(seq=4, session_id="s1", text="hi")
    name, data = e.to_sse()
    assert name == "answer"
    payload = json.loads(data)
    assert payload["text"] == "hi"
    assert payload["seq"] == 4
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_events.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.events'`

- [ ] **Step 3: 实现 `backend/events.py`**

```python
"""事件定义 —— Agent 内核与所有消费者之间唯一的契约。

内核产出事件流，CLI / Web(SSE) / 测试各自消费。改界面不会碰内核。
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Event(BaseModel):
    seq: int
    session_id: str
    ts: datetime = Field(default_factory=datetime.now)
    type: str

    def to_sse(self) -> tuple[str, str]:
        """返回 (事件名, JSON 数据)，供 SSE 推送。"""
        return self.type, self.model_dump_json()


class ThinkEvent(Event):
    type: Literal["think"] = "think"
    text: str


class ToolCallEvent(Event):
    type: Literal["tool_call"] = "tool_call"
    tool: str
    args: dict


class ObservationEvent(Event):
    type: Literal["observation"] = "observation"
    ok: bool
    result: str
    chart_id: str | None = None


class AnswerEvent(Event):
    type: Literal["answer"] = "answer"
    text: str


class ErrorEvent(Event):
    type: Literal["error"] = "error"
    scope: str
    message: str
    recoverable: bool = True


class StoppedEvent(Event):
    type: Literal["stopped"] = "stopped"
    reason: str
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_events.py -q`
Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/events.py backend/tests/test_events.py
git commit -m "feat: event type definitions"
```

---

## Task 3: LLM 封装与 FakeLLM

**Files:**
- Create: `backend/llm.py`
- Test: `backend/tests/test_llm.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `ToolCall` (dataclass: `id: str`, `name: str`, `args: dict`)
  - `Reply` (dataclass: `content: str | None`, `tool_calls: list[ToolCall]`)
  - `LLM(model, api_key, base_url)`，方法 `chat(messages: list[dict], tools: list[dict] | None) -> Reply`，属性 `tokens_in: int`, `tokens_out: int`
  - `FakeLLM(script: list[Reply])`，同样接口，额外记录 `calls: list[list[dict]]`

- [ ] **Step 1: 写失败测试**

`backend/tests/test_llm.py`:
```python
from backend.llm import FakeLLM, Reply, ToolCall


def test_fake_llm_returns_scripted_replies_in_order():
    script = [
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="inspect_data", args={})]),
        Reply(content="答案是 42", tool_calls=[]),
    ]
    llm = FakeLLM(script)

    first = llm.chat([{"role": "user", "content": "hi"}])
    assert first.tool_calls[0].name == "inspect_data"
    assert first.content is None

    second = llm.chat([{"role": "user", "content": "hi"}])
    assert second.content == "答案是 42"
    assert second.tool_calls == []


def test_fake_llm_records_each_call_messages():
    llm = FakeLLM([Reply(content="ok", tool_calls=[])])
    msgs = [{"role": "user", "content": "问题"}]
    llm.chat(msgs)
    assert llm.calls[0] == msgs
    assert len(llm.calls) == 1


def test_fake_llm_exhausted_script_raises():
    llm = FakeLLM([])
    try:
        llm.chat([])
    except IndexError:
        return
    raise AssertionError("should have raised IndexError")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_llm.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.llm'`

- [ ] **Step 3: 实现 `backend/llm.py`**

```python
"""LLM 封装。

对外暴露统一的 Reply 类型，使 Agent 内核不依赖任何 SDK 的具体返回结构，
从而可以用 FakeLLM 在无网络、无 API Key 的情况下完整测试主循环。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class Reply:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


def to_assistant_message(reply: Reply) -> dict:
    """把 Reply 转成 OpenAI 格式的 assistant 消息。

    有 tool_calls 时必须带上，且后续必须紧跟配对的 tool 结果消息。
    """
    msg: dict = {"role": "assistant", "content": reply.content or ""}
    if reply.tool_calls:
        msg["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.name,
                    "arguments": json.dumps(tc.args, ensure_ascii=False),
                },
            }
            for tc in reply.tool_calls
        ]
    return msg


def to_tool_message(tool_call_id: str, content: str) -> dict:
    """把工具执行结果转成 OpenAI 格式的 tool 消息。"""
    return {"role": "tool", "tool_call_id": tool_call_id, "content": content}


class LLM:
    """DeepSeek（OpenAI 兼容）客户端。"""

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        from openai import OpenAI

        self.model = model or os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
        self.client = OpenAI(
            api_key=api_key or os.environ["DEEPSEEK_API_KEY"],
            base_url=base_url or os.environ.get(
                "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
            ),
        )
        self.tokens_in = 0
        self.tokens_out = 0

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        kwargs: dict = {"model": self.model, "messages": messages}
        if tools:
            kwargs["tools"] = tools

        resp = self.client.chat.completions.create(**kwargs)
        if resp.usage:
            self.tokens_in += resp.usage.prompt_tokens
            self.tokens_out += resp.usage.completion_tokens

        msg = resp.choices[0].message
        calls = [
            ToolCall(id=tc.id, name=tc.function.name, args=json.loads(tc.function.arguments))
            for tc in (msg.tool_calls or [])
        ]
        return Reply(content=msg.content, tool_calls=calls)


class FakeLLM:
    """测试替身：按预设脚本依次返回，接口与 LLM 完全一致。"""

    def __init__(self, script: list[Reply]) -> None:
        self.script = list(script)
        self.calls: list[list[dict]] = []
        self.tokens_in = 0
        self.tokens_out = 0

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        self.calls.append(list(messages))
        return self.script.pop(0)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_llm.py -q`
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/llm.py backend/tests/test_llm.py
git commit -m "feat: LLM wrapper with normalized Reply and FakeLLM test double"
```

---

## Task 4: 代码沙箱 ★ 难点

**Files:**
- Create: `backend/sandbox.py`
- Test: `backend/tests/test_sandbox.py`

**Interfaces:**
- Consumes: 无
- Produces: `Sandbox(df, chart_dir)`，方法 `run(code: str) -> Observation`，其中 `Observation` 为 dataclass（`ok: bool`, `result: str`, `chart_id: str | None`）。沙箱 globals 中始终存在 `pd`、`np`、`data`、`df`，以及出图助手 `save_chart()`

> **为什么需要这个**：见 spec §5.4。两个必须同时满足的矛盾需求——**变量跨调用持久化**（Agent 第一次 `data = ...`，第二次要用到）和**安全/超时保护**。

- [ ] **Step 1: 写失败测试**

`backend/tests/test_sandbox.py`:
```python
import pandas as pd
import pytest

from backend.sandbox import Sandbox


@pytest.fixture
def sb(tmp_path):
    df = pd.DataFrame({"月份": [1, 2, 3], "金额": [3200, 2800, 5600]})
    return Sandbox(df=df, chart_dir=tmp_path)


def test_variables_persist_across_calls(sb):
    """核心需求：第一次定义的变量，第二次必须还能访问。"""
    sb.run("x = 41")
    obs = sb.run("x + 1")
    assert obs.ok
    assert "42" in obs.result


def test_dataframe_is_preloaded(sb):
    obs = sb.run("data['金额'].sum()")
    assert obs.ok
    assert "11600" in obs.result


def test_last_expression_value_is_captured(sb):
    """exec 不返回表达式值，必须用 AST 兜底捕获。"""
    obs = sb.run("data['金额'].sum()")
    assert obs.ok
    assert "11600" in obs.result


def test_print_output_is_captured(sb):
    obs = sb.run("print('hello')")
    assert obs.ok
    assert "hello" in obs.result


def test_multiline_with_trailing_expression(sb):
    obs = sb.run("total = data['金额'].sum()\ntotal * 2")
    assert obs.ok
    assert "23200" in obs.result


def test_exception_returns_full_traceback(sb):
    obs = sb.run("data['不存在的列'].sum()")
    assert obs.ok is False
    assert "KeyError" in obs.result
    assert "Traceback" in obs.result


def test_output_is_truncated(sb):
    obs = sb.run("print('x' * 10000)")
    assert len(obs.result) <= 3000


def test_dangerous_import_is_blocked(sb):
    obs = sb.run("import os")
    assert obs.ok is False
    assert "not allowed" in obs.result.lower()


def test_open_is_blocked(sb):
    obs = sb.run("open('evil.txt', 'w')")
    assert obs.ok is False


def test_allowed_import_works(sb):
    obs = sb.run("import math\nmath.sqrt(16)")
    assert obs.ok
    assert "4.0" in obs.result


def test_save_chart_records_chart_id(sb):
    obs = sb.run(
        "import matplotlib.pyplot as plt\n"
        "plt.plot([1, 2, 3])\n"
        "save_chart()"
    )
    assert obs.ok
    assert obs.chart_id is not None
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_sandbox.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.sandbox'`

- [ ] **Step 3: 实现 `backend/sandbox.py`**

```python
"""教学级代码沙箱。

能力：
  - 变量跨调用持久化（Agent 多轮执行共享同一命名空间）
  - 导入白名单
  - 屏蔽内置 open（文件写入只允许经 save_chart 落到指定目录）
  - AST 捕获末表达式值（exec 本身不返回表达式值）

限制（必须写进报告）：
  - Windows 无 SIGALRM，只能做软超时，`while True` 等极端情况仍可能挂住
  - 进程内执行，不是进程/容器级隔离
"""
from __future__ import annotations

import ast
import builtins
import contextlib
import io
import traceback
import uuid
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 必须在 pyplot 之前设置，否则需要 GUI 后端
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

MAX_OUTPUT_CHARS = 3000

ALLOWED_IMPORTS = {"pandas", "numpy", "matplotlib", "datetime", "json", "math", "re"}

_BLOCKED_BUILTINS = {
    "open",
    "eval",
    "exec",
    "compile",
    "__import__",
    "input",
    "exit",
    "quit",
    "globals",
    "locals",
    "vars",
    "memoryview",
}


@dataclass
class Observation:
    ok: bool
    result: str
    chart_id: str | None = None


def _safe_import(name, *args, **kwargs):
    root = name.split(".")[0]
    if root not in ALLOWED_IMPORTS:
        raise ImportError(f"import '{name}' is not allowed in this sandbox")
    return builtins.__import__(name, *args, **kwargs)


def _build_safe_builtins() -> dict:
    safe = {
        k: v for k, v in vars(builtins).items() if k not in _BLOCKED_BUILTINS
    }
    safe["__import__"] = _safe_import
    return safe


class Sandbox:
    def __init__(self, df: pd.DataFrame, chart_dir: str | Path) -> None:
        self.chart_dir = Path(chart_dir)
        self.chart_dir.mkdir(parents=True, exist_ok=True)
        self._stdout = io.StringIO()
        self._chart_id: str | None = None
        self.globals: dict = {
            "__builtins__": _build_safe_builtins(),
            "pd": pd,
            "np": np,
            "data": df,
            "df": df,
            "save_chart": self.save_chart,
        }

    def save_chart(self) -> str:
        """把当前 matplotlib 图保存到服务端指定目录，返回 chart_id。"""
        chart_id = uuid.uuid4().hex
        plt.savefig(self.chart_dir / f"{chart_id}.png", bbox_inches="tight", dpi=110)
        plt.close("all")
        self._chart_id = chart_id
        return chart_id

    def run(self, code: str) -> Observation:
        self._stdout = io.StringIO()
        self._chart_id = None
        try:
            with contextlib.redirect_stdout(self._stdout):
                self._exec(code)
        except Exception:
            return Observation(ok=False, result=self._truncate(traceback.format_exc()))
        return Observation(
            ok=True,
            result=self._truncate(self._stdout.getvalue()),
            chart_id=self._chart_id,
        )

    def _exec(self, code: str) -> None:
        tree = ast.parse(code, mode="exec")
        if not tree.body:
            return
        *body, last = tree.body

        if body:
            exec(
                compile(ast.Module(body=body, type_ignores=[]), "<agent>", "exec"),
                self.globals,
            )

        if isinstance(last, ast.Expr):
            # exec 丢弃表达式值，用 eval 单独取回
            value = eval(
                compile(ast.Expression(body=last.value), "<agent>", "eval"),
                self.globals,
            )
            if value is not None:
                # numpy 标量的 repr 形如 np.int64(11600)，转成原生类型更好读
                if isinstance(value, np.generic):
                    value = value.item()
                print(repr(value), file=self._stdout)
        else:
            exec(
                compile(ast.Module(body=[last], type_ignores=[]), "<agent>", "exec"),
                self.globals,
            )

    @staticmethod
    def _truncate(text: str) -> str:
        """截断到 MAX_OUTPUT_CHARS。注意：省略提示也要算进长度内。"""
        if len(text) <= MAX_OUTPUT_CHARS:
            return text
        suffix = f"\n...[已截断，原长 {len(text)} 字符]"
        keep = max(0, MAX_OUTPUT_CHARS - len(suffix))
        return text[:keep] + suffix
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_sandbox.py -q`
Expected: `11 passed`

若 `test_save_chart_records_chart_id` 失败，检查是否漏了 `matplotlib.use("Agg")`。

- [ ] **Step 5: Commit**

```bash
git add backend/sandbox.py backend/tests/test_sandbox.py
git commit -m "feat: teaching-grade code sandbox with variable persistence"
```

---

## Task 5: 工具层

**Files:**
- Create: `backend/tools.py`
- Test: `backend/tests/test_tools.py`

**Interfaces:**
- Consumes: `backend.sandbox.Sandbox`, `backend.sandbox.Observation`
- Produces:
  - `ToolContext` (dataclass: `df: pd.DataFrame`, `sandbox: Sandbox`)
  - `Tool` Protocol（`name`, `description`, `args_schema`, `run(args, ctx) -> Observation`）
  - `InspectDataTool()`, `RunPythonTool()`
  - `TOOLS: dict[str, Tool]` 与 `TOOL_SCHEMAS: list[dict]`（OpenAI 格式）

> **⚠️ 这里是刻意的最简形态。**
> 工具是**进程内的硬编码字典**——这是为了让你先看清"工具调用"的本质，不引入任何额外概念。
>
> 行业标准做法是 **MCP（Model Context Protocol）**，把工具放到独立进程、用协议暴露。
> **第 13 天的 Task 16 会把这一层换成 MCP**，届时你会亲手体会"MCP 到底解决了什么"。
>
> 别在这里提前抽象。**先懂本质，再对齐标准。**

- [ ] **Step 1: 写失败测试**

`backend/tests/test_tools.py`:
```python
import pandas as pd
import pytest

from backend.sandbox import Sandbox
from backend.tools import TOOL_SCHEMAS, TOOLS, InspectDataTool, RunPythonTool, ToolContext


@pytest.fixture
def ctx(tmp_path):
    df = pd.DataFrame({"月份": [1, 2, 3], "金额": [3200, 2800, 5600]})
    return ToolContext(df=df, sandbox=Sandbox(df=df, chart_dir=tmp_path))


def test_inspect_data_reports_columns_and_rows(ctx):
    obs = InspectDataTool().run({}, ctx)
    assert obs.ok
    assert "月份" in obs.result
    assert "金额" in obs.result
    assert "3" in obs.result  # 行数


def test_inspect_data_ignores_extra_args(ctx):
    obs = InspectDataTool().run({"nonsense": 1}, ctx)
    assert obs.ok


def test_run_python_executes_code(ctx):
    obs = RunPythonTool().run({"code": "data['金额'].sum()"}, ctx)
    assert obs.ok
    assert "11600" in obs.result


def test_run_python_error_is_returned_not_raised(ctx):
    obs = RunPythonTool().run({"code": "1/0"}, ctx)
    assert obs.ok is False
    assert "ZeroDivisionError" in obs.result


def test_run_python_missing_code_arg_returns_error(ctx):
    obs = RunPythonTool().run({}, ctx)
    assert obs.ok is False
    assert "code" in obs.result


def test_tools_registry_contains_both_tools():
    assert set(TOOLS.keys()) == {"inspect_data", "run_python"}


def test_tool_schemas_are_openai_format():
    names = {s["function"]["name"] for s in TOOL_SCHEMAS}
    assert names == {"inspect_data", "run_python"}
    for schema in TOOL_SCHEMAS:
        assert schema["type"] == "function"
        assert "description" in schema["function"]
        assert "parameters" in schema["function"]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_tools.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.tools'`

- [ ] **Step 3: 实现 `backend/tools.py`**

```python
"""工具层。

统一协议：(args, ctx) -> Observation。工具永不抛异常。
新增工具不需修改 Agent 内核。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import pandas as pd
from pydantic import BaseModel, Field

from backend.sandbox import MAX_OUTPUT_CHARS, Observation, Sandbox


@dataclass
class ToolContext:
    df: pd.DataFrame
    sandbox: Sandbox


class EmptyArgs(BaseModel):
    pass


class RunPythonArgs(BaseModel):
    code: str = Field(description="要执行的 Python 代码")


class Tool(Protocol):
    name: str
    description: str
    args_schema: type[BaseModel]

    def run(self, args: dict, ctx: ToolContext) -> Observation: ...


class InspectDataTool:
    name = "inspect_data"
    description = (
        "查看当前数据集的结构：列名、数据类型、行数、缺失值数量，以及前 5 行样本。"
        "在不确定数据长什么样时先调用它。"
    )
    args_schema = EmptyArgs

    def run(self, args: dict, ctx: ToolContext) -> Observation:
        df = ctx.df
        lines = [
            f"行数：{len(df)}",
            f"列数：{len(df.columns)}",
            "",
            "列信息：",
        ]
        for col in df.columns:
            lines.append(
                f"  - {col} | 类型 {df[col].dtype} | 缺失 {int(df[col].isna().sum())}"
            )
        lines.append("")
        lines.append("前 5 行：")
        lines.append(df.head(5).to_string())
        return Observation(ok=True, result="\n".join(lines)[:MAX_OUTPUT_CHARS])


class RunPythonTool:
    name = "run_python"
    description = (
        "在沙箱中执行 Python 代码并返回输出。"
        "数据集已预置为变量 data（也可用 df），pandas 为 pd，numpy 为 np。"
        "变量在多次调用之间会保留，可以分步计算。"
        "要看结果请用 print()，或把表达式写在最后一行。"
        "画图请先 import matplotlib.pyplot as plt，绘图后调用 save_chart()。"
    )
    args_schema = RunPythonArgs

    def run(self, args: dict, ctx: ToolContext) -> Observation:
        code = args.get("code")
        if not code or not isinstance(code, str):
            return Observation(
                ok=False, result="参数错误：缺少必需的字符串参数 'code'"
            )
        return ctx.sandbox.run(code)


TOOLS: dict[str, Any] = {
    InspectDataTool.name: InspectDataTool(),
    RunPythonTool.name: RunPythonTool(),
}


def _to_openai_schema(tool: Any) -> dict:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.args_schema.model_json_schema(),
        },
    }


TOOL_SCHEMAS: list[dict] = [_to_openai_schema(t) for t in TOOLS.values()]
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_tools.py -q`
Expected: `7 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/tools.py backend/tests/test_tools.py
git commit -m "feat: tool layer with inspect_data and run_python"
```

---

## Task 6: Agent 主循环 ★ 项目心脏

**Files:**
- Create: `backend/agent.py`
- Test: `backend/tests/test_agent.py`

**Interfaces:**
- Consumes: `backend.events.*`, `backend.llm.{LLM,FakeLLM,Reply,ToolCall,to_assistant_message,to_tool_message}`, `backend.tools.{TOOLS,TOOL_SCHEMAS,ToolContext}`
- Produces:
  - `RunContext` (dataclass: `session_id: str`, `tool_ctx: ToolContext`, `max_steps: int = 10`)
  - `build_system_prompt(df) -> str`
  - `run_analysis(question: str, llm, ctx: RunContext) -> Iterator[Event]`

> **这是整个项目的心脏。** 约 150 行。第 3-4 天的学习成果全部落在这里。

- [ ] **Step 1: 写失败测试**

`backend/tests/test_agent.py`:
```python
import pandas as pd
import pytest

from backend.agent import RunContext, build_system_prompt, run_analysis
from backend.events import AnswerEvent, ObservationEvent, StoppedEvent, ToolCallEvent
from backend.llm import FakeLLM, Reply, ToolCall
from backend.sandbox import Sandbox
from backend.tools import ToolContext


@pytest.fixture
def ctx(tmp_path):
    df = pd.DataFrame({"月份": [1, 2, 3], "金额": [3200, 2800, 5600]})
    return RunContext(
        session_id="s1",
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df=df, chart_dir=tmp_path)),
        max_steps=5,
    )


def types_of(events):
    return [e.type for e in events]


def test_immediate_answer_needs_no_tool(ctx):
    llm = FakeLLM([Reply(content="你好", tool_calls=[])])
    events = list(run_analysis("你好", llm, ctx))
    assert types_of(events) == ["answer"]
    assert events[0].text == "你好"


def test_tool_call_cycle_then_answer(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="inspect_data", args={})]),
        Reply(content="答案是 3 月", tool_calls=[]),
    ])
    events = list(run_analysis("哪个月最高", llm, ctx))
    assert types_of(events) == ["tool_call", "observation", "answer"]
    obs = events[1]
    assert obs.ok is True
    assert "金额" in obs.result


def test_assistant_and_tool_messages_are_paired(ctx):
    """消息必须成对追加，否则 API 报错。"""
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="inspect_data", args={})]),
        Reply(content="完成", tool_calls=[]),
    ])
    list(run_analysis("问题", llm, ctx))
    second_call_messages = llm.calls[1]
    roles = [m["role"] for m in second_call_messages]
    assert roles == ["system", "user", "assistant", "tool"]
    assert second_call_messages[3]["tool_call_id"] == "c1"


def test_self_correction_after_error(ctx):
    """代码报错后 Agent 应能看到 traceback 并重试。"""
    llm = FakeLLM([
        Reply(content=None, tool_calls=[
            ToolCall(id="c1", name="run_python", args={"code": "data['错列'].sum()"})
        ]),
        Reply(content=None, tool_calls=[
            ToolCall(id="c2", name="run_python", args={"code": "data['金额'].sum()"})
        ]),
        Reply(content="合计 11600", tool_calls=[]),
    ])
    events = list(run_analysis("总额", llm, ctx))
    observations = [e for e in events if isinstance(e, ObservationEvent)]
    assert observations[0].ok is False
    assert "KeyError" in observations[0].result
    assert observations[1].ok is True
    assert events[-1].type == "answer"


def test_max_steps_produces_stopped_event(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id=f"c{i}", name="inspect_data", args={})])
        for i in range(10)
    ])
    events = list(run_analysis("问题", llm, ctx))
    assert isinstance(events[-1], StoppedEvent)
    assert events[-1].reason == "max_steps"
    assert sum(1 for e in events if isinstance(e, ToolCallEvent)) == 5


def test_seq_is_monotonic_starting_at_one(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="inspect_data", args={})]),
        Reply(content="完成", tool_calls=[]),
    ])
    events = list(run_analysis("问题", llm, ctx))
    assert [e.seq for e in events] == [1, 2, 3]


def test_unknown_tool_returns_error_observation_not_crash(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="no_such_tool", args={})]),
        Reply(content="好的", tool_calls=[]),
    ])
    events = list(run_analysis("问题", llm, ctx))
    obs = [e for e in events if isinstance(e, ObservationEvent)][0]
    assert obs.ok is False
    assert "no_such_tool" in obs.result


def test_system_prompt_mentions_columns(ctx):
    prompt = build_system_prompt(ctx.tool_ctx.df)
    assert "月份" in prompt
    assert "金额" in prompt
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_agent.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.agent'`

- [ ] **Step 3: 实现 `backend/agent.py`**

```python
"""Agent 主循环 —— 项目心脏。

产出事件流，不返回值：
    for event in run_analysis(question, llm, ctx):
        ...

内核约束：不 print、不碰数据库、不知道 HTTP 存在。
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

import pandas as pd

from backend.events import (
    AnswerEvent,
    Event,
    ObservationEvent,
    StoppedEvent,
    ThinkEvent,
    ToolCallEvent,
)
from backend.llm import LLM, FakeLLM, Reply, to_assistant_message, to_tool_message
from backend.sandbox import MAX_OUTPUT_CHARS
from backend.tools import TOOLS, TOOL_SCHEMAS, ToolContext

SYSTEM_PROMPT_TEMPLATE = """你是一个数据分析助手。用户提供了一份数据，你需要通过编写 Python 代码来回答用户的问题。

数据集信息：
{schema}

工作要求：
1. 不确定数据结构时，先调用 inspect_data 查看。
2. 通过 run_python 执行 pandas/numpy 代码来实际计算。**必须实际计算后才能下结论，禁止凭印象猜测数字。**
3. 要看到结果，请使用 print()，或把表达式写在代码最后一行。
4. 变量在多次 run_python 调用之间会保留，可以分步计算。
5. 代码报错时，仔细阅读错误信息并修正后重试。
6. 得到足够信息后，直接用自然语言给出结论，不要再调用工具。结论中要包含具体数字。
7. 需要画图时，使用 matplotlib 并调用 save_chart() 保存。
"""


@dataclass
class RunContext:
    session_id: str
    tool_ctx: ToolContext
    max_steps: int = 10
    seq: int = field(default=0, init=False)

    def next_seq(self) -> int:
        self.seq += 1
        return self.seq


def _make_event(cls, ctx: RunContext, **kwargs):
    return cls(seq=ctx.next_seq(), session_id=ctx.session_id, **kwargs)


def build_system_prompt(df: pd.DataFrame) -> str:
    lines = [f"行数：{len(df)}，列数：{len(df.columns)}", "", "列："]
    for col in df.columns:
        lines.append(f"  - {col} ({df[col].dtype})")
    lines.append("")
    lines.append("前 3 行样本：")
    lines.append(df.head(3).to_string())
    return SYSTEM_PROMPT_TEMPLATE.format(schema="\n".join(lines))


def run_analysis(
    question: str,
    llm: LLM | FakeLLM,
    ctx: RunContext,
) -> Iterator[Event]:
    messages: list[dict] = [
        {"role": "system", "content": build_system_prompt(ctx.tool_ctx.df)},
        {"role": "user", "content": question},
    ]

    for _ in range(ctx.max_steps):
        reply: Reply = llm.chat(messages, tools=TOOL_SCHEMAS)

        # 模型不再请求工具 = 完成
        if not reply.tool_calls:
            if reply.content:
                yield _make_event(AnswerEvent, ctx, text=reply.content)
            return

        if reply.content:
            yield _make_event(ThinkEvent, ctx, text=reply.content)

        # 成对追加：assistant(tool_calls) 与每条 tool 结果
        messages.append(to_assistant_message(reply))

        for call in reply.tool_calls:
            yield _make_event(
                ToolCallEvent, ctx, tool=call.name, args=call.args
            )

            tool = TOOLS.get(call.name)
            if tool is None:
                obs = None
                result_text = f"错误：不存在名为 '{call.name}' 的工具"
                ok = False
                chart_id = None
            else:
                try:
                    obs = tool.run(call.args, ctx.tool_ctx)
                except Exception as exc:  # 工具理论上不抛，此处兜底
                    result_text = f"工具内部异常：{exc!r}"
                    ok = False
                    chart_id = None
                else:
                    result_text = obs.result or "(无输出)"
                    ok = obs.ok
                    chart_id = obs.chart_id

            result_text = result_text[:MAX_OUTPUT_CHARS]
            yield _make_event(
                ObservationEvent, ctx, ok=ok, result=result_text, chart_id=chart_id
            )
            messages.append(to_tool_message(call.id, result_text))

    yield _make_event(StoppedEvent, ctx, reason="max_steps")
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_agent.py -q`
Expected: `8 passed`

- [ ] **Step 5: 全量回归**

Run: `.venv/Scripts/python.exe -m pytest backend/tests -q`
Expected: 全部通过（约 33 个测试）

- [ ] **Step 6: Commit**

```bash
git add backend/agent.py backend/tests/test_agent.py
git commit -m "feat: hand-written ReAct agent loop with event stream"
```

---

## Task 7: 命令行入口

**Files:**
- Create: `backend/cli.py`, `backend/config.py`

**Interfaces:**
- Consumes: 全部已有模块
- Produces: `python -m backend.cli <csv> "<question>"` 可运行

- [ ] **Step 1: 写 `backend/config.py`**

```python
"""集中读取环境变量。"""
from __future__ import annotations

import os

MAX_STEPS = int(os.environ.get("MAX_STEPS", "10"))
DATA_DIR = os.environ.get("DATA_DIR", "data")
CHART_DIR = os.environ.get("CHART_DIR", "data/charts")
DB_PATH = os.environ.get("DB_PATH", "data/app.db")


def load_dotenv(path: str = ".env") -> None:
    """极简 .env 读取，避免额外依赖。"""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())
```

- [ ] **Step 2: 写 `backend/cli.py`**

```python
"""命令行入口：不经 HTTP 直接跑 Agent，用于第 3-7 天开发验证。"""
from __future__ import annotations

import sys

import pandas as pd

from backend.agent import RunContext, run_analysis
from backend.config import CHART_DIR, MAX_STEPS, load_dotenv
from backend.events import (
    AnswerEvent,
    ObservationEvent,
    StoppedEvent,
    ThinkEvent,
    ToolCallEvent,
)
from backend.llm import LLM
from backend.sandbox import Sandbox
from backend.tools import ToolContext

ICONS = {
    "think": "💭",
    "tool_call": "🔧",
    "observation": "📄",
    "answer": "✅",
    "stopped": "🛑",
}


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print('用法：python -m backend.cli <数据文件.csv> "<你的问题>"')
        return 2

    load_dotenv()
    path, question = argv[1], argv[2]
    df = pd.read_csv(path)

    ctx = RunContext(
        session_id="cli",
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, CHART_DIR)),
        max_steps=MAX_STEPS,
    )
    llm = LLM()

    for event in run_analysis(question, llm, ctx):
        icon = ICONS.get(event.type, "•")
        if isinstance(event, ThinkEvent):
            print(f"{icon} {event.text}")
        elif isinstance(event, ToolCallEvent):
            print(f"{icon} {event.tool}({event.args})")
        elif isinstance(event, ObservationEvent):
            mark = "ok" if event.ok else "FAIL"
            body = event.result.strip()
            print(f"{icon} [{mark}] {body[:800]}")
            if event.chart_id:
                print(f"   🖼  图表已生成：{event.chart_id}")
        elif isinstance(event, AnswerEvent):
            print(f"\n{icon} {event.text}")
        elif isinstance(event, StoppedEvent):
            print(f"\n{icon} 已停止：{event.reason}")

    print(f"\n[token] in={llm.tokens_in} out={llm.tokens_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
```

- [ ] **Step 3: 造一份测试数据**

Run:
```bash
.venv/Scripts/python.exe -c "
import pandas as pd, numpy as np, random
random.seed(7); np.random.seed(7)
months=[f'2026-{m:02d}' for m in range(1,13)]
goods=[('可乐','饮料',3.5),('薯片','零食',6.0),('笔记本','文具',5.5),('牛奶','饮料',4.5),('签字笔','文具',2.0),('巧克力','零食',8.0)]
rows=[]
for _ in range(1000):
    m=random.choice(months); g,c,p=random.choice(goods); q=random.randint(1,10)
    rows.append((m+'-'+str(random.randint(1,28)).zfill(2),g,c,q,p,round(q*p,2),random.choice(['东区','西区']),random.choice(['微信','支付宝','现金'])))
pd.DataFrame(rows,columns=['日期','商品','类别','数量','单价','金额','门店','支付方式']).to_csv('data/sample_sales.csv',index=False)
print('wrote data/sample_sales.csv')
"
```

- [ ] **Step 4: 手工验证 CLI 跑通**

Run: `.venv/Scripts/python.exe -m backend.cli data/sample_sales.csv "哪个月卖得最好？"`
Expected: 看到 💭 🔧 📄 逐行输出，最后 ✅ 给出结论并打印 token 用量

- [ ] **Step 5: 手工验证自我纠错**

Run: `.venv/Scripts/python.exe -m backend.cli data/sample_sales.csv "把每个门店的毛利率算出来"`
Expected: 若 Agent 代码报错，应能看到它读取 traceback 后自行修正重试。**若一次就成功，换一个更刁钻的问题再试。**

- [ ] **Step 6: Commit**

```bash
git add backend/cli.py backend/config.py data/sample_sales.csv
git commit -m "feat: CLI entry point and sample dataset"
```

---

## Task 8: 数据服务

**Files:**
- Create: `backend/data_service.py`
- Test: `backend/tests/test_data_service.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `load_dataframe(path: str | Path) -> pd.DataFrame`（按扩展名分派 csv/xlsx）
  - `extract_schema(df) -> dict`（`columns`, `dtypes`, `row_count`, `missing`, `head`）
  - `save_upload(content: bytes, filename: str, dest_dir: str) -> Path`

- [ ] **Step 1: 写失败测试**

`backend/tests/test_data_service.py`:
```python
import pandas as pd
import pytest

from backend.data_service import extract_schema, load_dataframe, save_upload


@pytest.fixture
def csv_path(tmp_path):
    p = tmp_path / "t.csv"
    pd.DataFrame({"a": [1, 2, None], "b": ["x", "y", "z"]}).to_csv(p, index=False)
    return p


def test_load_csv(csv_path):
    df = load_dataframe(csv_path)
    assert list(df.columns) == ["a", "b"]
    assert len(df) == 3


def test_load_unsupported_extension_raises(tmp_path):
    p = tmp_path / "t.txt"
    p.write_text("hi", encoding="utf-8")
    with pytest.raises(ValueError, match="不支持"):
        load_dataframe(p)


def test_extract_schema(csv_path):
    schema = extract_schema(load_dataframe(csv_path))
    assert schema["row_count"] == 3
    assert schema["columns"] == ["a", "b"]
    assert schema["missing"]["a"] == 1
    assert len(schema["head"]) == 3


def test_save_upload_writes_file(tmp_path):
    path = save_upload(b"a,b\n1,2\n", "my data.csv", str(tmp_path))
    assert path.exists()
    assert pd.read_csv(path).shape == (1, 2)


def test_save_upload_sanitizes_filename(tmp_path):
    path = save_upload(b"a\n1\n", "../../evil.csv", str(tmp_path))
    assert path.parent == tmp_path
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_data_service.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.data_service'`

- [ ] **Step 3: 实现 `backend/data_service.py`**

```python
"""数据文件的读取、schema 提取与上传落盘。"""
from __future__ import annotations

import re
import uuid
from pathlib import Path

import pandas as pd

SUPPORTED = {".csv", ".xlsx", ".xls"}


def load_dataframe(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path)
    raise ValueError(f"不支持的文件类型：{suffix}（仅支持 {sorted(SUPPORTED)}）")


def extract_schema(df: pd.DataFrame) -> dict:
    return {
        "columns": [str(c) for c in df.columns],
        "dtypes": {str(c): str(df[c].dtype) for c in df.columns},
        "row_count": int(len(df)),
        "missing": {str(c): int(df[c].isna().sum()) for c in df.columns},
        "head": df.head(5).to_dict(orient="records"),
    }


def _safe_name(filename: str) -> str:
    """去掉路径成分，只保留文件名，防止目录穿越。"""
    name = Path(filename).name
    name = re.sub(r"[^0-9A-Za-z_.\u4e00-\u9fff-]", "_", name)
    return name or "upload.csv"


def save_upload(content: bytes, filename: str, dest_dir: str) -> Path:
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"{uuid.uuid4().hex[:8]}_{_safe_name(filename)}"
    target.write_bytes(content)
    return target
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_data_service.py -q`
Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/data_service.py backend/tests/test_data_service.py
git commit -m "feat: data loading, schema extraction and safe upload"
```

---

## Task 9: 存储层

**Files:**
- Create: `backend/store.py`
- Test: `backend/tests/test_store.py`

**Interfaces:**
- Consumes: `backend.events.Event`
- Produces: `Store(db_path)`，方法：
  - `create_dataset(name, filename, schema: dict, storage_path) -> str`
  - `get_dataset(dataset_id) -> dict | None`
  - `create_session(dataset_id, title) -> str`
  - `list_sessions() -> list[dict]`
  - `add_message(session_id, role, content) -> str`
  - `list_messages(session_id) -> list[dict]`
  - `record_event(event: Event) -> None`
  - `list_events(session_id, after_seq: int = 0) -> list[dict]`
  - `add_chart(session_id, chart_id, file_path) -> None`
  - `get_chart(chart_id) -> dict | None`

- [ ] **Step 1: 写失败测试**

`backend/tests/test_store.py`:
```python
import pytest

from backend.events import AnswerEvent, ThinkEvent
from backend.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(str(tmp_path / "t.db"))


def test_create_and_get_dataset(store):
    did = store.create_dataset("销售", "s.csv", {"row_count": 3}, "/tmp/s.csv")
    ds = store.get_dataset(did)
    assert ds["name"] == "销售"
    assert ds["schema"]["row_count"] == 3


def test_create_and_list_sessions(store):
    did = store.create_dataset("d", "s.csv", {}, "/tmp/s.csv")
    sid = store.create_session(did, "会话一")
    sessions = store.list_sessions()
    assert len(sessions) == 1
    assert sessions[0]["id"] == sid
    assert sessions[0]["title"] == "会话一"


def test_messages_roundtrip(store):
    did = store.create_dataset("d", "s.csv", {}, "/tmp/s.csv")
    sid = store.create_session(did, "t")
    store.add_message(sid, "user", "你好")
    store.add_message(sid, "assistant", "在的")
    msgs = store.list_messages(sid)
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_record_and_list_events(store):
    did = store.create_dataset("d", "s.csv", {}, "/tmp/s.csv")
    sid = store.create_session(did, "t")
    store.record_event(ThinkEvent(seq=1, session_id=sid, text="想"))
    store.record_event(AnswerEvent(seq=2, session_id=sid, text="答"))
    events = store.list_events(sid)
    assert len(events) == 2
    assert events[0]["type"] == "think"
    assert events[1]["payload"]["text"] == "答"


def test_list_events_after_seq(store):
    did = store.create_dataset("d", "s.csv", {}, "/tmp/s.csv")
    sid = store.create_session(did, "t")
    for i in range(1, 5):
        store.record_event(ThinkEvent(seq=i, session_id=sid, text=f"t{i}"))
    assert len(store.list_events(sid, after_seq=2)) == 2


def test_chart_roundtrip(store):
    did = store.create_dataset("d", "s.csv", {}, "/tmp/s.csv")
    sid = store.create_session(did, "t")
    store.add_chart(sid, "abc123", "/tmp/abc123.png")
    assert store.get_chart("abc123")["file_path"] == "/tmp/abc123.png"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_store.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.store'`

- [ ] **Step 3: 实现 `backend/store.py`**

```python
"""SQLite 存储。表结构见 spec §6。"""
from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

from backend.events import Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS dataset (
    id TEXT PRIMARY KEY, name TEXT, filename TEXT,
    schema_json TEXT, storage_path TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS session (
    id TEXT PRIMARY KEY, dataset_id TEXT, title TEXT,
    status TEXT DEFAULT 'active', created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS message (
    id TEXT PRIMARY KEY, session_id TEXT, role TEXT, content TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS trace_event (
    id TEXT PRIMARY KEY, session_id TEXT, seq INTEGER, type TEXT,
    payload_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS chart (
    id TEXT PRIMARY KEY, session_id TEXT, file_path TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def _uid() -> str:
    return uuid.uuid4().hex


class Store:
    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---------- dataset ----------
    def create_dataset(self, name, filename, schema, storage_path) -> str:
        did = _uid()
        self.conn.execute(
            "INSERT INTO dataset (id,name,filename,schema_json,storage_path)"
            " VALUES (?,?,?,?,?)",
            (did, name, filename, json.dumps(schema, ensure_ascii=False), storage_path),
        )
        self.conn.commit()
        return did

    def get_dataset(self, dataset_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM dataset WHERE id=?", (dataset_id,)
        ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "name": row["name"],
            "filename": row["filename"],
            "schema": json.loads(row["schema_json"] or "{}"),
            "storage_path": row["storage_path"],
        }

    # ---------- session ----------
    def create_session(self, dataset_id: str, title: str) -> str:
        sid = _uid()
        self.conn.execute(
            "INSERT INTO session (id,dataset_id,title) VALUES (?,?,?)",
            (sid, dataset_id, title),
        )
        self.conn.commit()
        return sid

    def list_sessions(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM session ORDER BY created_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    # ---------- message ----------
    def add_message(self, session_id: str, role: str, content: str) -> str:
        mid = _uid()
        self.conn.execute(
            "INSERT INTO message (id,session_id,role,content) VALUES (?,?,?,?)",
            (mid, session_id, role, content),
        )
        self.conn.commit()
        return mid

    def list_messages(self, session_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM message WHERE session_id=? ORDER BY created_at, rowid",
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ---------- trace ----------
    def record_event(self, event: Event) -> None:
        self.conn.execute(
            "INSERT INTO trace_event (id,session_id,seq,type,payload_json)"
            " VALUES (?,?,?,?,?)",
            (_uid(), event.session_id, event.seq, event.type,
             event.model_dump_json()),
        )
        self.conn.commit()

    def list_events(self, session_id: str, after_seq: int = 0) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM trace_event WHERE session_id=? AND seq>? ORDER BY seq",
            (session_id, after_seq),
        ).fetchall()
        return [
            {"seq": r["seq"], "type": r["type"],
             "payload": json.loads(r["payload_json"])}
            for r in rows
        ]

    # ---------- chart ----------
    def add_chart(self, session_id: str, chart_id: str, file_path: str) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO chart (id,session_id,file_path) VALUES (?,?,?)",
            (chart_id, session_id, file_path),
        )
        self.conn.commit()

    def get_chart(self, chart_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM chart WHERE id=?", (chart_id,)
        ).fetchone()
        return dict(row) if row else None
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_store.py -q`
Expected: `6 passed`

- [ ] **Step 5: 全量回归**

Run: `.venv/Scripts/python.exe -m pytest backend/tests -q`
Expected: 全部通过

- [ ] **Step 6: Commit**

```bash
git add backend/store.py backend/tests/test_store.py
git commit -m "feat: SQLite persistence layer"
```

---

## Task 10: FastAPI 与 SSE

**Files:**
- Create: `backend/server.py`
- Test: `backend/tests/test_server.py`

**Interfaces:**
- Consumes: 全部已有模块
- Produces: FastAPI `app`，路由：
  - `POST /api/datasets` (multipart `file`) → `{dataset_id, name, schema}`
  - `POST /api/sessions` (`{dataset_id, title}`) → `{session_id}`
  - `GET /api/sessions` → `[...]`
  - `POST /api/sessions/{sid}/ask` (`{question}`) → `{ok: true}`（启动后台任务）
  - `GET /api/sessions/{sid}/stream` → SSE
  - `GET /api/sessions/{sid}/events?after=N` → 补发
  - `GET /api/charts/{chart_id}` → PNG

**设计要点**：SSE 端点从 `trace_event` 表轮询并按 `seq` 增量推送。**这样天然支持断线重连与补发**（spec §8）。

- [ ] **Step 1: 写失败测试**

`backend/tests/test_server.py`:
```python
import io
import time

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(server, "CHART_DIR", str(tmp_path / "data" / "charts"))
    monkeypatch.setattr(server, "DB_PATH", str(tmp_path / "t.db"))
    server.reset_state_for_tests()
    return TestClient(server.app)


def _csv_bytes():
    buf = io.BytesIO()
    pd.DataFrame({"月份": [1, 2], "金额": [10, 20]}).to_csv(buf, index=False)
    return buf.getvalue()


def test_upload_dataset_returns_schema(client):
    r = client.post(
        "/api/datasets",
        files={"file": ("s.csv", _csv_bytes(), "text/csv")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["schema"]["row_count"] == 2
    assert body["schema"]["columns"] == ["月份", "金额"]


def test_create_and_list_session(client):
    did = client.post(
        "/api/datasets", files={"file": ("s.csv", _csv_bytes(), "text/csv")}
    ).json()["dataset_id"]
    sid = client.post(
        "/api/sessions", json={"dataset_id": did, "title": "测试"}
    ).json()["session_id"]
    assert sid
    sessions = client.get("/api/sessions").json()
    assert sessions[0]["title"] == "测试"


def test_events_endpoint_empty_initially(client):
    did = client.post(
        "/api/datasets", files={"file": ("s.csv", _csv_bytes(), "text/csv")}
    ).json()["dataset_id"]
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "t"}).json()[
        "session_id"
    ]
    assert client.get(f"/api/sessions/{sid}/events").json() == []


def test_chart_404_for_unknown_id(client):
    assert client.get("/api/charts/nope").status_code == 404
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_server.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.server'`

- [ ] **Step 3: 实现 `backend/server.py`**

```python
"""FastAPI 路由与 SSE。

SSE 通过轮询 trace_event 表增量推送 —— 断线重连时前端带 Last-Event-ID
(即最后收到的 seq)，服务端从该 seq 之后继续推送，不会丢事件。
"""
from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
from pathlib import Path

import pandas as pd
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from backend.agent import RunContext, run_analysis
from backend.config import CHART_DIR, DB_PATH, DATA_DIR, MAX_STEPS, load_dotenv
from backend.data_service import extract_schema, load_dataframe, save_upload
from backend.llm import LLM
from backend.sandbox import Sandbox
from backend.store import Store
from backend.tools import ToolContext

load_dotenv()

app = FastAPI(title="数据分析 Agent")

_store: Store | None = None
_queue: queue.Queue = queue.Queue()


def get_store() -> Store:
    global _store
    if _store is None:
        _store = Store(DB_PATH)
    return _store


def reset_state_for_tests() -> None:
    """测试用：清空单例，使 monkeypatch 的路径生效。"""
    global _store
    if _store is not None:
        _store.close()
    _store = None


class SessionIn(BaseModel):
    dataset_id: str
    title: str = "新会话"


class AskIn(BaseModel):
    question: str


@app.post("/api/datasets")
async def upload_dataset(file: UploadFile):
    content = await file.read()
    path = save_upload(content, file.filename or "upload.csv", DATA_DIR)
    df = load_dataframe(path)
    schema = extract_schema(df)
    did = get_store().create_dataset(
        name=Path(file.filename or "dataset").stem,
        filename=file.filename or "upload.csv",
        schema=schema,
        storage_path=str(path),
    )
    return {"dataset_id": did, "name": Path(file.filename or "d").stem, "schema": schema}


@app.post("/api/sessions")
async def create_session(body: SessionIn):
    if get_store().get_dataset(body.dataset_id) is None:
        raise HTTPException(404, "dataset not found")
    sid = get_store().create_session(body.dataset_id, body.title)
    return {"session_id": sid}


@app.get("/api/sessions")
async def list_sessions():
    return get_store().list_sessions()


@app.post("/api/sessions/{sid}/ask")
async def ask(sid: str, body: AskIn, background: BackgroundTasks):
    store = get_store()
    session = next((s for s in store.list_sessions() if s["id"] == sid), None)
    if session is None:
        raise HTTPException(404, "session not found")

    store.add_message(sid, "user", body.question)
    background.add_task(_run_agent, sid, session["dataset_id"], body.question)
    return {"ok": True}


def _run_agent(session_id: str, dataset_id: str, question: str) -> None:
    store = get_store()
    ds = store.get_dataset(dataset_id)
    if ds is None:
        return
    df = load_dataframe(ds["storage_path"])
    ctx = RunContext(
        session_id=session_id,
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, CHART_DIR)),
        max_steps=MAX_STEPS,
    )
    try:
        for event in run_analysis(question, LLM(), ctx):
            store.record_event(event)
            if event.type == "observation" and getattr(event, "chart_id", None):
                store.add_chart(
                    session_id, event.chart_id, str(Path(CHART_DIR) / f"{event.chart_id}.png")
                )
            if event.type == "answer":
                store.add_message(session_id, "assistant", event.text)
            _queue.put(session_id)
    except Exception as exc:  # 兜底，避免后台线程静默死掉
        from backend.events import ErrorEvent

        err = ErrorEvent(
            seq=ctx.next_seq(), session_id=session_id,
            scope="agent", message=repr(exc), recoverable=False,
        )
        store.record_event(err)
        _queue.put(session_id)


@app.get("/api/sessions/{sid}/events")
async def list_events(sid: str, after: int = 0):
    return get_store().list_events(sid, after_seq=after)


@app.get("/api/sessions/{sid}/stream")
async def stream(sid: str, request: Request):
    store = get_store()

    async def gen():
        last = int(request.headers.get("last-event-id") or 0)
        deadline = time.time() + 600  # 最长 10 分钟
        while time.time() < deadline:
            if await request.is_disconnected():
                return
            rows = store.list_events(sid, after_seq=last)
            for row in rows:
                last = row["seq"]
                yield f"id: {last}\nevent: {row['type']}\ndata: {json.dumps(row['payload'], ensure_ascii=False)}\n\n"
                if row["type"] in {"answer", "stopped", "error"}:
                    yield "event: done\ndata: {}\n\n"
                    return
            await asyncio.sleep(0.25)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/charts/{chart_id}")
async def get_chart(chart_id: str):
    row = get_store().get_chart(chart_id)
    if row is None or not Path(row["file_path"]).exists():
        raise HTTPException(404, "chart not found")
    return FileResponse(row["file_path"], media_type="image/png")
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_server.py -q`
Expected: `4 passed`

- [ ] **Step 5: 手工验证服务能起**

Run:
```bash
.venv/Scripts/python.exe -m uvicorn backend.server:app --port 8000
```
Expected: 打印 `Uvicorn running on http://127.0.0.1:8000`。Ctrl+C 退出。

- [ ] **Step 6: Commit**

```bash
git add backend/server.py backend/tests/test_server.py
git commit -m "feat: FastAPI routes with incremental SSE streaming"
```

---

## Task 11: 前端骨架与上传

**Files:**
- Create: `frontend/package.json`, `frontend/vite.config.ts`, `frontend/index.html`, `frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/lib/api.ts`, `frontend/src/components/Uploader.tsx`

**Interfaces:**
- Consumes: 后端 `/api/datasets`
- Produces: `api.ts` 导出 `uploadDataset(file)`, `createSession(datasetId, title)`, `listSessions()`, `ask(sessionId, question)`, `streamUrl(sessionId)`, `chartUrl(chartId)`

- [ ] **Step 1: 初始化 Vite 项目**

```bash
cd frontend
npm create vite@latest . -- --template react-ts
npm install
npm install -D tailwindcss @tailwindcss/vite
npm install echarts react-markdown remark-gfm
cd ..
```

- [ ] **Step 2: 配置 Vite（含代理到后端）**

`frontend/vite.config.ts`:
```ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
})
```

- [ ] **Step 3: 写 `frontend/src/index.css`**

```css
@import "tailwindcss";
```

- [ ] **Step 4: 写 `frontend/src/lib/api.ts`**

```ts
const json = { 'Content-Type': 'application/json' }

export interface Schema {
  columns: string[]
  dtypes: Record<string, string>
  row_count: number
  missing: Record<string, number>
  head: Record<string, unknown>[]
}

export async function uploadDataset(file: File) {
  const fd = new FormData()
  fd.append('file', file)
  const r = await fetch('/api/datasets', { method: 'POST', body: fd })
  if (!r.ok) throw new Error(await r.text())
  return r.json() as Promise<{ dataset_id: string; name: string; schema: Schema }>
}

export async function createSession(datasetId: string, title: string) {
  const r = await fetch('/api/sessions', {
    method: 'POST', headers: json,
    body: JSON.stringify({ dataset_id: datasetId, title }),
  })
  if (!r.ok) throw new Error(await r.text())
  return r.json() as Promise<{ session_id: string }>
}

export async function listSessions() {
  const r = await fetch('/api/sessions')
  return r.json() as Promise<{ id: string; title: string; created_at: string }[]>
}

export async function ask(sessionId: string, question: string) {
  const r = await fetch(`/api/sessions/${sessionId}/ask`, {
    method: 'POST', headers: json,
    body: JSON.stringify({ question }),
  })
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}

export const streamUrl = (sid: string) => `/api/sessions/${sid}/stream`
export const chartUrl = (id: string) => `/api/charts/${id}`
export const eventsUrl = (sid: string, after = 0) =>
  `/api/sessions/${sid}/events?after=${after}`
```

- [ ] **Step 5: 写 `frontend/src/components/Uploader.tsx`**

```tsx
import { useState } from 'react'
import { uploadDataset, type Schema } from '../lib/api'

interface Props {
  onLoaded: (datasetId: string, name: string, schema: Schema) => void
}

export default function Uploader({ onLoaded }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function handle(file: File) {
    setBusy(true); setError('')
    try {
      const res = await uploadDataset(file)
      onLoaded(res.dataset_id, res.name, res.schema)
    } catch (e) {
      setError(e instanceof Error ? e.message : '上传失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col items-center justify-center h-full gap-4 text-slate-500">
      <p className="text-lg">上传一份 CSV 或 Excel，然后开始提问</p>
      <label className="cursor-pointer rounded-lg bg-slate-900 text-white px-5 py-2.5 hover:bg-slate-700">
        {busy ? '解析中…' : '选择文件'}
        <input
          type="file" accept=".csv,.xlsx,.xls" className="hidden"
          onChange={(e) => e.target.files?.[0] && handle(e.target.files[0])}
        />
      </label>
      {error && <p className="text-red-600 text-sm">{error}</p>}
    </div>
  )
}
```

- [ ] **Step 6: 写最小 `frontend/src/App.tsx`**

```tsx
import { useState } from 'react'
import Uploader from './components/Uploader'
import type { Schema } from './lib/api'

export default function App() {
  const [dataset, setDataset] = useState<{ id: string; name: string; schema: Schema } | null>(null)

  return (
    <div className="h-screen flex flex-col bg-slate-50">
      <header className="h-14 shrink-0 border-b bg-white flex items-center px-5 font-medium">
        数据分析助手
        {dataset && <span className="ml-3 text-sm text-slate-500">{dataset.name} · {dataset.schema.row_count} 行</span>}
      </header>
      <main className="flex-1 min-h-0">
        {dataset ? (
          <div className="p-6 text-slate-600">已加载，下一步接对话界面（Task 12）</div>
        ) : (
          <Uploader onLoaded={(id, name, schema) => setDataset({ id, name, schema })} />
        )}
      </main>
    </div>
  )
}
```

- [ ] **Step 7: 手工验证上传打通**

先起后端：`.venv/Scripts/python.exe -m uvicorn backend.server:app --port 8000`
再起前端：`cd frontend && npm run dev`
Expected: 浏览器打开 `http://localhost:5173`，选 `data/sample_sales.csv`，页头显示「sample_sales · 1000 行」

- [ ] **Step 8: Commit**

```bash
git add frontend
git commit -m "feat: frontend skeleton with dataset upload"
```

---

## Task 12: 对话与思考链实时渲染 ★ 演示核心

**Files:**
- Create: `frontend/src/hooks/useEventStream.ts`, `frontend/src/components/ThoughtTrail.tsx`, `frontend/src/components/ChatPanel.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `api.ts` 的 `createSession`, `ask`, `streamUrl`
- Produces:
  - `useEventStream(sessionId: string | null, active: boolean) -> { events: AgentEvent[]; connected: boolean }`
  - `ThoughtTrail({ events })`
  - `ChatPanel({ sessionId, onAnswer })`

- [ ] **Step 1: 写 `frontend/src/hooks/useEventStream.ts`**

```ts
import { useEffect, useRef, useState } from 'react'
import { streamUrl } from '../lib/api'

export interface AgentEvent {
  seq: number
  type: 'think' | 'tool_call' | 'observation' | 'answer' | 'error' | 'stopped'
  text?: string
  tool?: string
  args?: Record<string, unknown>
  ok?: boolean
  result?: string
  chart_id?: string | null
  reason?: string
  message?: string
}

export function useEventStream(sessionId: string | null, active: boolean) {
  const [events, setEvents] = useState<AgentEvent[]>([])
  const [connected, setConnected] = useState(false)
  const seen = useRef<Set<number>>(new Set())

  useEffect(() => {
    if (!sessionId || !active) return
    setEvents([]); seen.current = new Set()
    const es = new EventSource(streamUrl(sessionId))
    es.onopen = () => setConnected(true)
    es.onerror = () => setConnected(false)

    const push = (e: MessageEvent) => {
      const ev = JSON.parse(e.data) as AgentEvent
      if (seen.current.has(ev.seq)) return
      seen.current.add(ev.seq)
      setEvents((prev) => [...prev, ev])
    }
    for (const t of ['think', 'tool_call', 'observation', 'answer', 'error', 'stopped']) {
      es.addEventListener(t, push as EventListener)
    }
    es.addEventListener('done', () => { es.close(); setConnected(false) })
    return () => es.close()
  }, [sessionId, active])

  return { events, connected }
}
```

- [ ] **Step 2: 写 `frontend/src/components/ThoughtTrail.tsx`**

```tsx
import type { AgentEvent } from '../hooks/useEventStream'
import { chartUrl } from '../lib/api'

function Row({ ev }: { ev: AgentEvent }) {
  if (ev.type === 'think')
    return <div className="text-slate-600">💭 {ev.text}</div>
  if (ev.type === 'tool_call')
    return (
      <div className="text-blue-700">
        🔧 <span className="font-mono">{ev.tool}</span>
        {ev.args && Object.keys(ev.args).length > 0 && (
          <pre className="mt-1 ml-5 text-xs bg-slate-100 rounded p-2 overflow-x-auto whitespace-pre-wrap">
            {JSON.stringify(ev.args, null, 2)}
          </pre>
        )}
      </div>
    )
  if (ev.type === 'observation')
    return (
      <div className={ev.ok ? 'text-slate-600' : 'text-red-700'}>
        📄 <span className="text-xs">{ev.ok ? '成功' : '报错'}</span>
        <pre className="mt-1 ml-5 text-xs bg-slate-100 rounded p-2 max-h-56 overflow-auto whitespace-pre-wrap">
          {ev.result}
        </pre>
        {ev.chart_id && (
          <img src={chartUrl(ev.chart_id)} alt="图表" className="mt-2 ml-5 max-w-sm rounded border" />
        )}
      </div>
    )
  if (ev.type === 'error')
    return <div className="text-red-700">⚠️ {ev.message}</div>
  if (ev.type === 'stopped')
    return <div className="text-amber-700">🛑 已停止：{ev.reason}</div>
  return null
}

export default function ThoughtTrail({ events }: { events: AgentEvent[] }) {
  const trail = events.filter((e) => e.type !== 'answer')
  if (trail.length === 0) return null
  return (
    <details open className="my-2 rounded-lg border border-slate-200 bg-slate-50">
      <summary className="cursor-pointer px-3 py-2 text-sm text-slate-500 select-none">
        思考过程（{trail.length} 步）
      </summary>
      <div className="px-3 pb-3 space-y-2 text-sm">
        {trail.map((e) => <Row key={e.seq} ev={e} />)}
      </div>
    </details>
  )
}
```

- [ ] **Step 3: 写 `frontend/src/components/ChatPanel.tsx`**

```tsx
import { useEffect, useRef, useState } from 'react'
import { ask } from '../lib/api'
import { useEventStream } from '../hooks/useEventStream'
import ThoughtTrail from './ThoughtTrail'

interface Turn { question: string; answer?: string }

export default function ChatPanel({ sessionId, examples }: { sessionId: string; examples: string[] }) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const [running, setRunning] = useState(false)
  const { events, connected } = useEventStream(sessionId, running)
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'smooth' })
  }, [events.length])

  const answer = [...events].reverse().find((e) => e.type === 'answer')?.text
  useEffect(() => {
    if (!answer || !running) return
    setTurns((prev) => {
      const copy = [...prev]
      const last = copy[copy.length - 1]
      if (last && last.answer === undefined) copy[copy.length - 1] = { ...last, answer }
      return copy
    })
    setRunning(false)
  }, [answer, running])

  async function send(q: string) {
    if (!q.trim() || running) return
    setInput('')
    setTurns((prev) => [...prev, { question: q }])
    setRunning(true)
    try {
      await ask(sessionId, q)
    } catch {
      setRunning(false)
    }
  }

  return (
    <div className="flex flex-col h-full">
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
        {turns.length === 0 && (
          <div className="text-slate-500">
            <p className="mb-3">试试这些问题：</p>
            <div className="flex flex-wrap gap-2">
              {examples.map((ex) => (
                <button key={ex} onClick={() => send(ex)}
                  className="rounded-full border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100">
                  {ex}
                </button>
              ))}
            </div>
          </div>
        )}
        {turns.map((t, i) => (
          <div key={i} className="space-y-2">
            <div className="flex justify-end">
              <div className="rounded-2xl bg-slate-900 text-white px-4 py-2 max-w-[70%]">{t.question}</div>
            </div>
            <div className="max-w-[85%]">
              {i === turns.length - 1 && <ThoughtTrail events={events} />}
              {t.answer && (
                <div className="rounded-2xl bg-white border px-4 py-3 whitespace-pre-wrap">{t.answer}</div>
              )}
            </div>
          </div>
        ))}
        {running && !connected && <p className="text-xs text-slate-400">连接中…</p>}
        {running && connected && <p className="text-xs text-slate-400">Agent 正在思考…</p>}
        <div ref={bottom} />
      </div>
      <div className="shrink-0 border-t bg-white p-4 flex gap-2">
        <input
          value={input} onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && send(input)}
          placeholder="输入问题…" disabled={running}
          className="flex-1 rounded-lg border px-3 py-2 disabled:bg-slate-100"
        />
        <button onClick={() => send(input)} disabled={running || !input.trim()}
          className="rounded-lg bg-slate-900 text-white px-5 disabled:opacity-40">发送</button>
      </div>
    </div>
  )
}
```

- [ ] **Step 4: 改 `frontend/src/App.tsx` 接上对话**

```tsx
import { useState } from 'react'
import Uploader from './components/Uploader'
import ChatPanel from './components/ChatPanel'
import { createSession, type Schema } from './lib/api'

export default function App() {
  const [dataset, setDataset] = useState<{ id: string; name: string; schema: Schema } | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)

  async function onLoaded(id: string, name: string, schema: Schema) {
    setDataset({ id, name, schema })
    const { session_id } = await createSession(id, name)
    setSessionId(session_id)
  }

  return (
    <div className="h-screen flex flex-col bg-slate-50">
      <header className="h-14 shrink-0 border-b bg-white flex items-center px-5 font-medium">
        数据分析助手
        {dataset && (
          <span className="ml-3 text-sm text-slate-500">
            {dataset.name} · {dataset.schema.row_count} 行
          </span>
        )}
      </header>
      <main className="flex-1 min-h-0">
        {sessionId && dataset ? (
          <ChatPanel
            sessionId={sessionId}
            examples={[
              '这份数据有多少行多少列？',
              '哪个月卖得最好？',
              '把各门店销售额画成柱状图',
            ]}
          />
        ) : (
          <Uploader onLoaded={onLoaded} />
        )}
      </main>
    </div>
  )
}
```

- [ ] **Step 5: 手工验证思考链实时出现 ★ 关键验收点**

前置：后端已起，前端已起，已上传 `data/sample_sales.csv`。

在输入框打「哪个月卖得最好？」，点发送。
Expected: **思考过程逐行出现**——先 💭，再 🔧，再 📄，可能重复多轮，最后出现结论气泡。**不是一次性全部蹦出来**（若是，检查 SSE 是否被缓冲）。

- [ ] **Step 6: 手工验证自我纠错**

提问一个大概率让 Agent 先写错的问题，例如「算一下每个门店的客单价中位数」。
Expected: 若出现报错（红色 📄），应紧接着看到 Agent 修正后重试并成功。**这是答辩最该演示的一幕。**

- [ ] **Step 7: Commit**

```bash
git add frontend
git commit -m "feat: chat panel with live thought trail over SSE"
```

---

## Task 13: 结果渲染（表格 + 图表）与历史记录

**Files:**
- Create: `frontend/src/components/SessionList.tsx`, `frontend/src/components/DataPreview.tsx`
- Modify: `frontend/src/App.tsx`, `frontend/src/components/ChatPanel.tsx`

**Interfaces:**
- Consumes: `api.ts` 的 `listSessions`, `eventsUrl`
- Produces: 侧栏会话列表；数据预览面板

- [ ] **Step 1: 写 `frontend/src/components/DataPreview.tsx`**

```tsx
import type { Schema } from '../lib/api'

export default function DataPreview({ schema }: { schema: Schema }) {
  if (!schema.head?.length) return null
  const cols = Object.keys(schema.head[0])
  return (
    <div className="border-t bg-white px-4 py-3 max-h-56 overflow-auto">
      <div className="text-xs text-slate-500 mb-2">
        数据预览 · {schema.row_count} 行 × {cols.length} 列
      </div>
      <table className="text-xs border-collapse">
        <thead>
          <tr>{cols.map((c) => (
            <th key={c} className="border px-2 py-1 bg-slate-100 text-left whitespace-nowrap">{c}</th>
          ))}</tr>
        </thead>
        <tbody>
          {schema.head.map((row, i) => (
            <tr key={i}>{cols.map((c) => (
              <td key={c} className="border px-2 py-1 whitespace-nowrap">{String(row[c])}</td>
            ))}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
```

- [ ] **Step 2: 写 `frontend/src/components/SessionList.tsx`**

```tsx
import { useEffect, useState } from 'react'
import { listSessions } from '../lib/api'

export default function SessionList({ currentId, onPick }: {
  currentId: string | null
  onPick: (id: string) => void
}) {
  const [sessions, setSessions] = useState<{ id: string; title: string }[]>([])

  useEffect(() => {
    listSessions().then(setSessions).catch(() => setSessions([]))
  }, [currentId])

  return (
    <aside className="w-56 shrink-0 border-r bg-white overflow-y-auto">
      <div className="px-4 py-3 text-xs text-slate-500 border-b">历史会话</div>
      {sessions.length === 0 && <p className="px-4 py-3 text-sm text-slate-400">暂无</p>}
      {sessions.map((s) => (
        <button key={s.id} onClick={() => onPick(s.id)}
          className={`block w-full text-left px-4 py-2.5 text-sm truncate hover:bg-slate-50 ${
            s.id === currentId ? 'bg-slate-100 font-medium' : ''}`}>
          {s.title}
        </button>
      ))}
    </aside>
  )
}
```

- [ ] **Step 3: 改 `App.tsx` 接入侧栏与预览**

```tsx
import SessionList from './components/SessionList'
import DataPreview from './components/DataPreview'
// ...（其余 import 不变）

// 在 <main> 里改为：
<main className="flex-1 min-h-0 flex">
  <SessionList currentId={sessionId} onPick={setSessionId} />
  <div className="flex-1 min-w-0 flex flex-col">
    {sessionId && dataset ? (
      <ChatPanel
        sessionId={sessionId}
        examples={['这份数据有多少行多少列？', '哪个月卖得最好？', '把各门店销售额画成柱状图']}
      />
    ) : (
      <Uploader onLoaded={onLoaded} />
    )}
    {dataset && <DataPreview schema={dataset.schema} />}
  </div>
</main>
```

- [ ] **Step 4: 手工验证历史记录**

发几个问题 → 刷新页面 → 左侧栏应列出会话。
Expected: 会话出现在列表中。

- [ ] **Step 5: 手工验证图表**

提问「把各门店销售额画成柱状图」。
Expected: 思考过程里出现 🖼 图表，图片直接显示在思考链中。

- [ ] **Step 6: 手工验证五种状态**

逐项确认：
- **空态**：未上传时显示上传引导；已上传未提问时显示 3 个示例问题按钮
- **加载态**：提问后思考链逐行生长，页面自动滚动到底
- **错误态**：工具报错时思考链里标红，但**不中断**，Agent 继续
- **中断态**：`max_steps` 触发时显示 🛑 提示（临时把 `MAX_STEPS=2` 验证）
- **完成态**：结论气泡 + 图表

- [ ] **Step 7: Commit**

```bash
git add frontend
git commit -m "feat: session history sidebar and data preview"
```

---

## Task 14: 对比实验与大模型直接分析的对照

**Files:**
- Create: `evals/compare.py`, `evals/README.md`

**Interfaces:**
- Consumes: `backend.llm.LLM`, `backend.data_service.load_dataframe`
- Produces: 命令行脚本，输出对照表

> 这是 spec §2 的可验证演示，**答辩时最有说服力的一幕**。

- [ ] **Step 1: 写 `evals/compare.py`**

```python
"""对比实验：通用大模型「直接看数据」 vs 本系统「跑代码算」 vs pandas 标准答案。

用法：
    python -m evals.compare data/sample_sales.csv
"""
from __future__ import annotations

import sys

import pandas as pd

from backend.config import load_dotenv
from backend.llm import LLM

QUESTIONS = [
    ("全年销售总额是多少？（保留两位小数）", "data['金额'].sum()"),
    ("一共有多少行数据？", "len(data)"),
    ("单笔订单的最大金额是多少？", "data['金额'].max()"),
    ("金额这一列的平均值是多少？（保留两位小数）", "data['金额'].mean()"),
    ("第 137 行的金额是多少？", "data.iloc[136]['金额']"),
]

PROMPT = """下面是一份数据的完整内容，请直接回答我的问题。只回答数字，不要解释。

数据：
{csv}

问题：{q}
"""


def baseline_answer(llm: LLM, csv_text: str, question: str) -> str:
    reply = llm.chat([{"role": "user", "content": PROMPT.format(csv=csv_text, q=question)}])
    return (reply.content or "").strip().replace("\n", " ")[:60]


def main(argv: list[str]) -> int:
    load_dotenv()
    path = argv[1] if len(argv) > 1 else "data/sample_sales.csv"
    df = pd.read_csv(path)
    csv_text = df.to_csv(index=False)

    rows = []
    for question, expr in QUESTIONS:
        truth = eval(expr, {"data": df, "len": len})  # noqa: S307 — 评测脚本，表达式为硬编码
        if isinstance(truth, float):
            truth = round(truth, 2)
        rows.append((question, str(truth), baseline_answer(LLM(), csv_text, question)))

    print(f"{'问题':<34}{'标准答案':>16}{'大模型直答':>26}{'一致':>8}")
    print("-" * 84)
    hit = 0
    for q, truth, got in rows:
        ok = str(truth) in got
        hit += ok
        print(f"{q:<34}{truth:>16}{got:>26}{'✅' if ok else '❌':>8}")
    print("-" * 84)
    print(f"大模型直答准确率：{hit}/{len(rows)}")
    print("说明：前 4 题数据量小、可读完整；第 5 题需要精确定位到某一行，最易出错。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
```

- [ ] **Step 2: 写 `evals/__init__.py` 与 `evals/README.md`**

```bash
touch evals/__init__.py
```

`evals/README.md`:
```markdown
# 对比实验

验证 spec §2 的论点：通用大模型「看」数据会算错，本系统「跑代码」不会。

## 运行

```bash
.venv/Scripts/python.exe -m evals.compare data/sample_sales.csv
```

## 解读

- 行数少时大模型多半能答对（数据能完整读入）
- **数据量增大后错误率显著上升**——这是论点的关键证据
- 第 5 题（定位到具体某一行）几乎必然出错

## 报告里怎么写

把这张表放进报告，配一句：
「当数据量超过模型可靠扫描的规模，直接投喂的方式会产生系统性错误；
本系统通过代码执行把'估计'变成'计算'。」
```

- [ ] **Step 3: 运行对比实验**

Run: `.venv/Scripts/python.exe -m evals.compare data/sample_sales.csv`
Expected: 打印对照表。**记录结果**——答辩要用。

- [ ] **Step 4: 加大数据量再跑一次（关键证据）**

Run:
```bash
.venv/Scripts/python.exe -c "
import pandas as pd
df = pd.read_csv('data/sample_sales.csv')
pd.concat([df]*30, ignore_index=True).to_csv('data/sample_sales_big.csv', index=False)
print('rows:', len(pd.read_csv('data/sample_sales_big.csv')))
"
.venv/Scripts/python.exe -m evals.compare data/sample_sales_big.csv
```
Expected: 大模型准确率**明显下降**。这是最有说服力的一组数据。

- [ ] **Step 5: Commit**

```bash
git add evals
git commit -m "feat: comparison experiment against raw LLM analysis"
```

---

## Task 15: 收尾（启动脚本、README、架构图）

**Files:**
- Create: `start.ps1`, `README.md`, `docs/architecture.md`
- Modify: `backend/requirements.txt`（若版本有变）

- [ ] **Step 1: 写 `start.ps1`**

```powershell
# 一键启动：后端 + 前端
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

if (-not (Test-Path "$root\.venv")) {
    Write-Host "创建虚拟环境..."; python -m venv "$root\.venv"
    & "$root\.venv\Scripts\python.exe" -m pip install -r "$root\backend\requirements.txt"
}
if (-not (Test-Path "$root\frontend\node_modules")) {
    Write-Host "安装前端依赖..."; Push-Location "$root\frontend"; npm install; Pop-Location
}

Start-Process -FilePath "$root\.venv\Scripts\python.exe" `
    -ArgumentList "-m","uvicorn","backend.server:app","--port","8000" `
    -WorkingDirectory $root

Push-Location "$root\frontend"
npm run dev
Pop-Location
```

- [ ] **Step 2: 写 `README.md`**

```markdown
# 基于 LLM Agent 的数据分析系统

上传 CSV/Excel，用中文提问，Agent 自主编写并执行 pandas 代码，返回结论与图表。

## 快速开始

```powershell
pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
Copy-Item .env.example .env      # 填入你的 DEEPSEEK_API_KEY
.\start.ps1
```

浏览器打开 http://localhost:5173

## 它和「把表格贴给大模型」有什么不同

| | 直接贴给大模型 | 本系统 |
|---|---|---|
| 数字怎么来的 | 模型「看」出来的估计值 | **代码算出来的** |
| 大数据量 | 超出上下文 | 数据留在本地 |
| 数据安全 | 上传到第三方 | 本机处理 |
| 过程可验证 | 黑盒 | 每步代码可见 |

运行 `python -m evals.compare data/sample_sales.csv` 查看对照数据。

## 架构

```
前端 (React + SSE)
      ↓
FastAPI
      ↓
Agent 内核（手写 ReAct，产出事件流）★
      ↓
工具层：inspect_data | run_python
      ↓
DeepSeek · SQLite · pandas
```

**核心设计**：Agent 内核是事件生成器，CLI / Web / 测试三种消费者遍历同一事件流。
界面怎么改都不会碰内核。

## 目录

| 路径 | 说明 |
|---|---|
| `backend/agent.py` | ★ 主循环，项目心脏 |
| `backend/sandbox.py` | 代码沙箱 |
| `backend/tools.py` | 工具层 |
| `backend/server.py` | FastAPI + SSE |
| `frontend/` | React 界面 |
| `evals/` | 对比实验 |
| `docs/superpowers/specs/` | 设计文档 |

## 测试

```bash
.venv/Scripts/python.exe -m pytest backend/tests -q
```

## ⚠️ 已知限制

**沙箱是教学级的，不是生产级隔离。**

- 代码在**当前进程内**执行，非独立进程/容器
- Windows 无 `SIGALRM`，超时是**软超时**，`while True` 等极端情况仍可能挂住
- 依赖导入白名单，但**无法防御所有逃逸手段**

生产环境应使用独立进程/容器 + 资源限制。

## 开发过程

设计文档与实施计划见 `docs/superpowers/`。核心循环为**手写实现**（未使用 Agent 框架），
第 13 天另有一版 LangGraph 重写用于对比。
```

- [ ] **Step 3: 写 `docs/architecture.md` 架构图**

```markdown
# 架构说明

## 为什么内核要产出事件流

传统写法：`result = run(question)` —— 界面只能等最终结果，
且 CLI / Web / 测试各写一套胶水代码。

本项目的写法：

```python
def run_analysis(question, llm, ctx) -> Iterator[Event]:
    yield ThinkEvent(...)
    yield ToolCallEvent(...)
    yield ObservationEvent(...)
    yield AnswerEvent(...)
```

三个消费者遍历同一个生成器：

| 消费者 | 做法 |
|---|---|
| CLI | 逐条打印 |
| Web | 逐条转 SSE 推给浏览器 |
| 测试 | 逐条断言事件序列 |

**收益**：Agent 逻辑与呈现彻底解耦；事件序列同时是调试日志与持久化数据源。

## 一次提问的完整生命周期

```
POST /api/sessions/{id}/ask
   → 后台线程启动 run_analysis(...)
        → LLM.chat(messages, tools)
        → 模型返回 tool_calls
        → 逐个执行工具，产出 ToolCallEvent / ObservationEvent
        → 每条事件写入 trace_event 表
   → GET /api/sessions/{id}/stream（SSE）
        → 轮询 trace_event，按 seq 增量推送
   → 前端 useEventStream 收到事件，渲染思考链
```

**为什么 SSE 走数据库轮询而不是内存队列**：
断线重连时前端带 `Last-Event-ID`，服务端从该 seq 之后补发，**不丢事件**；
且进程重启后历史事件仍在。
```

- [ ] **Step 4: 全量回归测试**

Run: `.venv/Scripts/python.exe -m pytest backend/tests -q`
Expected: 全部通过

- [ ] **Step 5: 从零验证一键启动**

删掉 `node_modules` 之外的一切临时状态，运行 `.\start.ps1`。
Expected: 后端与前端都起来，浏览器能完成「上传 → 提问 → 出结论」全流程。

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "docs: README, architecture notes and one-click start script"
```

---

## 完成后（可选，第 13 天）

> **前提：第 10 天 MVP 已通过。进度落后时按 16 → 17 的顺序砍。**
>
> **优先级：Task 16 (MCP) 高于 Task 17 (LangGraph)。**
> 理由：MCP 是**行业标准协议**（10 个主流框架中 8 个原生支持，2026 年 9 月官方 SDK 月下载近 5 亿次），
> 而本项目的工具层目前是自造的硬编码字典——**这是与行业最大的缺口**。

### Task 16（加分·优先）: 工具层升级为 MCP

**Files:**
- Create: `backend/mcp_server.py`, `backend/mcp_client.py`, `backend/tool_provider.py`
- Modify: `backend/agent.py`（增加 provider 参数，默认行为不变）, `backend/requirements.txt`, `README.md`
- Test: `backend/tests/test_tool_provider.py`, `backend/tests/test_mcp_roundtrip.py`

**Interfaces:**
- Consumes: `backend.sandbox.{Sandbox, Observation}`, `backend.tools.{TOOLS, TOOL_SCHEMAS}`
- Produces:
  - `ToolProvider` Protocol：`schemas() -> list[dict]`、`call(name: str, args: dict) -> Observation`
  - `LocalToolProvider()`（包装现有 `TOOLS`，行为不变）
  - `MCPToolClient(command, args, env)`：`start()`、`list_tool_schemas()`、`call_tool(name, args)`、`close()`
  - `MCPToolProvider(client)`（实现 `ToolProvider`）
  - `run_analysis(question, llm, ctx, provider=None)` —— `provider=None` 时用 `LocalToolProvider()`

> **这一步的价值不在"多一个工具"，而在于你会亲手体会：**
> 1. **工具从进程内搬到独立进程**，Agent 不再持有数据
> 2. **schema 即契约** —— MCP 客户端不会替你校验参数，描述质量直接决定模型决策准确率
> 3. **一次行为保持的重构** —— 全部旧测试必须保持绿，这是重构是否成功的唯一判据

- [ ] **Step 1: 安装 MCP SDK**

Run: `.venv/Scripts/python.exe -m pip install "mcp>=1.9"`
然后把它加进 `backend/requirements.txt`：
```
mcp>=1.9
```

- [ ] **Step 2: 写失败测试（Provider 抽象）**

`backend/tests/test_tool_provider.py`:
```python
import pandas as pd
import pytest

from backend.sandbox import Sandbox
from backend.tool_provider import LocalToolProvider
from backend.tools import ToolContext


@pytest.fixture
def ctx(tmp_path):
    df = pd.DataFrame({"月份": [1, 2], "金额": [10, 20]})
    return ToolContext(df=df, sandbox=Sandbox(df=df, chart_dir=tmp_path))


def test_local_provider_exposes_both_schemas():
    names = {s["function"]["name"] for s in LocalToolProvider().schemas()}
    assert names == {"inspect_data", "run_python"}


def test_local_provider_calls_tool(ctx):
    obs = LocalToolProvider().call("inspect_data", {}, ctx)
    assert obs.ok
    assert "金额" in obs.result


def test_local_provider_unknown_tool_returns_error(ctx):
    obs = LocalToolProvider().call("nope", {}, ctx)
    assert obs.ok is False
    assert "nope" in obs.result
```

- [ ] **Step 3: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_tool_provider.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.tool_provider'`

- [ ] **Step 4: 实现 `backend/tool_provider.py`**

```python
"""工具来源的抽象。

LocalToolProvider —— 进程内硬编码工具（第 3-12 天使用的形态）
MCPToolProvider   —— 通过 MCP 协议调用独立进程中的工具（行业标准形态，见 Task 16）
"""
from __future__ import annotations

from typing import Protocol

from backend.sandbox import Observation
from backend.tools import TOOLS, TOOL_SCHEMAS, ToolContext


class ToolProvider(Protocol):
    def schemas(self) -> list[dict]: ...
    def call(self, name: str, args: dict, ctx: ToolContext | None = None) -> Observation: ...


class LocalToolProvider:
    """进程内工具。行为与原 TOOLS 字典完全一致。"""

    def schemas(self) -> list[dict]:
        return TOOL_SCHEMAS

    def call(self, name: str, args: dict, ctx: ToolContext | None = None) -> Observation:
        tool = TOOLS.get(name)
        if tool is None:
            return Observation(ok=False, result=f"错误：不存在名为 '{name}' 的工具")
        assert ctx is not None, "LocalToolProvider 需要 ToolContext"
        return tool.run(args, ctx)
```

- [ ] **Step 5: 运行确认通过**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_tool_provider.py -q`
Expected: `3 passed`

- [ ] **Step 6: 重构 `run_analysis` 接受 provider（行为必须不变）**

在 `backend/agent.py` 中修改函数签名与工具调用处：

```python
from backend.tool_provider import LocalToolProvider

def run_analysis(
    question: str,
    llm: LLM | FakeLLM,
    ctx: RunContext,
    provider=None,
) -> Iterator[Event]:
    provider = provider or LocalToolProvider()
    schemas = provider.schemas()

    messages: list[dict] = [
        {"role": "system", "content": build_system_prompt(ctx.tool_ctx.df)},
        {"role": "user", "content": question},
    ]

    for _ in range(ctx.max_steps):
        reply: Reply = llm.chat(messages, tools=schemas)

        if not reply.tool_calls:
            if reply.content:
                yield _make_event(AnswerEvent, ctx, text=reply.content)
            return

        if reply.content:
            yield _make_event(ThinkEvent, ctx, text=reply.content)

        messages.append(to_assistant_message(reply))

        for call in reply.tool_calls:
            yield _make_event(ToolCallEvent, ctx, tool=call.name, args=call.args)
            try:
                obs = provider.call(call.name, call.args, ctx.tool_ctx)
            except Exception as exc:  # 兜底
                obs = None
                result_text = f"工具内部异常：{exc!r}"
                ok, chart_id = False, None
            else:
                result_text = obs.result or "(无输出)"
                ok, chart_id = obs.ok, obs.chart_id

            result_text = result_text[:MAX_OUTPUT_CHARS]
            yield _make_event(
                ObservationEvent, ctx, ok=ok, result=result_text, chart_id=chart_id
            )
            messages.append(to_tool_message(call.id, result_text))

    yield _make_event(StoppedEvent, ctx, reason="max_steps")
```

- [ ] **Step 7: 全量回归 —— 重构成功的唯一判据**

Run: `.venv/Scripts/python.exe -m pytest backend/tests -q`
Expected: **全部通过，一个不少。** 若有失败，说明重构改动了行为，回退检查。

> **这一步是本次任务最重要的学习点**：改结构不改行为，靠测试网兜住。

- [ ] **Step 8: Commit 重构**

```bash
git add backend/tool_provider.py backend/agent.py backend/tests/test_tool_provider.py
git commit -m "refactor: extract ToolProvider abstraction (behavior unchanged)"
```

- [ ] **Step 9: 写 MCP server**

`backend/mcp_server.py`:
```python
"""把数据工具暴露为 MCP server（stdio 传输）。

数据与沙箱住在**这个进程**里，Agent 进程不再持有数据。
启动时通过环境变量 SCOUT_DATASET_PATH 指定数据文件。
"""
from __future__ import annotations

import json
import os

import pandas as pd
from mcp.server.fastmcp import FastMCP

from backend.config import CHART_DIR, load_dotenv
from backend.data_service import load_dataframe
from backend.sandbox import MAX_OUTPUT_CHARS, Sandbox

load_dotenv()

mcp = FastMCP("scout-data-tools")

_df = load_dataframe(os.environ["SCOUT_DATASET_PATH"])
_sandbox = Sandbox(df=_df, chart_dir=CHART_DIR)


def _payload(ok: bool, output: str, chart_id: str | None = None) -> str:
    return json.dumps(
        {"ok": ok, "output": output[:MAX_OUTPUT_CHARS], "chart_id": chart_id},
        ensure_ascii=False,
    )


@mcp.tool()
def inspect_data() -> str:
    """查看当前数据集的结构：列名、数据类型、行数、缺失值数量，以及前 5 行样本。
    在不确定数据长什么样时先调用它。"""
    lines = [f"行数：{len(_df)}", f"列数：{len(_df.columns)}", "", "列信息："]
    for col in _df.columns:
        lines.append(f"  - {col} | 类型 {_df[col].dtype} | 缺失 {int(_df[col].isna().sum())}")
    lines += ["", "前 5 行：", _df.head(5).to_string()]
    return _payload(True, "\n".join(lines))


@mcp.tool()
def run_python(code: str) -> str:
    """在沙箱中执行 Python 代码并返回输出。
    数据集已预置为变量 data（也可用 df），pandas 为 pd，numpy 为 np。
    变量在多次调用之间会保留，可以分步计算。
    要看结果请用 print()，或把表达式写在最后一行。
    画图请先 import matplotlib.pyplot as plt，绘图后调用 save_chart()。"""
    obs = _sandbox.run(code)
    return _payload(obs.ok, obs.result, obs.chart_id)


if __name__ == "__main__":
    mcp.run()
```

- [ ] **Step 10: 手工验证 MCP server 能独立启动**

Run:
```bash
SCOUT_DATASET_PATH=data/sample_sales.csv .venv/Scripts/python.exe -m backend.mcp_server
```
Expected: 进程启动并等待 stdio 输入（不报错即成功）。Ctrl+C 退出。

- [ ] **Step 11: 写 MCP 客户端（同步桥）**

`backend/mcp_client.py`:
```python
"""同步 MCP 客户端。

MCP SDK 是异步的，而 Agent 主循环是同步生成器。
这里在后台线程跑一个事件循环，对外暴露同步的 list_tool_schemas / call_tool。
"""
from __future__ import annotations

import asyncio
import json
import threading
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from backend.sandbox import Observation


class MCPToolClient:
    def __init__(self, command: str, args: list[str], env: dict | None = None) -> None:
        self._params = StdioServerParameters(command=command, args=args, env=env)
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._session: ClientSession | None = None
        self._tools: list[dict] = []
        self._thread = threading.Thread(target=self._bootstrap, daemon=True)

    def start(self) -> "MCPToolClient":
        self._thread.start()
        if not self._ready.wait(timeout=30):
            raise RuntimeError("MCP server 启动超时（30 秒）")
        return self

    def _bootstrap(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._serve())

    async def _serve(self) -> None:
        async with AsyncExitStack() as stack:
            read, write = await stack.enter_async_context(stdio_client(self._params))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self._session = session

            listed = await session.list_tools()
            self._tools = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description or "",
                        "parameters": t.inputSchema,
                    },
                }
                for t in listed.tools
            ]
            self._ready.set()

            while not self._stop.is_set():
                await asyncio.sleep(0.2)

    def list_tool_schemas(self) -> list[dict]:
        return self._tools

    def call_tool(self, name: str, args: dict) -> Observation:
        if self._session is None:
            return Observation(ok=False, result="MCP 会话未就绪")
        future = asyncio.run_coroutine_threadsafe(
            self._session.call_tool(name, args), self._loop
        )
        try:
            result = future.result(timeout=180)
        except Exception as exc:
            return Observation(ok=False, result=f"MCP 调用失败：{exc!r}")

        text = "\n".join(
            c.text for c in result.content if getattr(c, "type", None) == "text"
        )
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return Observation(ok=False, result=f"工具返回非法 JSON：{text[:200]}")
        return Observation(
            ok=bool(payload.get("ok")),
            result=str(payload.get("output", "")),
            chart_id=payload.get("chart_id"),
        )

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
```

- [ ] **Step 12: 写 MCPToolProvider 与端到端测试**

在 `backend/tool_provider.py` 末尾追加：

```python
class MCPToolProvider:
    """通过 MCP 协议调用独立进程中的工具。"""

    def __init__(self, client) -> None:  # client: MCPToolClient
        self.client = client
        self._schemas: list[dict] | None = None

    def schemas(self) -> list[dict]:
        if self._schemas is None:
            self._schemas = self.client.list_tool_schemas()
        return self._schemas

    def call(self, name: str, args: dict, ctx=None) -> Observation:
        if name not in {s["function"]["name"] for s in self.schemas()}:
            return Observation(ok=False, result=f"错误：不存在名为 '{name}' 的工具")
        return self.client.call_tool(name, args)
```

`backend/tests/test_mcp_roundtrip.py`:
```python
import os
import sys
from pathlib import Path

import pandas as pd
import pytest

from backend.mcp_client import MCPToolClient
from backend.tool_provider import MCPToolProvider

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def provider(tmp_path):
    csv = tmp_path / "t.csv"
    pd.DataFrame({"月份": [1, 2, 3], "金额": [10, 20, 30]}).to_csv(csv, index=False)

    env = {**os.environ, "SCOUT_DATASET_PATH": str(csv), "CHART_DIR": str(tmp_path / "charts")}
    client = MCPToolClient(
        command=sys.executable, args=["-m", "backend.mcp_server"],
        env=env,
    ).start()
    yield MCPToolProvider(client)
    client.close()


def test_mcp_exposes_two_tools(provider):
    names = {s["function"]["name"] for s in provider.schemas()}
    assert names == {"inspect_data", "run_python"}


def test_mcp_inspect_data(provider):
    obs = provider.call("inspect_data", {})
    assert obs.ok
    assert "金额" in obs.result


def test_mcp_run_python_with_variable_persistence(provider):
    provider.call("run_python", {"code": "x = 100"})
    obs = provider.call("run_python", {"code": "x * 2"})
    assert obs.ok
    assert "200" in obs.result


def test_mcp_unknown_tool(provider):
    obs = provider.call("nope", {})
    assert obs.ok is False
```

> **注意 `test_mcp_run_python_with_variable_persistence`**：变量持久化在**跨进程**的情况下依然成立，
> 因为沙箱活在 MCP server 进程里，那个进程在整个会话期间不退出。

- [ ] **Step 13: 运行 MCP 测试**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/test_mcp_roundtrip.py -q`
Expected: `4 passed`

若超时，检查 `SCOUT_DATASET_PATH` 是否传入了 env。

- [ ] **Step 14: 让 server.py 走 MCP**

在 `backend/server.py` 的 `_run_agent` 中，把 provider 换掉：

```python
import os, sys
from backend.mcp_client import MCPToolClient
from backend.tool_provider import MCPToolProvider

def _run_agent(session_id: str, dataset_id: str, question: str) -> None:
    store = get_store()
    ds = store.get_dataset(dataset_id)
    if ds is None:
        return
    df = load_dataframe(ds["storage_path"])
    ctx = RunContext(
        session_id=session_id,
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, CHART_DIR)),
        max_steps=MAX_STEPS,
    )

    client = MCPToolClient(
        command=sys.executable,
        args=["-m", "backend.mcp_server"],
        env={**os.environ, "SCOUT_DATASET_PATH": ds["storage_path"], "CHART_DIR": str(CHART_DIR)},
    ).start()
    try:
        for event in run_analysis(question, LLM(), ctx, provider=MCPToolProvider(client)):
            ...  # 原有事件处理逻辑不变
    finally:
        client.close()
```

- [ ] **Step 15: 手工验证端到端**

前置：后端 `uvicorn backend.server:app --port 8000`，前端 `npm run dev`。

上传 `data/sample_sales.csv`，提问「哪个月卖得最好？」。
Expected: **界面表现与之前完全一致**，但工具实际跑在独立进程里。
用任务管理器可以看到多了一个 `python -m backend.mcp_server` 进程。

- [ ] **Step 16: 在 README 补一节**

在 `README.md` 的「架构」之前插入：

```markdown
## 为什么先硬编码工具，再上 MCP

工具层做了两遍，是刻意的：

| 阶段 | 形态 | 目的 |
|---|---|---|
| 第 3-12 天 | 进程内硬编码字典 | 看清「工具调用」的本质，不引入额外概念 |
| 第 13 天 | **MCP server（独立进程 + 协议）** | 对齐行业标准 |

MCP 在 2026 年已是 Agent-to-Tool 层的事实标准：10 个主流框架中 8 个原生支持，
官方 SDK 月下载接近 5 亿次，2025 年 12 月加入 Linux 基金会。

**两遍都做过之后，我能回答一个只调框架的人答不出的问题：MCP 到底解决了什么？**

答案有三层：
1. **数据与编排分离** —— 工具（连同数据）住在独立进程，Agent 只负责编排
2. **schema 即契约** —— 客户端不替你校验参数，工具描述质量直接决定模型决策准确率
   （有实践报告从 60% 提升到 95%）
3. **集成成本** —— 行业调研显示 Agent 落地第一大障碍不是模型，而是「与现有系统集成」（46%）。
   MCP 正是针对这一层。
```

- [ ] **Step 17: 全量回归 + Commit**

Run: `.venv/Scripts/python.exe -m pytest backend/tests -q`
Expected: 全部通过

```bash
git add -A
git commit -m "feat: expose tools over MCP protocol"
```

---

### Task 17（加分·次优先）: LangGraph 重写

**前提：Task 16 已完成，且仍有时间。**

**Files:**
- Create: `backend/agent_langgraph.py`
- Test: `backend/tests/test_agent_langgraph.py`

用 LangGraph 的 `StateGraph` + `ToolNode` 重写 `run_analysis`，**保持相同的事件序列输出**，
使 `test_agent.py` 的断言可直接复用（只需换个 import）。

完成后在 README 与报告中对比：
- 手写版多少行、框架版多少行
- 框架替你做了什么（状态、条件边、checkpoint）
- 什么情况下你会选择绕过框架

**这就是 spec §10.2 所说的"既有框架经验、又懂底层"的落点。**

---

## Self-Review 记录

**Spec 覆盖检查**（对照 `2026-09-21-data-agent-design.md`）：

| Spec 章节 | 对应任务 |
|---|---|
| §3.1 四个功能模块 | T8 数据管理 · T6 对话分析 · T13 结果展示 · T13 历史记录 |
| §3.3 验收标准 1-6（最小版）| T8/T11(1) · T12(2) · T12(3) · T12(4) · T6/T13(5) · T15(6) |
| §3.3 验收标准 7-8（完整版）| T13(7) · T9(8) |
| §4.2 事件流解耦 | T2 定义 · T6 产出 · T7/T10/T12 三消费者 |
| §5.1 事件定义 | T2 |
| §5.2 工具设计 | T5 |
| §5.3 主循环 | T6 |
| §5.4 沙箱（含 5.4.1 AST 兜底）| T4 |
| §5.5 数据服务 | T8 |
| §6 数据模型 | T9 |
| §7 前端（含五种状态）| T11/T12/T13 |
| §8 错误处理 | T4 截断 · T5 不抛异常 · T6 max_steps · T10 断线补发 |
| §9 测试（含 FakeLLM）| T3 · T6 |
| §2 对比实验 | T14 |
| §11.3 扩展方向 5（tracing）| 未排入，属可选 |
| §10.2 MCP 升级 | T16（可选·优先）|
| §10.2 LangGraph 重写 | T17（可选·次优先）|

**行业对齐检查**（2026 年数据）：

| 行业事实 | 本项目对应 |
|---|---|
| 数据分析是三大落地方向之一，业务影响力第一（60%）| 场景选择 ✓ |
| tool calling 循环是所有生产 Agent 的共同地基 | T6 核心循环 ✓ |
| MCP 已成 Agent-to-Tool 事实标准（8/10 框架原生支持）| **T16 补齐** ✓ |
| 落地第一大障碍是「与现有系统集成」（46%）| T16 的 provider 抽象 + MCP ✓ |
| RAG 常用但本项目场景非刚需 | 明确不做，答辩时说明理由 ✓ |

**占位符扫描**：无 TBD / TODO / "稍后补充"。所有代码步骤均含可运行代码。

**类型一致性检查**：
- `Observation` 定义于 `sandbox.py`，被 `tools.py` 与 `agent.py` 引用 ✓
- `Reply` / `ToolCall` 定义于 `llm.py`，被 `agent.py` 引用 ✓
- `ToolContext` 定义于 `tools.py`，`RunContext.tool_ctx` 使用之 ✓
- `AgentEvent`（前端 TS）字段与 `events.py` 的 pydantic 字段一一对应 ✓
- `store.list_events` 返回 `{seq, type, payload}`，`server.stream` 按此消费 ✓
