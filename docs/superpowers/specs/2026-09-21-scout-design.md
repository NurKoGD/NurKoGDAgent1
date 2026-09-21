# Scout — 产品级自主研究 Agent 设计文档

- **日期**：2026-09-21
- **作者**：单人开发（Agent 初学者，有传统 Web 开发经验）
- **周期**：两周，每天约 6 小时（约 84 小时）
- **工作名**：Scout（可改，不影响设计）

---

## 1. 目标与定位

### 1.1 一句话定位

输入一个问题，得到一个**带引用、可追溯、可复用**的研究报告。

### 1.2 双重目标

本项目同时服务两个目标，**且这两个目标不冲突**：

| 目标 | 含义 | 设计上的体现 |
|---|---|---|
| **学 Agent 开发**（首要） | 真正理解 Agent 是什么，而不是"会调框架" | 第 1 周**不使用任何 Agent 框架**，手写完整 ReAct 循环 |
| **产品级完成度**（课程要求） | 范围小，但做得像个真产品 | 完整前端、完整状态处理、持久化、导出、可追溯 |

### 1.3 范围界定

**做**：一个能力做深——自主研究并产出带引用的报告。

**不做**（明确排除，防止范围蔓延）：

- 多智能体协作
- 用户系统 / 登录 / 权限
- 多人协作
- 部署上线 / Docker
- 长期记忆与跨会话学习
- 浏览器自动化

> **范围原则**：范围小是刻意的。省下的时间投入到"完成度"和"把 Agent 讲透"上，而不是增加功能数量。

### 1.4 成功标准（验收）

项目完成时，以下每一条都必须为真：

1. 浏览器打开 → 输入问题 → **实时看到 Agent 的思考链逐行生长**（流式，非一次性返回）
2. 生成一份 `report.md`，**每条论断带引用角标**，点击可跳转到来源原文片段
3. 研究会话**持久化**，重启服务后历史仍在
4. 界面具备**完整状态**：空态、加载态、错误态、可中断、可重试
5. 显示**实时成本与步数**，并有步数/token 上限保护
6. 有**自动化评测脚本**，能输出量化指标表
7. `README.md` + 架构图 + 一键启动脚本

---

## 2. 架构

### 2.1 总览

```
┌──────────────────────────────────────────────────┐
│  前端  React + Vite + Tailwind                   │
│  ┌─────────┬──────────────────┬───────────────┐  │
│  │ 会话列表 │ 实时思考链        │ 来源侧栏       │  │
│  │ (历史)   │ + 报告视图        │ (引用原文)     │  │
│  └─────────┴──────────────────┴───────────────┘  │
│  顶栏：成本 / 步数 / 状态                          │
└──────────────────────────────────────────────────┘
              ↕ REST + SSE
┌──────────────────────────────────────────────────┐
│  后端  FastAPI                                   │
│  POST /api/sessions          创建研究             │
│  GET  /api/sessions          历史列表             │
│  GET  /api/sessions/{id}/stream   SSE 事件流      │
│  POST /api/sessions/{id}/stop    中断            │
│  GET  /api/sessions/{id}/report  报告            │
│  GET  /api/sources/{id}      来源原文            │
└──────────────────────────────────────────────────┘
              ↕
┌──────────────────────────────────────────────────┐
│  Agent 核心  ★ 手写 ReAct，零框架依赖             │
│                                                  │
│   规划器 Planner → 主循环 Loop → 写作器 Writer    │
│                     ↕                            │
│              上下文管理器                         │
└──────────────────────────────────────────────────┘
              ↕
┌──────────────────────────────────────────────────┐
│  工具层  Tools（纯函数，可插拔）                   │
│  search_local │ search_github │ fetch_page        │
│  read_source  │ save_note                         │
└──────────────────────────────────────────────────┘
              ↕
┌──────────────────────────────────────────────────┐
│  LLM: DeepSeek │ 向量: sqlite-vec │ 存储: SQLite  │
└──────────────────────────────────────────────────┘
```

### 2.2 核心架构决策：事件流解耦

**这是本设计最重要的一条决策。**

Agent 核心**不返回值，而是产出一个事件序列**：

