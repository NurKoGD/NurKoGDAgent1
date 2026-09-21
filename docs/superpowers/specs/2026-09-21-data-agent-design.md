# 基于 LLM Agent 的数据分析系统 — 设计文档

- **日期**：2026-09-21
- **课程**：2026 年《计算机项目综合开发实践》短学期课程设计
- **周期**：两周，每天约 6 小时（约 84 小时）
- **开发者**：单人，Agent 初学者，有传统 Web 开发经验
- **工作名**：待定

---

## 1. 项目定位

### 1.1 一句话

用户上传 Excel/CSV，用中文提问，**Agent 自主编写并执行分析代码**，返回结论与图表。

课程格式名称：**基于 LLM Agent 的数据分析系统**

### 1.2 双重目标

| 目标 | 说明 | 设计体现 |
|---|---|---|
| **课程交付** | 对标课程题目的"系统"形态：有界面、有数据库、有模块划分 | 四个功能模块 + Web 界面 + SQLite |
| **学习 Agent 开发** | 真正理解 Agent 原理，而不是只会调框架 | **核心循环手写**（约 150 行）+ **工具层先硬编码**；第 13 天再分别升级为 **MCP** 与 **LangGraph** 作对比。杂活类包装（LLM 客户端、tracing）正常使用。详见 §10.2 |

### 1.3 范围

**做**：上传数据 → 提问 → Agent 自主分析 → 出结论与图表。

**不做**（明确排除）：

- 多智能体协作
- 用户系统 / 登录 / 权限
- 部署上线 / Docker
- 数据库直连（只处理上传的文件）
- 模型微调、RAG、向量检索

> **范围原则**：功能少而完成度高。省下的时间投入"把 Agent 讲透"。

### 1.4 与行业方向的对齐（2026 年数据）

选题是否踩在行业主航道上，直接决定简历含金量。以下是核实过的 2026 年行业事实：

**场景选择：第一梯队**

| 方向 | 领先维度 | 数据 |
|---|---|---|
| Coding Agent | 渗透率第一 | 近 90% 组织使用，86% 已上生产 |
| 客服 Agent | 场景占比第一 | 58%（CIDC 白皮书）|
| **数据分析 Agent** | **业务影响力第一** | **60%**（Anthropic 调研：工程之外影响力最大的用例）|

同一份 CIDC 白皮书横向场景占比：客户服务 58% · 市场营销 56% · 软件开发 53% · **数据/情报分析 52%**。

数据分析被明确标注为"快速追赶"且"渗透空间大"（超 19% 月活用户从未试用过该功能）。

**核心机制：完全对齐**

本项目的核心是 **tool calling 循环 + 自我纠错**——这是**所有生产级 Agent 共用的地基**，与场景无关。

**缺口与补齐**

| 项 | 状态 |
|---|---|
| **MCP** | ⚠️ **本项目初版是自造硬编码工具，与行业标准有差距。第 13 天 Task 16 补齐。** |
| RAG | 明确不做。本项目数据是单个上传文件，pandas 直查即可；强行引入即"为了用 RAG 而用 RAG"。**答辩时须能说明理由与正当用法（示例检索，如 Vanna）** |

MCP 的行业地位（2026 年）：10 个主流框架中 **8 个原生支持**，官方 SDK 月下载接近 **5 亿次**，
2025 年 12 月加入 **Linux 基金会**，被业界称为 Agent 工具调用的"USB 接口"。

**一个值得写进报告的数据**：行业调研显示 Agent 落地第一大障碍**不是模型**，
而是「与现有系统集成」（46%）、「数据质量与访问」（42%）。
**这解释了 MCP 为何能赢**——它解决的正是集成层。
对本项目的启示：**工具描述文案与参数 schema 的质量，比模型选型更影响实际效果**
（有实践报告称工具描述优化使决策准确率从 60% 提升到 95%）。

---

## 2. 为什么不用通用大模型直接分析

> 这一节是项目的立论基础，也是答辩必答题。**必须写进报告。**

直接把表格贴进大模型对话框，对简单情况确实可行。但有三道坎：

### 坎 1：大模型是「看」数据，不是「算」数据

大模型读取表格内容是**逐字扫描**，不是执行算术。它给出的数字是**估计值**。

| 问题类型 | 直接贴给大模型 | 本系统 |
|---|---|---|
| 哪个月最高（比大小）| 通常正确 | ✅ |
| 全年总销售额（求和）| **经常出错** | ✅ 代码计算，必然正确 |
| 第 137 行的值 | **基本靠编** | ✅ |
| 方差 / 分位数 | **几乎必错** | ✅ |

