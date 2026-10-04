# Agent 学习阶梯 —— 教学说明

> **给 Claude 的说明**：用户进入学习模式时读这份文件。
> 用户的背景和教学要求见项目根目录的 `CLAUDE.md`，**请先读那份**。

---

## 目标

让一个 **Agent 零基础**的学生，用约 2 小时**真正理解 Agent 是怎么工作的**，
而不是"会调框架"。

理解的标准是：他能自己说出下面这些问题的答案——

1. `tool_calls` 是什么？它从 `None` 变成有值意味着什么？
2. Agent 循环什么时候停止？谁决定的？
3. 为什么 assistant 的 `tool_calls` 消息和 `tool` 结果消息必须成对出现？
4. 模型写的代码要跑起来，有哪四个必须解决的问题？
5. 为什么报错时要把完整 traceback 交给模型，而不是只说"失败了"？

---

## 阶梯

**必须按顺序**，每一课依赖前一课。

| 课 | 文件 | 学什么 | 要不要 API Key |
|---|---|---|---|
| 01 | `01_hello_llm.py` | 最小 LLM 调用，看清消息结构（role / content / **tool_calls**）| 要 |
| 02 | `02_structured_output.py` | 结构化输出：从"一段文字"到"程序能用的 JSON" | 要 |
| 03 | `03_tool_calling.py` | ★ **`tool_calls` 从 None 变有值** —— Agent 诞生的瞬间 | 要 |
| 04 | `04_agent_loop.py` | ★ **手写 ReAct 循环** —— 项目心脏的原型 | 要 |
| 05 | `05_sandbox.py` | 沙箱的四个必解问题 | **不要** |

### 梯子第二段：把学到的落进产品（06-07）

01-05 是**概念课**（跑学习脚本）。下面两课是**落地课** ——
同样的东西，写进真正的产品文件里。**不是新知识，是看它怎么"正式化"。**

| 课 | 文件 | 学什么 | 笔记 |
|---|---|---|---|
| 06 | `backend/tools.py` | 工具层：把模型的 JSON 翻译成函数调用 | [[notes/06-工具层-tools-py]] |
| 07 | `backend/agent.py` | ★ 主循环落地 = 04 课 + 事件流 | [[notes/07-主循环-agent-py]] |


### 跑法

```bash
cd D:/A-development-project/GitHubProject/MyProject/NurKoGDAgent1
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe learning/01_hello_llm.py
```

> Windows 终端是 GBK，不加 `PYTHONIOENCODING=utf-8` 中文和 emoji 会乱码。
> **乱码不影响逻辑**，但看着难受，建议加上。

---

## 怎么教（重要）

### 核心原则：**先跑，再看代码**

不要一上来就讲源码。顺序是：

1. **让他跑**
2. **问他**："你觉得输出里哪一部分最关键？"
3. **等他答**（答错也没关系，那是教学的起点）
4. **再讲**，并落到"不这么做会怎样"

### 每课的具体教法

**01** — 跑完问他：
- 消息为什么是列表不是字符串？
- `tool_calls = None` 说明什么？

**02** — 跑完让他自己改 `QUESTION` 再跑，看分类结果变不变。

**03** — **重点是那一行 `tool_calls = ...` 的输出**。
让他盯着看：`content` 是空的，但 `tool_calls` 有值了。
问他："模型在干嘛？" —— 引导到"它没回答，它在**请求调用工具**"。

**04** — **最重要的一课**。跑完问他：
- 谁决定循环结束的？
- 第 2 步为什么一次调了 6 个工具？
- 把 `MAX_STEPS` 改成 2 会怎样？

**必做的实验**：让他把 `04_agent_loop.py` 里 `"role": "tool"` 那条 `append` 注释掉，
再跑一次，看 API 报什么错。**这个坑他一定会在真实开发里踩到。**

**05** — 不需要 API Key。四个问题逐个跑给他看，每个都问"你觉得不解决会怎样"。

### 其他要求

- **卡住超过 20 分钟就给提示**，别让他硬扛
- **他改代码时鼓励他改坏** —— 报错是学习材料
- **每次花几分钱**，让他别心疼 API 费用
- 讲完一课后，**用那 5 个检验问题抽查**（见上文"目标"一节）

---

## 跑完之后

他应该看得懂 `backend/tests/test_agent.py` 里的测试了。

**下一步再和他确认**：是自己动手实现 T3-T6（`backend/{llm,sandbox,tools,agent}.py`），
还是由 Claude 实现、他对照理解。

**不要替他决定**，问他的意愿。

---

## 进度（截至 2026-09-28）

| 课 | 状态 | 笔记 |
|---|---|---|
| 01-05 | ✅ 跑完 | `notes/01-*.md` ~ `notes/05-*.md` |
| T3 / T5 / T6 落地 | ✅ 完成 | `notes/06-工具层-tools-py.md`、`notes/07-主循环-agent-py.md` |
| 检验问题抽查 | 🟡 **5 题过 2.5 题** | 逐题结果见 [`docs/学习进度.md` §七](../docs/学习进度.md) |

> ⚠️ 这一行以前写的是「✅ 3 题全对」，和 `docs/学习进度.md` 对不上。
> 2026-09-28 一次测全 5 题，**以 `docs/学习进度.md` §七 为准** —— 那份是活的。

**下一步可选**：T16（MCP 升级）、T17（LangGraph 重写），
或 `docs/待定事项与想法池.md` 里的「不懂就问」「错了就记住」。

---

## 契约速查（讲课时可能用到）

`backend/agent.py` 的核心约 30 行，就是 `04_agent_loop.py` 加上事件流：

```
messages = [system, user]
重复 max_steps 次：
    reply = llm.chat(messages, tools=TOOL_SCHEMAS)
    若 reply 无 tool_calls → 产出 AnswerEvent，return
    若 reply.content 非空  → 产出 ThinkEvent
    messages.append(assistant 消息)          # ← 成对之一
    对每个 tool_call：
        产出 ToolCallEvent
        执行工具 → 产出 ObservationEvent
        messages.append(tool 结果消息)        # ← 成对之二
最后产出 StoppedEvent(reason="max_steps")
```