```python
def run_research(question: str, ctx: RunContext) -> Iterator[Event]:
    yield PlanEvent(sub_questions=[...])
    while not should_stop(ctx):
        yield ThinkEvent(text="我需要先了解...")
        yield ToolCallEvent(tool="search_local", args={...})
        yield ObservationEvent(summary="...", source_ids=[...])
        yield ProgressEvent(sub_question_id=..., status="answered")
    yield ReportEvent(markdown="...")
```

于是不同消费者共享同一个核心：

| 消费者 | 实现 | 复杂度 |
|---|---|---|
| CLI | 遍历事件并打印 | ~30 行 |
| Web/SSE | 遍历事件并序列化推送 | ~30 行 |
| 评测脚本 | 遍历事件并统计 | ~40 行 |

**收益**：

1. 界面怎么改都不会碰 Agent 逻辑
2. 同一份核心支撑三种用途，无需重构
3. 事件序列天然成为 trace 与评测数据源

**约束**：Agent 核心内**禁止** `print`、禁止直接访问数据库、禁止知道 HTTP 的存在。它只依赖 `RunContext` 注入的接口。

### 2.3 文件清单

```
scout/
├── backend/
│   ├── agent.py          ★ 主循环（事件生成器）      ~200 行
│   ├── events.py         事件定义与序列化            ~60 行
│   ├── planner.py        规划器                      ~70 行
│   ├── writer.py         写作器 + 引用校验           ~100 行
│   ├── context.py        上下文压缩与预算管理        ~110 行
│   ├── tools.py          工具层（含 5 个工具）       ~180 行
│   ├── store.py          SQLite + sqlite-vec         ~150 行
│   ├── llm.py            DeepSeek 封装（含 FakeLLM）  ~90 行
│   ├── server.py         FastAPI + SSE               ~130 行
│   ├── cli.py            命令行入口                  ~40 行
│   └── tests/            单元 + 集成测试
├── frontend/             React + Vite + Tailwind
│   └── src/
│       ├── App.tsx
│       ├── components/   SessionList / ThoughtStream /
│       │                 ReportView / SourcePanel
│       └── lib/sse.ts
├── evals/
│   ├── questions.json    10 个固定评测问题
│   └── run_eval.py       指标计算 + 对比实验
├── docs/                 设计文档、架构图
├── README.md
└── start.ps1             一键启动
```

**后端约 1100 行，前端约 600 行**，加测试与评测脚本，合计约 2000 行。这是"范围小、完成度高"对应的合理体量。

---

## 3. 组件设计

### 3.1 事件定义（`events.py`）

```python
class Event(BaseModel):
    seq: int                  # 全局单调递增
    session_id: str
    ts: datetime
    type: Literal["plan","think","tool_call","observation",
                  "progress","report","error","stopped"]

class PlanEvent(Event):        sub_questions: list[SubQuestionSpec]
class ThinkEvent(Event):       text: str                    # 模型的推理内容
class ToolCallEvent(Event):    tool: str; args: dict
class ObservationEvent(Event): summary: str; source_ids: list[str]; ok: bool
class ProgressEvent(Event):    sub_question_id: str; status: str
class ReportEvent(Event):      markdown: str
class ErrorEvent(Event):       scope: str; message: str; recoverable: bool
class StoppedEvent(Event):     reason: str                  # user|max_steps|budget|no_progress
```

事件是**唯一**的跨层契约。前端、评测、日志全部基于它。

### 3.2 工具层（`tools.py`）

```python
class Tool(Protocol):
    name: str
    description: str                  # 提供给模型的自然语言说明
    args_schema: type[BaseModel]      # 同时用于校验和生成 JSON Schema
    def run(self, args: BaseModel, ctx: ToolContext) -> Observation: ...
```

统一的 `(参数, 上下文) → 观察结果`。

**工具清单**：

| 工具 | 作用 | 依赖 | 备注 |
|---|---|---|---|
| `search_local` | 检索已抓取的本地语料 | sqlite-vec | **第 3 天先做这个**，无网络依赖 |
| `search_github` | 搜 GitHub 仓库/代码 | GitHub API | 免费、稳定、无需 key（有 token 则配额更高）|
| `fetch_page` | 抓取网页正文 | httpx + 正文提取 | 可选，视网络情况 |
| `read_source` | 按 id 回查来源原文 | SQLite | 上下文压缩的配套工具 |
| `save_note` | 记录中间发现 | SQLite | 让 Agent 有"草稿纸" |