**这是性质差异，不是精度差异**：一个是猜，一个是算。

### 坎 2：装不下

- 数万行以上的文件**超出上下文窗口**
- 即使勉强容纳，token 成本高到不可接受

本系统：**数据留在本地，只有「列结构 + 计算结果」进入模型**。10 万行与 100 行对模型的负担几乎相同。

### 坎 3：不敢用

将企业销售数据、个人账单、学生成绩上传至第三方服务器存在数据安全问题，很多单位明令禁止。

本系统：**数据在本机处理**，仅发送列名与聚合结果。

### 结论：本系统本质上是自建 Code Interpreter

| | 通用大模型的代码分析功能 | 本系统 |
|---|---|---|
| 数据位置 | 第三方服务器 | **本机** |
| 过程透明度 | 黑盒 | **每步代码可见** |
| 可定制 | 否 | 是 |
| 可集成 | 否 | 是 |
| 大文件 | 受限 | 本地处理不受限 |

**可验证的演示**：将数据贴给通用大模型问「全年总销售额」，与系统计算结果、`pandas` 标准答案三方对比。**预期大模型出错，本系统正确。**

---

## 3. 系统功能

### 3.1 四个功能模块

| # | 模块 | 功能 |
|---|---|---|
| 1 | **数据管理** | 上传 Excel/CSV → 解析入库 → 表格预览 |
| 2 | **对话分析** ★ | 提问 → Agent 自主循环 → 实时展示思考过程 → 返回结果 |
| 3 | **结果展示** | 数据表格 + ECharts 图表 |
| 4 | **历史记录** | 会话列表、历史提问、可回看 |

### 3.2 核心用户流程

```
上传 校园超市销售.csv（500 行）
      ↓
提问：「哪个月卖得最好？」
      ↓
💭 我需要先看数据结构
🔧 inspect_data()          → 列名、类型、样本
💭 有日期和金额，按月汇总
🔧 run_python("data['月份']=...; data.groupby('月份')['金额'].sum()")
📄 1月 3200 | 2月 2800 | 3月 5600 | ...
✅ 3 月销售额最高，5600 元
      ↓
追问：「画成柱状图」
      ↓
🔧 run_python(绘图代码)     → 生成图表
```

### 3.3 验收标准

**最小版本（第 10 天必须达成，达到即项目成立）：**

1. 上传 CSV → 页面显示表格预览
2. 提问 → **思考过程逐行实时出现**（流式，非一次性返回）
3. 返回**文字结论 + 数据表格**
4. 代码报错时 **Agent 自行修正并重试**，无需人工干预
5. 触发步数上限时优雅停止并提示
6. README + 架构图 + 一键启动脚本

**完整版本（第 14 天达成，进度落后时可砍第 7 项）：**

7. 要求画图 → 页面显示图表
8. 会话持久化，重启服务后历史仍在

---

## 4. 架构

### 4.1 总览

```
┌────────────────────────────────────────────────┐
│  前端  React + Vite + ECharts                  │
│  上传区 │ 对话区（含思考过程）│ 结果区（表/图） │
└────────────────────────────────────────────────┘
                  ↕ REST + SSE
┌────────────────────────────────────────────────┐
│  后端  FastAPI                                 │
│  POST /api/datasets          上传              │
│  POST /api/sessions          新建会话          │
│  POST /api/sessions/{id}/ask 提问              │
│  GET  /api/sessions/{id}/stream   SSE 事件流   │
│  GET  /api/sessions          历史列表          │
└────────────────────────────────────────────────┘
                  ↕
┌────────────────────────────────────────────────┐
│  Agent 核心  ★ 手写 ReAct，零框架依赖          │
│  主循环：想 → 调工具 → 看结果 → 判断是否完成    │
└────────────────────────────────────────────────┘
                  ↕
┌────────────────────────────────────────────────┐
│  工具层                                        │
│  inspect_data()  │  run_python(code)           │
└────────────────────────────────────────────────┘
                  ↕
┌────────────────────────────────────────────────┐
│  LLM: DeepSeek │ 存储: SQLite │ 计算: pandas   │
└────────────────────────────────────────────────┘
```

### 4.2 核心架构决策：事件流解耦 ★

**Agent 核心不返回值，而是产出一个事件序列：**

