# 基于 LLM Agent 的数据分析系统

上传一份 CSV/Excel，用中文提问，**Agent 自己写 Python 代码去算**，
把"思考过程"实时显示给你看，最后给出结论和图表。

> **和"把表格贴给大模型"有什么不同？**
> 大模型是**看**数据（给估计值），本系统是**算**数据（跑代码）。
> 差别有多大，跑一下 `python -m evals.compare` 就知道了 —— 实测 6 题错 3 题。

---

## 快速开始

```powershell
# 1. 配置 API Key
Copy-Item .env.example .env
notepad .env          # 把 sk-your-key-here 换成你的 DeepSeek Key

# 2. 一键启动
.\start.ps1
```

浏览器打开 **http://localhost:5173**

### 配置多个模型

启动后打开左下角齿轮中的“模型连接”，可以添加多个个人模型配置，并随时启用其中一个。
首版支持 OpenAI Chat Completions 兼容接口：配置必须能够处理 `model`、`messages`、`tools` 和 `tool_calls`。
因此 DeepSeek、OpenAI、OpenRouter、通义千问兼容入口以及其他明确声明兼容该协议的服务通常可以使用，
但不支持工具调用的纯文本模型不能完成完整的数据分析流程。

API Key 只保存到本机操作系统凭据管理器，不写入浏览器 `localStorage`、SQLite、聊天事件或分析日志。
连接测试会区分“可对话”和“支持工具调用”；运行中的分析固定使用启动时的模型，切换只影响下一轮提问。

如果不在前端配置模型，项目仍会读取 `.env` 中的 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL` 和 `DEEPSEEK_MODEL`。

> ⚠️ 用 `localhost`，不要用 `127.0.0.1` —— vite 默认绑在 IPv6 上。

### 手动启动（如果一键脚本有问题）

```powershell
# 终端 1：后端
.venv\Scripts\python.exe -m uvicorn backend.server:app --port 8000

# 终端 2：前端
cd frontend
npm run dev
```

---

## 它长什么样

```
┌──────────────────────────────────────────────────────┐
│  数据分析助手        sample_sales · 1000 行           │
├──────────┬───────────────────────────────────────────┤
│ 历史会话  │  你：哪个月卖得最好？                      │
│          │                                           │
│ › 销售分析│  🤖 ▾ 思考过程（5 步）                    │
│   门店对比│     💭 我需要先看看数据结构                │
│          │     🔧 inspect_data({})                   │
│          │     📄 列：日期/商品/类别/数量/金额…       │
│          │     🔧 run_python({'code': '...'})        │
│          │     📄 1月 1728.0 | 2月 2021.5 | …        │
│          │                                           │
│          │  ✅ 9 月卖得最好，2374.5 元               │
├──────────┴───────────────────────────────────────────┤
│  [ 输入你的问题… ]                           [发送]   │
└──────────────────────────────────────────────────────┘
```

**中间那个「思考过程」是本项目的核心** —— 模型写了什么代码、报了什么错、
怎么改对的，全程可见。

---

## 架构

```
前端  React + Vite + Tailwind
        ↑ HTTP + SSE
后端  FastAPI（薄薄一层：收请求、存事件、推事件）
        ↑
★ Agent 内核（手写 ReAct，核心循环 109 行，零框架）
        它不返回结果，而是产出一个**事件序列**
        ↑
工具层  inspect_data | run_python
        ↑
沙箱    变量持久化 · 导入白名单 · 完整 traceback
        ↑
DeepSeek · SQLite · pandas
```

### 核心设计：事件流解耦

Agent 内核只做一件事 —— **产出事件对象**：

```python
def run_analysis(question, llm, ctx) -> Iterator[Event]:
    ...
    yield ToolCallEvent(tool="run_python", args={...})
    yield ObservationEvent(ok=True, result="...")
    yield AnswerEvent(text="9 月最高，2374.5 元")
```

同一份事件流，三种消费方式：

| 消费者 | 做了什么 |
|---|---|
| CLI | 遍历事件，打印成 💭🔧📄✅ |
| Web | 遍历事件，转成 SSE 推给浏览器 |
| 测试 | 遍历事件，断言顺序对不对 |

**换界面不用碰内核。** 这也是为什么这个项目能同时有命令行和网页两个入口。

---

## 目录

| 路径 | 说明 |
|---|---|
| `backend/agent.py` | ★ **主循环**，项目心脏 |
| `backend/sandbox.py` | 代码沙箱（变量持久化 / 白名单 / AST 兜底）|
| `backend/tools.py` | 工具层（两个工具 + 给模型看的说明书）|
| `backend/events.py` | 事件契约（7 种事件）|
| `backend/llm.py` | LLM 封装 + 测试替身 FakeLLM |
| `backend/server.py` | FastAPI + SSE |
| `frontend/` | React 界面 |
| `learning/` | **Agent 学习阶梯**（01-05，零基础可跑）|
| `evals/` | 对比实验、数字溯源、冒烟测试 |
| `docs/` | [文档索引](docs/README.md) |

---

## 常用命令

```powershell
# 跑测试（33 个）
.venv\Scripts\python.exe -m pytest backend/tests -q

# 命令行直接分析（不用起网页）
.venv\Scripts\python.exe -m backend.cli data/sample_sales.csv "哪个月卖得最好？"

# 对照实验：大模型直读 vs 本系统
.venv\Scripts\python.exe -m evals.compare

# 端到端冒烟测试（真起服务器）
.venv\Scripts\python.exe -m evals.smoke_test

# 重新生成演示数据
.venv\Scripts\python.exe evals\make_sample_data.py
```

---

## 它和同类项目的区别

已有的同类项目：[AskData](https://github.com/lengthharp-ctrl/AskData)（个人项目）、
[DB-GPT](https://github.com/eosphoros-ai/DB-GPT)（约 19.8k ⭐，企业级）、
Aureka 灵析、Datalyze、ChatGPT Code Interpreter。

**它们做得更好，本项目的差异在三条：**

| | 它们 | 本项目 |
|---|---|---|
| **怎么写的** | LangChain / LangGraph 编排 | **手写 ReAct，核心 150 行零框架** |
| **思考过程** | 调试面板里的附属品 | **架构的第一等公民** |
| **数字可信度** | 只管生成和执行 | **数字由代码代入，模型不写数字** |

一句话：**别的工具让你更快得到结论，这个项目让你知道哪些结论能信。**

详细论证见 [`docs/答辩准备.md`](docs/答辩准备.md)。

---

## ⚠️ 已知限制

**沙箱是教学级的，不是生产级隔离。**

| 限制 | 说明 |
|---|---|
| 进程内执行 | 代码跑在**当前进程**里，不是独立进程/容器 |
| 软超时 | Windows 没有 `SIGALRM`，`while True` 等极端情况仍可能挂住 |
| 白名单不完整 | 挡不住所有逃逸手段 |

生产环境的做法（已调研，本项目未采用）：独立子进程 + 资源限制 + 硬超时。
参考 AskData 的五层防御、DB-GPT 的会话级容器。

**主动写明边界，比假装没有边界强。**