**设计约束**：

- 工具返回值**必须截断**（默认 ≤ 2000 字符），全文入库、摘要入上下文
- 工具**不抛异常**，一律返回 `Observation(ok=False, ...)`，由模型决定下一步
- 每个工具单独可测，不依赖 LLM

### 3.3 规划器（`planner.py`）

输入问题 → 输出 3-5 个子问题。

- 用**结构化输出**（DeepSeek `json_schema`）强制格式
- Pydantic 校验；失败则重试 1 次并附上错误信息
- 子问题数量硬上限（防跑飞）

**配套对比实验**：`--no-plan` 开关跳过规划器，用于第 13 天量化"规划到底有没有用"。

### 3.4 主循环（`agent.py`）★

```
while not should_stop:
    thought = llm.decide(context)        # 想
    if thought.action == "finish_sub_question":
        emit ProgressEvent; continue
    obs = tools[thought.tool].run(...)   # 做
    context.add(obs.summary)             # 看
    emit events                          # 事件流
```

**三根保险丝（必须有）**：

| 保险丝 | 阈值（可配置） | 触发后 |
|---|---|---|
| 最大步数 | 15 | 停止，输出已完成部分 |
| token 预算 | 可配置 | 停止，并在 UI 明示 |
| 连续无新来源 | 3 步 | 终止该子问题，转下一个 |

**上下文管理**：模型上下文中只放「摘要 + 来源 id」，原文留在 `Source` 表。需要细节时模型调 `read_source(id)` 回查。

### 3.5 写作器（`writer.py`）

汇总所有 `Finding` → 生成 Markdown 报告。

**硬性要求**：每条论断标注引用编号；**写完后代码校验**每个编号在 `Source` 表中真实存在，不存在则剔除该论断并记 `ErrorEvent`。

> 模型编造引用是高频问题，必须由代码拦截，不能靠提示词。

### 3.6 上下文管理器

职责：压缩观察结果、管理 token 预算、决定何时淘汰旧内容。

---

## 4. 数据模型

```sql
Session      id, title, question, status, created_at, completed_at,
             total_tokens_in, total_tokens_out, total_steps, stop_reason
SubQuestion  id, session_id, seq, text, status, answer
Source       id, session_id, url, title, snippet, full_text,
             fetched_at, content_hash UNIQUE
Finding      id, session_id, sub_question_id, text
FindingCitation  finding_id, source_id        -- 多对多，普通关联表
Report       id, session_id, markdown, created_at
TraceEvent   id, session_id, seq, type, payload_json,
             tokens_in, tokens_out, latency_ms, created_at
```

引用关系用 `FindingCitation` **关联表**而非 JSON 数组列，因为需要按 `source_id` 反查「哪些论断引用了这个来源」，侧栏来源卡片要用到。

**设计说明**：

- `Source.content_hash` 唯一约束 → 同一篇文章被多次搜到不会重复存，引用编号不重复
- `TraceEvent` 独立成表 → 评测、trace 时间线、成本统计的统一数据源。**从第 3 天起就要写这张表**，不要最后补
- 向量索引：`sqlite-vec` 虚表，仅索引 `Source.full_text`

---

## 5. 前端设计

### 5.1 信息架构

```
┌────────────────────────────────────────────────────────┐
│  Scout              [成本 $0.012 · 7 步 · 进行中]  [停止]│
├──────────┬──────────────────────────────┬──────────────┤
│ 会话列表  │  思考链（流式）                │ 来源侧栏      │
│          │  ─────────────                │              │
│ + 新建    │  🔍 规划：3 个子问题           │ [1] 标题      │
│          │  💭 我需要先了解...            │     url       │
│ › 问题A   │  🔧 search_local("...")       │     抓取时间  │
│   问题B   │  📄 5 个结果                  │     原文片段  │
│   问题C   │  💭 子问题1 够了              │              │
│          │  ...                          │ [2] ...      │
│          │  ─────────────                │              │
│          │  [报告视图]                    │              │
└──────────┴──────────────────────────────┴──────────────┘
```

### 5.2 必须实现的五种状态