```python
def run_analysis(question: str, ctx: RunContext) -> Iterator[Event]:
    for step in range(max_steps):
        yield ThinkEvent(text="我需要先看数据结构")
        yield ToolCallEvent(tool="inspect_data", args={})
        yield ObservationEvent(result="列：日期/商品/金额...", ok=True)
        ...
    yield AnswerEvent(text="3 月销售额最高，5600 元")
```

于是同一核心支撑多个消费者：

| 消费者 | 实现 | 代码量 |
|---|---|---|
| CLI | 遍历事件并打印 | ~30 行 |
| Web / SSE | 遍历事件并推送给浏览器 | ~30 行 |
| 调试日志 | 遍历事件并写文件 | ~15 行 |

**收益**：界面怎么改都不碰 Agent 逻辑；事件序列天然成为调试与日志数据源。

**约束**：Agent 核心内**禁止** `print`、禁止直接访问数据库、禁止知道 HTTP 存在。只依赖注入的 `RunContext`。

### 4.3 文件清单

```
data-agent/
├── backend/
│   ├── agent.py          ★ 主循环（事件生成器）      ~150 行
│   ├── events.py         事件定义                    ~50 行
│   ├── tools.py          两个工具 + 沙箱执行         ~120 行
│   ├── sandbox.py        代码执行环境                ~100 行
│   ├── llm.py            DeepSeek 封装               ~80 行
│   ├── store.py          SQLite 读写                 ~120 行
│   ├── data_service.py   数据解析与 schema 提取      ~90 行
│   ├── server.py         FastAPI + SSE               ~150 行
│   └── tests/
├── frontend/
│   └── src/
│       ├── App.tsx
│       ├── components/   Uploader / ChatPanel /
│       │                 ThoughtTrail / ResultView / ChartView
│       └── lib/sse.ts
├── data/                 上传的数据（gitignore）
├── docs/                 设计文档、架构图
├── README.md
└── start.ps1             一键启动
```

**后端约 860 行，前端约 350 行，合计约 1200 行。**

---

## 5. 组件设计

### 5.1 事件定义（`events.py`）

```python
class Event(BaseModel):
    seq: int                    # 单调递增
    session_id: str
    ts: datetime
    type: Literal["think", "tool_call", "observation",
                  "answer", "error", "stopped"]

class ThinkEvent(Event):       text: str          # 模型的推理
class ToolCallEvent(Event):    tool: str; args: dict
class ObservationEvent(Event): ok: bool; result: str; chart_id: str | None
class AnswerEvent(Event):      text: str
class ErrorEvent(Event):       scope: str; message: str; recoverable: bool
class StoppedEvent(Event):     reason: str        # max_steps | user | model_error
```

**事件是唯一的跨层契约。**

### 5.2 工具设计（`tools.py`）

```python
class Tool(Protocol):
    name: str
    description: str                    # 给模型看的自然语言说明
    args_schema: type[BaseModel]        # 校验 + 生成 JSON Schema
    def run(self, args: BaseModel, ctx: ToolContext) -> Observation: ...
```

**只做两个工具**——少而精，每个都讲得清：

| 工具 | 参数 | 作用 |
|---|---|---|
| `inspect_data` | 无 | 返回列名、类型、行数、前 5 行、缺失值统计 |
| `run_python` | `code: str` | 在沙箱执行分析代码，返回 stdout 或 traceback |

**设计约束**：

- 工具**不抛异常**，一律返回 `Observation(ok=False, result=traceback)`，由模型决定下一步
- 返回内容**必须截断**（默认 ≤ 3000 字符）
- 每个工具单独可测，不依赖 LLM

> **扩展练习**：想加第三个工具（如 `profile_column(column)` 查看某列取值分布）时，**不需要修改 Agent 核心**——这是工具层解耦的验证。

### 5.3 Agent 主循环（`agent.py`）★ 项目心脏

```
messages = [system, user_question]
for step in range(max_steps):
    resp = llm.chat(messages, tools=TOOL_SCHEMAS)

    if resp.tool_calls:
        for tc in resp.tool_calls:
            yield ToolCallEvent(tool=tc.name, args=tc.args)
            obs = tools[tc.name].run(tc.args, ctx)
            yield ObservationEvent(ok=obs.ok, result=obs.result)
            messages.append(assistant_tool_call_msg(tc))   # ← 必须成对
            messages.append(tool_result_msg(tc.id, obs))   # ← 追加
    else:
        yield AnswerEvent(text=resp.content)
        return

yield StoppedEvent(reason="max_steps")
```

**必须正确的三件事**：

1. **消息配对**：assistant 的 `tool_calls` 消息与 `tool` 结果消息必须成对追加，否则 API 报错
2. **完整 traceback 回传**：模型要看到完整错误才能自我修正，**不要吞掉异常详情**
3. **终止条件**：模型不再请求工具即视为完成；另有 `max_steps` 硬上限

### 5.4 代码沙箱（`sandbox.py`）★ 难点

**必须解决的两个矛盾需求**：

| 需求 | 说明 |
|---|---|
| **变量持久化** | Agent 第一次 `data = pd.read_csv(...)`，第二次 `data.groupby(...)`，两次必须共享命名空间 |
| **超时保护** | 生成的代码可能死循环，不能挂死服务 |

**方案**：进程内 `exec` + 持久化 `globals` 字典。

```python
class Sandbox:
    def __init__(self, df):
        self.globals = {
            'pd': pandas, 'np': numpy, 'data': df, 'df': df,
            '__builtins__': SAFE_BUILTINS,      # 白名单
        }
        self.stdout = io.StringIO()

    def run(self, code: str) -> Observation:
        try:
            with redirect_stdout(self.stdout):
                exec(code, self.globals)
            return Observation(ok=True, result=self.stdout.getvalue())
        except Exception:
            return Observation(ok=False, result=traceback.format_exc())
```

**安全检查**：

- `import` 白名单：仅允许 `pandas`、`numpy`、`matplotlib`、`datetime`、`json`、`math`
- 禁止导入 `os`、`sys`、`subprocess`、`shutil`
- **文件写入受限于输出目录**：从 `__builtins__` 中移除 `open`，但**保留 `matplotlib.pyplot.savefig`** 作为唯一受认可的出图路径（其输出固定落到 `data/charts/`，文件名由服务端生成，不使用模型提供的路径）
- 结果长度截断

**⚠️ 已知限制（必须写进报告）**：

1. **软超时**：Windows 上没有 `signal.SIGALRM`，无法做真正的硬超时。本实现用 `threading` 软超时，**极端情况下（如 `while True`）仍可能挂住**。
2. 这是**教学级沙箱**，不是生产级隔离方案。生产级做法是独立进程 / 容器 + 资源限制（内存、CPU、文件系统）。

**报告中必须明确说明这一权衡**，把它写成"我在规模与安全之间做了取舍并清楚其边界"，而不是当作没看见。

#### 5.4.1 如何拿到代码的返回值 ★ 容易踩的坑

`exec()` **不会返回最后一个表达式的值**。如果 Agent 写：

```python
data.groupby('月份')['金额'].sum()
```

这行执行了，但结果**丢掉了**——因为 `exec` 不捕获表达式值。Agent 会看到空的观察结果，然后困惑地重试，白白烧掉几轮。

**解决方案**（两件事都做）：

1. **system prompt 明确要求**：要看到结果必须用 `print()`。这是最简单有效的一层。
2. **代码层面兜底**：用 `ast` 解析代码，若最后一条语句是表达式，则用 `eval` 单独求值：

```python
tree = ast.parse(code)
*body, last = tree.body
if body:
    exec(compile(ast.Module(body, []), '<agent>', 'exec'), self.globals)
if isinstance(last, ast.Expr):
    value = eval(compile(ast.Expression(last.value), '<agent>', 'eval'), self.globals)
    if value is not None:
        print(repr(value))
else:
    exec(compile(ast.Module([last], []), '<agent>', 'exec'), self.globals)
```

这样「最后一行写表达式」和「用 print」两种写法都能正确拿到结果。

### 5.5 数据服务（`data_service.py`）

上传文件 → 用 pandas 读取 → 存 SQLite → 提取 schema。

- 支持 `.csv`（MVP 必须）与 `.xlsx`（扩展）
- schema 提取：列名、dtype、行数、缺失值数量、前 5 行样本
- schema 会被序列化并**注入 system prompt**，让模型一开始就知道数据长什么样（减少一次 `inspect_data` 调用）

---

## 6. 数据模型

```sql
Dataset     id, name, filename, row_count, column_count,
            schema_json, storage_path, created_at
Session     id, dataset_id, title, status, created_at
Message     id, session_id, role, content, created_at
TraceEvent  id, session_id, seq, type, payload_json,
            tokens_in, tokens_out, latency_ms, created_at
Chart       id, session_id, message_id, file_path, kind, created_at
```