产品级与 demo 的分水岭在这里：

| 状态 | 要求 |
|---|---|
| **空态** | 引导提问 + 3 个示例问题（点击即用）|
| **加载态** | 思考链逐行生长，有滚动跟随；显示当前步与耗时 |
| **错误态** | 明确说明哪一步失败（规划/工具/写作）+ **可重试按钮**；工具级失败不中断整体 |
| **中断态** | 用户可随时停止；已产出的部分**保留**并可见 |
| **完成态** | 报告全文 + 目录 + 引用可点 + 导出按钮 |

### 5.3 报告视图

- Markdown 渲染（`react-markdown` + `remark-gfm`）
- 自动生成目录
- 引用角标 `[1]` 可点击 → 右栏显示来源卡片
- 来源卡片显示：标题、URL、抓取时间、**原文片段**
- 导出：复制 Markdown / 下载 `.md`

### 5.4 技术选型

| 项 | 选择 | 理由 |
|---|---|---|
| 框架 | React + Vite + TypeScript | **开发者已有技能**，不占用学习 Agent 的时间 |
| 样式 | Tailwind CSS | 快速得到产品级观感 |
| Markdown | react-markdown + remark-gfm | 成熟 |
| 流式 | 原生 `EventSource` | 无需额外依赖 |
| 状态 | React 内置 state + 一个轻量 store | 规模不需要 Redux |

> **刻意不用**：Next.js、SSR、组件库全家桶。它们增加构建复杂度但不增加产品完成度。

---

## 6. 错误处理

产品级的核心标志是**错误可恢复**，而非不报错。

| 场景 | 策略 |
|---|---|
| 工具调用失败 | 重试 1 次 → 仍失败则记为 `Observation(ok=False)`，**交给模型决定**是否换策略。不中断整体 |
| 模型输出非法 JSON | 附上校验错误重试 1 次 → 仍失败则记 `ErrorEvent(recoverable=True)` 并跳过该步 |
| 模型编造引用 | 代码校验后**剔除该论断**，记 `ErrorEvent`，继续 |
| 网络中断（SSE 断线）| 前端自动重连；后端支持按 `session_id` 补发缺失事件（依据 `TraceEvent.seq`）|
| 超出步数/token 预算 | 优雅停止，`StoppedEvent(reason=...)`，输出已完成部分 |
| 用户主动停止 | 同上传，保留中间结果并置会话为 `stopped` |
| 服务重启 | 会话状态在 SQLite 中，可继续查看；进行中的会话标记为 `interrupted` |

**统一原则**：**部分结果永远优于无结果**。

---

## 7. 测试策略

| 层级 | 内容 | 是否打真 API |
|---|---|---|
| 单元测试 | 工具参数校验、引用校验、事件序列正确性、保险丝触发 | 否 |
| 集成测试 | 用 **FakeLLM**（预设响应脚本）跑完整循环，断言事件序列 | 否 |
| 冒烟测试 | 真 API 跑 1 个问题，断言产出非空报告 | 是（手动） |
| 评测 | 10 个固定问题，自动指标 | 是 |

**FakeLLM 设计**：实现与真实 LLM 相同的接口，按预设脚本返回 tool_call / finish。这是让 Agent 核心可测的关键，**第 3 天就要建**。

### 7.1 评测指标（`evals/`）

| 指标 | 计算方式 | 自动 |
|---|---|---|
| 引用覆盖率 | 有引用的论断 / 总论断 | ✅ |
| **引用有效性** | 引用 URL 可访问且内容相关的比例 | ✅ |
| 子问题覆盖率 | 已回答 / 已规划 | ✅ |
| 平均步数 / 平均 token | 聚合 `TraceEvent` | ✅ |
| 异常终止率 | 触发保险丝的会话比例 | ✅ |

**对比实验（第 13 天）**：`--no-plan` vs 默认，输出对比表。

---

## 8. 技术选型与已知风险

| 项 | 选择 | 说明 |
|---|---|---|
| LLM | **DeepSeek** | 支持工具调用 + `json_schema` 结构化输出 + beta 严格模式 |
| 向量库 | **sqlite-vec** | Windows 预编译免编译、零依赖、单 `.db` 文件 |
| 编排 | **不引入框架**（第一周）| 学习目标要求手写 |
| 后端 | FastAPI + SQLite | |
| 前端 | React + Vite + Tailwind | |