**设计说明**：

- `TraceEvent` 独立成表 → 调试、日志、成本统计的统一数据源。**从第 3 天起就要写**
- `Chart` 单独存 → 图表文件不以 base64 塞进消息，只存路径
- `Dataset.schema_json` → 缓存 schema，避免每次重新解析文件

---

## 7. 前端设计

### 7.1 布局

```
┌────────────────────────────────────────────────────┐
│  数据分析助手                        [上传文件]     │
├──────────┬─────────────────────────────────────────┤
│ 历史会话  │  你：哪个月卖得最好？                    │
│          │                                         │
│ › 销售分析│  🤖 ┌── 思考过程（可折叠）────┐         │
│   成绩统计│     │ 💭 先看数据结构          │         │
│          │     │ 🔧 inspect_data          │         │
│          │     │ 📄 5 列 / 500 行         │         │
│          │     │ 🔧 run_python            │         │
│          │     │ 📄 3月最高 5600          │         │
│          │     └──────────────────────────┘         │
│          │                                         │
│          │  ✅ 3 月销售额最高，5600 元              │
│          │  ┌──── 表格 ────┐  ┌── 柱状图 ──┐       │
│          │  └──────────────┘  └────────────┘       │
├──────────┴─────────────────────────────────────────┤
│  [ 输入问题... ]                            [发送] │
└────────────────────────────────────────────────────┘
```

### 7.2 必须实现的五种状态

| 状态 | 要求 |
|---|---|
| **空态** | 未上传数据时引导上传；已上传未提问时给 3 个示例问题（点击即用）|
| **加载态** | 思考过程逐行出现，自动滚动跟随 |
| **错误态** | 工具级失败在思考过程里标红但**不中断**；致命错误显示重试按钮 |
| **中断态** | 用户可停止；已产出部分保留可见 |
| **完成态** | 文字结论 + 表格 + 图表 |

### 7.3 结果渲染

- **表格**：由 `run_python` 的观察结果文本渲染（见 §5.4.1，最后表达式或 `print` 的输出都在其中）。DataFrame 的文本表示直接展示；如需结构化表格，可从 `Observation` 附加的 JSON 字段读取
- **图表**：绘图代码调用 `plt.savefig()`，输出固定落入 `data/charts/{uuid}.png`（文件名由服务端生成），前端通过 `/api/charts/{id}` 加载
- **思考过程默认展开**，可折叠

### 7.4 技术选型

| 项 | 选择 | 理由 |
|---|---|---|
| 框架 | React + Vite + TypeScript | **开发者已有技能** |
| 样式 | Tailwind CSS | 快速得到整洁观感 |
| 图表 | ECharts | 中文文档全，出图好看 |
| 流式 | 原生 `EventSource` | 无额外依赖 |
| Markdown | react-markdown | 渲染结论 |

> **刻意不用**：Next.js、SSR、Redux、组件库全家桶。增加复杂度但不增加完成度。

---

## 8. 错误处理

**核心原则：部分结果永远优于无结果。**

| 场景 | 策略 |
|---|---|
| 生成代码报错 | **完整 traceback 回传模型**，让它自己改。这是核心能力，不是错误处理 |
| 代码执行超时 | 软超时中断，记 `Observation(ok=False)`，模型决定是否换写法 |
| 模型输出非法工具参数 | Pydantic 校验失败 → 返回错误信息给模型重试 1 次 |
| 模型连续失败 N 次 | 记 `ErrorEvent`，优雅结束并保留已有结果 |
| 超出 max_steps | `StoppedEvent(reason="max_steps")`，保留已有结果 |
| 用户主动停止 | 同上，保留中间结果 |
| SSE 断线 | 前端自动重连；后端依据 `TraceEvent.seq` 补发 |
| LLM API 报错 | 指数退避重试 2 次 → 仍失败则 `ErrorEvent(recoverable=False)` |

---

## 9. 测试策略

| 层级 | 内容 | 打真 API |
|---|---|---|
| 单元 | 沙箱变量持久化、白名单拦截、schema 提取、消息配对格式 | 否 |
| 集成 | **FakeLLM**（预设响应脚本）跑完整循环，断言事件序列 | 否 |
| 冒烟 | 真 API 跑 1 个问题，断言产出非空结论 | 是（手动）|