### 已知风险与对策

| 风险 | 对策 |
|---|---|
| DeepSeek 服务端 `web_search` 单次可能消耗 10 万+ input token，且**搜索过程不可见**（对学习不利）| **不使用**。自行实现工具，让循环可见。第 1 天先实测计费再定 |
| PyPI 安装断流（SSL EOF）| 使用清华镜像 `-i https://pypi.tuna.tsinghua.edu.cn/simple` |
| Chroma 在 Windows 上 HNSW 写入访问冲突 | 不适用——已改用 sqlite-vec |
| 网页搜索源不稳定/被墙 | **第 3 天先用 `search_local` 跑通循环**，网络源按需解锁。保证核心闭环不被网络阻塞 |
| 上下文爆炸 | 两段式：全文入库、摘要入上下文；配套 `read_source` 工具 |
| 循环跑飞 | 三根保险丝，第 4 天必做 |

---

## 9. 两周实施计划

### 第 1 周：Agent 核心（每天都能在命令行跑）

| Day | 交付 | 当天可验证 |
|---|---|---|
| 1 | 环境 + DeepSeek 打通 + 结构化输出 | 模型返回 Pydantic 对象 |
| 2 | 工具调用原理 + 第一个工具 | 模型选中正确工具且参数合法 |
| 3 | **手写 ReAct 循环 + 事件流 + FakeLLM** ★ | `python cli.py "问题"` → Agent 自主搜索并判断何时停止 |
| 4 | 多工具 + 三根保险丝 + 成本统计 | 越界能优雅停止 |
| 5 | 规划器 + 上下文压缩 | 先拆子问题；长文不再撑爆上下文 |
| 6 | 写作器 + 引用校验 | 产出带真实引用的 `report.md` |
| 7 | **缓冲日** + SQLite 持久化 | 重启后数据仍在 |

### 第 2 周：产品化

| Day | 交付 | 当天可验证 |
|---|---|---|
| 8 | FastAPI + SSE + 会话 API | `curl` 能看到事件流 |
| 9 | 前端骨架：布局 + 会话列表 + 提问 | 能创建会话 |
| 10 | 思考链实时渲染 | 浏览器里看着 Agent 一步步想 |
| 11 | 报告视图 + 引用点击 + 来源侧栏 | 点 [1] 看到原文 |
| 12 | 五种状态完备 + 成本显示 + 导出 | 断网/停止/重试都表现正常 |
| 13 | **缓冲日** + 评测数据 + 对比实验 | 指标表 |
| 14 | README + 架构图 + 演示排练 | 交付 |

**缓冲日是计划的一部分**，不是浪费。两周项目一定有意外。

### 优先级（进度落后时按此顺序砍）

1. **死保**：手写 ReAct 循环、工具、规划、引用溯源、成本控制
2. **次保**：Web 界面、SSE 实时思考链
3. **可砍**：对比实验、导出、来源侧栏的高级交互
4. **已排除**：多智能体、LangGraph 重写、登录、部署

> **注意**：砍掉第 1 类，项目就退化成一个普通爬虫。第 1 类**绝不可砍**。

---

## 10. 交付物

1. 可运行的 Scout（CLI + Web 双入口）
2. 实时思考链演示（答辩核心）
3. `report.md` + 引用溯源
4. 评测指标表 + 对比实验
5. `README.md` + 架构图 + 一键启动脚本
6. 测试套件

### 简历表述

> 独立实现具备任务规划、工具调用与引用溯源能力的自主研究 Agent。核心采用事件流架构解耦 Agent 逻辑与界面呈现，同一内核支撑 CLI、Web 与评测三种消费者。设计并实现三重视界的成本控制与可恢复错误处理，自建评测脚本量化引用有效性与规划收益。

---

## 11. 开放项

| 项 | 状态 |
|---|---|
| 项目正式名称 | 待定（工作名 Scout，不影响设计）|
| 是否启用 `fetch_page` 网页抓取 | 视第 6 天网络实测结果决定 |
| 是否增加 LangGraph 重写版 | 仅在第 13-14 天有余力时作为加分项 |