**FakeLLM**：实现与真实 LLM 相同接口，按脚本返回 tool_call / 最终答案。**这是让 Agent 核心可测的关键，第 3 天就要建。**

### 9.1 重点测试用例

| 用例 | 期望 |
|---|---|
| 沙箱跨调用变量持久化 | 第二次执行能访问第一次的变量 |
| 白名单拦截 `import os` | 返回错误，不执行 |
| 代码抛异常 | 返回完整 traceback，`ok=False` |
| FakeLLM 脚本：看数据→算→答 | 事件序列为 think/tool_call/observation/answer |
| FakeLLM 脚本：报错→重试→成功 | 出现两次 tool_call，第二次 ok=True |
| 达到 max_steps | 以 `StoppedEvent` 结束 |

---

## 10. 学习路线 ★

> **原则：只学这个项目用得到的，一个都不多学。**

### 10.1 必学 7 项（按顺序）

| # | 学什么 | 对应模块 | 时间 |
|---|---|---|---|
| 1 | **LLM API 基础**：messages 三种角色、token、计费 | 全部代码地基 | 0.5 天 |
| 2 | **结构化输出**：让模型返回 JSON | Agent 规范汇报意图 | 0.5 天 |
| 3 | **Tool Calling** ★★：schema 定义、模型如何请求、结果如何回塞 | **项目地基** | 1.5 天 |
| 4 | **Agent 循环（ReAct）** ★★★：想→做→看→循环、终止条件 | **项目心脏** | 1.5 天 |
| 5 | **上下文管理**：消息历史拼接、超长处理、消息配对约束 | Agent 记忆 | 0.5 天 |
| 6 | **错误处理**：工具失败、模型乱输出、traceback 回传 | 自我纠错能力 | 0.5 天 |
| 7 | **SSE 流式推送** | 思考过程实时上屏 | 0.5 天 |

**第 3、4 项是重中之重，占一半时间。**

### 10.2 框架怎么用：两类包装，两种态度

**本项目不排斥框架。** 真正要分清的是两类包装：

| 类型 | 例子 | 态度 |
|---|---|---|
| **替你干杂活的** | LLM 客户端封装（`langchain-deepseek`）、Pydantic 结构化输出、tracing（LangSmith / Langfuse）、日志、文件加载 | ✅ **尽管用，纯赚** |
| **替你做核心决策的** | LangGraph 的循环编排、CrewAI 的角色分工 | ⚠️ **先手写一遍再用** |

**判据**：

- 这个技术是你系统里的**一小块**，用错了影响可控 → 直接用
- 这个技术是你系统的**核心**，且**会以非确定性方式失败** → 必须懂

**Agent 循环属于后者。**

#### 为什么核心部分必须先手写

不是因为"手写更高尚"，是因为**不懂底层你就调不出来**。举例：

> Agent 卡住不返回，也不报错，就是转圈。
>
> - **只用框架**：检查图定义、条件边、checkpointer……看起来都对，卡两天。
> - **手写过**：知道"模型不再请求工具 = 完成"，于是打印消息历史，发现最后一条是 `tool_calls` 却没有配对的 `tool` 结果消息——**消息必须成对追加**，漏一条 API 就不认。两小时定位。

传统 Web 出 bug 有 stack trace；**Agent 出 bug 是"它绕了三圈然后放弃"**。没有底层认知，你只能猜。

#### 学习顺序

| 阶段 | 做什么 |
|---|---|
| **第 3-5 天** | **手写**循环 + **进程内硬编码工具**（最简形态，不引入额外概念）|
| **第 13 天** | **① 工具层升级为 MCP**（优先）——体会"数据与编排分离"、"schema 即契约" |
| **第 13 天** | **② 用 LangGraph 重写循环**（次优先）——体会框架替你做了什么 |
| 全程 | 杂活类包装尽管用 |

**MCP 属于哪一类？** 它既不是"干杂活"，也不是"替你决策"——它是**协议标准**。
采用它不会藏起任何东西（循环仍是你写的），但**在做之前你无法理解它解决了什么**。
所以：**先硬编码，再上 MCP。**

**成本 2 天，收益是"既能调试、又有框架经验"。** 且"我手写版和框架版都做过，能讲清框架替我做了什么、何时该绕开它"本身就是面试素材。

### 10.3 明确不学

| 不学 | 理由 |
|---|---|
| ❌ 多智能体（CrewAI / AutoGen）| 单 Agent 未通就上多个会失控；**框架会把循环藏起来**。多智能体不是"更高级"，是另一种权衡 |
| ❌ RAG / 向量数据库 | 本项目**用不上**（数据是单个上传文件，pandas 直查即可）。别被"AI 项目都要 RAG"带偏 |
| ❌ 模型微调 | 该用提示词和工具解决的问题，别用训练解决 |
| ❌ Prompt 工程玄学技巧 | "你是顶级专家"这类咒语效果不稳定、不可复现。要学的是具体的：工具 schema 怎么写、何时该停 |

### 10.4 学习材料（贵精不贵多）

| 材料 | 用途 |
|---|---|
| [DeepSeek Tool Calls 文档](https://api-docs.deepseek.com/guides/tool_calls/) | 第 3、4 天主读物，中文 |
| [DeepSeek API 文档](https://api-docs.deepseek.com/) | 第 1、2 天 |
| 开源项目源码 | **带着具体问题读**，不通读 |

### 10.5 每日节奏

| 时段 | 内容 |
|---|---|
| 前 1 小时 | 看文档 / 读别人代码 |
| 中间 4 小时 | 写自己的代码 |
| 后 1 小时 | **记录今天学了什么、卡在哪** |

> 最后 1 小时不要省。**两周后的报告、答辩、简历素材都来自这些记录。**

---

## 11. 两周施工计划

### 第 1 周：Agent 核心（每天都能在命令行跑）

| Day | 任务 | 当天可验证 | 学到 |
|---|---|---|---|
| 1 | 环境配置 + DeepSeek 打通 | 命令行里模型回一句话 | API 基础 |
| 2 | 结构化输出 + `inspect_data` 工具雏形 | 模型返回 Pydantic 对象 | 结构化输出 |
| 3 | **手写 ReAct 循环 + `run_python` + FakeLLM** ★ | `python cli.py "问题"` → Agent 自主分析并给结论 | Tool Calling、循环 |
| 4 | **自我纠错 + 终止条件 + max_steps** ★ | 代码报错后 Agent 自己改对 | 错误处理 |
| 5 | 沙箱加固：白名单、截断、变量持久化 | 危险 import 被拦截 | 工程安全 |
| 6 | 数据上传 + SQLite + schema 提取 | 上传 CSV 能入库并显示预览 | 数据处理 |
| 7 | **缓冲日** | 修 Day 1-6 遗留问题 | — |

### 第 2 周：做成系统

| Day | 任务 | 当天可验证 |
|---|---|---|
| 8 | FastAPI + SSE 事件流 | `curl` 能看到思考流 |
| 9 | React 骨架 + 上传界面 + 数据预览 | 浏览器能传文件 |
| 10 | 对话界面 + 思考过程实时渲染 | **看到 Agent 一步步思考** |
| 11 | 结果渲染：表格 + ECharts 图表 | 出图 |
| 12 | 历史记录 + 五种状态 + 打磨 | 像个系统了 |
| 13 | **缓冲日** + 对比实验 + **MCP 升级** +（有余力）LangGraph 重写 | "大模型 vs 本系统"对比；工具跑在独立进程 |
| 14 | README + 架构图 + 演示排练 | **交付** |

> **第 13 天有四件事，严格按此顺序**：
> ① 修遗留问题（缓冲的本来用途）② 对比实验数据 ③ **MCP 升级** ④ LangGraph 重写。
>
> ③④ 是加分项，**前提是第 10 天 MVP 已通**。没通就都不做。
> 两者之间 **MCP 优先**——它对齐行业标准，价值更高（见 §1.4 与 §10.2）。

### 11.1 最小可演示版本（MVP）

**第 10 天结束必须达到**：

- 上传 CSV
- 提问 → Agent 循环运行
- 出文字结论 + 表格
- 思考过程可见

**达到即项目成立。**

### 11.2 优先级（进度落后时按此砍）

1. **死保**：手写 Agent 循环、两个工具、自我纠错、沙箱
2. **次保**：Web 界面、思考过程实时渲染
3. **可砍**：图表、历史记录、Excel 支持、美化
4. **最先砍**：LangGraph 重写 → MCP 升级（都是加分项，不影响项目成立）
5. **已排除**：多智能体、登录、部署

> **砍掉第 1 类，项目就退化成普通脚本。第 1 类绝不可砍。**
> 第 4 类内部也有顺序：**先砍 LangGraph，再砍 MCP**（MCP 对齐行业标准，价值更高）。
> 即完整砍序：LangGraph → MCP → 图表 → 历史记录。

### 11.3 扩展方向

**第 13 天的两个加分项（按优先级，见 §10.2）：**

| 优先级 | 内容 | 价值 |
|---|---|---|
| **① 高** | **工具层升级为 MCP** | 补齐与行业标准的最大缺口；且是一次行为保持的重构，学习价值高 |
| ② 次 | 用 LangGraph 重写循环 | 框架关键词 + 理解"框架替你做了什么" |

**其余按难度递增（提前做完才做）：**

1. 导出分析报告（Markdown / HTML）
2. 支持 Excel `.xlsx`
3. 增加第三个工具 `profile_column`
4. **分析计划**：复杂问题先拆步骤再执行
5. tracing 接入 Langfuse / LangSmith（属于 10.2 的"干杂活类包装"，可用）
6. 自然语言直连数据库（生成 SQL）—— 届时可参考 Vanna

---

## 12. 技术选型与风险

| 项 | 选择 | 说明 |
|---|---|---|
| LLM | **DeepSeek** | 便宜、国内直连、[支持工具调用与结构化输出](https://api-docs.deepseek.com/guides/tool_calls/) |
| 计算 | pandas / numpy | |
| 图表（后端）| matplotlib | 沙箱内出图，`savefig` 到指定目录 |
| 存储 | SQLite | |
| 后端 | FastAPI | 开发者熟悉 |
| 前端 | React + Vite + Tailwind + ECharts | 开发者熟悉 |
| 沙箱 | 进程内 `exec` + 白名单 | **教学级，非生产级** |
| 工具协议 | 初版进程内硬编码 → **第 13 天升级 MCP** | 先懂本质，再对齐行业标准（§10.2）|

### 已知风险与对策

| 风险 | 对策 |
|---|---|
| PyPI 安装断流（SSL EOF）| **提前配置清华镜像**：`pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple` |
| 沙箱无法硬超时（Windows 无 `SIGALRM`）| 采用 `threading` 软超时；**报告中明确标注为教学级限制** |
| 生成代码死循环 | 软超时 + `max_steps` 双重保护 |
| 模型反复改不对代码 | 连续失败计数，达上限后优雅结束并保留已有结果 |
| Agent 停太早（刚看数据结构就说完成）| system prompt 明确要求"必须实际计算后才能下结论" |
| Token 成本失控 | 从第 3 天起记录每步 token，设置会话预算上限 |
| 真实数据隐私 | `data/` 目录加入 `.gitignore`，**绝不提交数据文件** |

### 12.1 项目开始前必须完成

| 项 | 说明 |
|---|---|
| DeepSeek API Key | platform.deepseek.com 注册，充值 10 元 |
| pip 镜像配置 | 见上表 |
| **准备两份数据** | ① 调试用小数据 ② 答辩用真实数据 |
| 确认环境 | Python 3.11 ✓ / Node 22 ✓ 本机已有 |

---

## 13. 交付物

1. 可运行的系统（CLI + Web 双入口）
2. 上传 → 提问 → 出结论/图表的完整演示
3. **「为什么不用通用大模型」对比实验结果**
4. 五种状态完整的界面
5. `README.md` + 架构图 + `start.ps1` 一键启动
6. 测试套件（含 FakeLLM 集成测试）

### 简历表述

> 独立开发基于 LLM Agent 的数据分析系统：手写 ReAct 循环实现「思考—工具调用—观察—自我纠错」闭环，支持自然语言驱动的数据查询与图表生成。设计事件流架构解耦 Agent 内核与界面呈现，同一内核支撑 CLI、Web 与测试三种消费者。工具层以 `ToolProvider` 抽象解耦，支持进程内实现与 **MCP 协议**两种后端，实现数据与编排分离。实现教学级代码沙箱（变量持久化 + 导入白名单 + 超时保护），并设计「通用大模型直接分析」对照实验量化系统价值。

---

## 14. 开放项

| 项 | 状态 |
|---|---|
| 项目正式名称 | 待定 |
| 答辩演示数据 | 待准备（建议使用开发者本人的真实数据）|
| 是否支持 Excel | 视第 6 天进度决定 |
| 是否做图表 | 视第 11 天进度决定 |
| MCP 升级 | 第 13 天，MVP 通过后做（加分项·优先）|
| LangGraph 重写 | 第 13 天，MCP 之后若仍有时间（加分项·次优先）|
